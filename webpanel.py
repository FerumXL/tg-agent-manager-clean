"""Веб-панель для телефона: очередь черновиков, статус, пауза, паника, сводка. По умолчанию выключена и слушает только этот компьютер.

Вход: одноразовый код из окна программы, на внешних адресах ещё и пароль. Решения идут через те же ворота, что и кнопки бота
(Control.act): подтверждается именно показанный текст, паника и защита ответа действуют. Режим «Отвечать сам», настройки, переписка
и снятие паники из панели недоступны.
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import ipaddress
import json
import secrets
import socket
import ssl
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import guard
import panic
from control import draft_key
from i18n import tr

ALPHABET = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"          # без похожих знаков
CODE_LEN, CODE_LIFE = 8, 300
MAX_BODY, MAX_THREADS, MAX_SESSIONS = 4096, 12, 3
WINDOW, PER_IP, TOTAL = 900, 5, 20                     # неудачных входов за 15 минут
TAILSCALE = (ipaddress.ip_network("100.64.0.0/10"), ipaddress.ip_network("fd7a:115c:a1e0::/48"))
MIN_PASSWORD = 10


# ---------------------------------------------------------------- пароль и адрес

def hash_password(pw: str) -> str:
    salt = secrets.token_bytes(16)
    return f"scrypt${salt.hex()}${hashlib.scrypt(pw.encode(), salt=salt, n=2 ** 14, r=8, p=1).hex()}"


def check_password(pw: str, stored: str) -> bool:
    try:
        _, salt, want = stored.split("$")
        got = hashlib.scrypt((pw or "").encode(), salt=bytes.fromhex(salt), n=2 ** 14, r=8, p=1).hex()
        return hmac.compare_digest(got, want)
    except (ValueError, AttributeError):
        return False


def names(cfg: dict) -> list[str]:
    return [x for x in (cfg.get("names") or "").lower().replace(",", " ").split() if x]


def refuse(cfg: dict) -> str:
    """Почему панель с такими настройками запускать нельзя. Пусто: можно."""
    try:
        ip = ipaddress.ip_address((cfg.get("host") or "").strip())
    except ValueError:
        return tr("адрес должен быть числовым, например 127.0.0.1")
    if not 1024 <= int(cfg.get("port") or 0) <= 65535:
        return tr("порт должен быть от 1024 до 65535")
    if ip.is_unspecified or ip.is_multicast:
        return tr("слушать сразу все адреса нельзя, укажите один: 127.0.0.1 или адрес Tailscale")
    if any(not all(c.isalnum() or c in ".-" for c in n) for n in names(cfg)):
        return tr("в имени компьютера лишние знаки")
    pw = bool(cfg.get("pw"))
    if ip.is_loopback:
        return tr("для входа по имени компьютера задайте пароль") if names(cfg) and not pw else ""
    if not pw:
        return tr("на внешнем адресе панель без пароля не запускается")
    if any(ip in net for net in TAILSCALE if net.version == ip.version):
        return ""                                       # Tailscale шифрует сам
    if not ip.is_private:
        return tr("в открытый интернет панель не выходит: только этот компьютер, Tailscale или домашняя сеть с сертификатом")
    if not (cfg.get("cert") and cfg.get("key") and Path(cfg["cert"]).is_file() and Path(cfg["key"]).is_file()):
        return tr("в домашней сети нужен сертификат HTTPS, иначе пароль виден в сети. Проще через Tailscale")
    return ""


def is_tailscale(host: str) -> bool:
    """Адрес 100.64… бывает и у провайдера. Верим, что это Tailscale, только если так называется сам сетевой адаптер."""
    ip = ipaddress.ip_address(host)
    if not any(ip in net for net in TAILSCALE if net.version == ip.version):
        return False
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", f"(Get-NetIPAddress -IPAddress '{ip}').InterfaceAlias"],
                           capture_output=True, timeout=15, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return b"tailscale" in r.stdout.lower()
    except (OSError, subprocess.SubprocessError):
        return False


class Limiter:
    """Неудачные входы: не больше PER_IP с адреса и TOTAL всего за окно."""

    def __init__(self):
        self.bad: list[tuple[float, str]] = []
        self.lock = threading.Lock()

    def wait(self, ip: str, now: float) -> int:
        with self.lock:
            self.bad = [x for x in self.bad if now - x[0] < WINDOW]
            mine = [t for t, a in self.bad if a == ip]
            for lst, n in ((mine, PER_IP), ([t for t, _ in self.bad], TOTAL)):
                if len(lst) >= n:
                    return int(WINDOW - (now - lst[-n])) + 1
        return 0

    def fail(self, ip: str, now: float):
        with self.lock:
            self.bad.append((now, ip))

    def good(self, ip: str):
        with self.lock:
            self.bad = [x for x in self.bad if x[1] != ip]


class Auth:
    """Одноразовый код и сессии. На диск ничего не пишется: после перезапуска вход заново."""

    def __init__(self):
        self.code, self.code_till, self.code_bad = "", 0.0, 0
        self.sessions: dict[str, dict] = {}
        self.limit = Limiter()
        self.lock = threading.Lock()
        self.now = time.time

    def new_code(self) -> str:
        with self.lock:
            self.code = "".join(secrets.choice(ALPHABET) for _ in range(CODE_LEN))
            self.code_till, self.code_bad = self.now() + CODE_LIFE, 0
            return self.code[:4] + "-" + self.code[4:]

    def left(self) -> int:
        return max(int(self.code_till - self.now()), 0) if self.code else 0

    def login(self, ip: str, code: str, pw: str, stored: str, hours: int) -> tuple[str, str]:
        """(сессия, ошибка). Ошибка одинаковая и для кода, и для пароля."""
        now = self.now()
        w = self.limit.wait(ip, now)
        if w:
            return "", f"слишком много попыток, подождите {w // 60 + 1} мин"
        given = "".join(c for c in str(code).upper() if c in ALPHABET)[:64]
        ok_pw = check_password(str(pw)[:200], stored) if stored else True
        with self.lock:
            ok = bool(self.code) and now < self.code_till and hmac.compare_digest(given.encode(), self.code.encode()) and ok_pw
            if not ok:
                self.code_bad += 1
                if self.code_bad >= PER_IP or now >= self.code_till:
                    self.code = ""
                self.limit.fail(ip, now)
                return "", "код или пароль не подошли"
            self.code = ""                               # одноразовый
            tok = secrets.token_urlsafe(32)
            self.sessions = {k: s for k, s in self.sessions.items() if s["till"] > now}
            while len(self.sessions) >= MAX_SESSIONS:
                self.sessions.pop(min(self.sessions, key=lambda k: self.sessions[k]["at"]))
            self.sessions[self._key(tok)] = {"csrf": secrets.token_urlsafe(24), "till": now + min(max(hours, 1), 168) * 3600, "ip": ip, "at": now}
        self.limit.good(ip)
        return tok, ""

    @staticmethod
    def _key(tok: str) -> str:
        return hashlib.sha256(tok.encode()).hexdigest()

    def session(self, tok: str) -> dict | None:
        with self.lock:
            s = self.sessions.get(self._key(tok)) if tok else None
            if s and s["till"] <= self.now():
                self.sessions.pop(self._key(tok), None)
                s = None
            return s

    def logout(self, tok: str):
        with self.lock:
            self.sessions.pop(self._key(tok), None)

    def kick_all(self):
        with self.lock:
            self.sessions.clear()
            self.code = ""


# ---------------------------------------------------------------- страница

PAGE = """<!doctype html><html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex"><title>Панель</title><style nonce="@N">
*{box-sizing:border-box}body{margin:0;background:#0e1621;color:#e8edf2;font:16px/1.45 system-ui,sans-serif}
main{max-width:640px;margin:0 auto;padding:14px}.c{background:#17212b;border:1px solid #243447;border-radius:12px;padding:14px;margin:0 0 12px}
h1{font-size:18px;margin:4px 0 12px}.m{color:#8ba0b4;font-size:14px}.q{white-space:pre-wrap;overflow-wrap:anywhere}
.a{white-space:pre-wrap;overflow-wrap:anywhere;background:#1f2c3a;border-radius:10px;padding:10px;margin:10px 0}
button{font:inherit;border:0;border-radius:10px;padding:12px 14px;background:#2b3a4b;color:#fff;min-height:46px}button.p{background:#2aabee}
button.d{background:#8c2f39}button:disabled{opacity:.5}.r{display:flex;gap:8px;flex-wrap:wrap}.r button{flex:1}
input{font:inherit;width:100%;padding:12px;border-radius:10px;border:1px solid #2b3a4b;background:#0e1621;color:#fff;margin:6px 0 10px}
.w{color:#ffb86b}.hide{display:none}</style></head><body><main>
<section id="login" class="c hide"><h1>Вход</h1><p class="m">Код показывает программа: вкладка «С телефона», кнопка «Показать код входа».</p>
<form id="f"><input id="code" autocomplete="one-time-code" autocapitalize="characters" placeholder="Код" maxlength="12"><input id="pw" type="password" autocomplete="current-password" placeholder="Пароль, если задан" maxlength="200">
<button class="p">Войти</button></form><p id="le" class="w"></p></section>
<section id="app" class="hide"><div class="c"><div id="st" class="q"></div><p id="msg" class="w"></p><div class="r"><button id="pause">Пауза 1 час</button><button id="resume">Обычный режим</button><button id="sum">Сводка</button></div>
<div id="sumt" class="q m"></div></div><div id="list"></div>
<div class="c"><div class="r"><button id="panic" class="d">/panic: выключить агента</button><button id="out">Выйти</button></div></div></section></main>
<script nonce="@N">
"use strict";const $=i=>document.getElementById(i);let csrf="",busy=false,timer=0;
function el(t,c,x){const e=document.createElement(t);if(c)e.className=c;if(x!==undefined)e.textContent=x;return e}
async function api(p,b){const o={credentials:"same-origin",cache:"no-store"};if(b!==undefined){o.method="POST";o.headers={"Content-Type":"application/json","X-Panel":csrf||"login"};o.body=JSON.stringify(b)}
const r=await fetch(p,o);if(r.status===401&&p!=="/api/login"){show(false);throw new Error("нужен вход")}return r.json()}
function show(on){$("login").classList.toggle("hide",on);$("app").classList.toggle("hide",!on);clearInterval(timer);if(on)timer=setInterval(load,5000)}
async function load(){if(busy)return;try{const s=await api("/api/state");csrf=s.csrf;show(true);$("st").textContent=s.status;draw(s.drafts)}catch(e){}}
function draw(d){const l=$("list");l.replaceChildren();if(!d.length)l.append(el("div","c m","Черновиков нет"));
for(const x of d){const c=el("div","c");c.append(el("div","m","№"+x.id+" "+x.who+", "+x.ago));c.append(el("div","q","«"+x.quote+"»"));if(x.tr)c.append(el("div","m","Перевод: "+x.tr));
c.append(el("div","a",x.text));if(x.note)c.append(el("div","w",x.note));const r=el("div","r");
for(const [w,t,k] of [["send","Отправить","p"],["more","Другой вариант",""],["no","Отклонить",""]]){if(w==="send"&&x.blocked)continue;const b=el("button",k,t);b.onclick=()=>act(w,x.key,r);r.append(b)}c.append(r);l.append(c)}}
async function act(w,k,r){busy=true;for(const b of r.children)b.disabled=true;try{const a=await api("/api/act",{what:w,key:k});$("msg").textContent=a.text}catch(e){$("msg").textContent=e.message}busy=false;load()}
async function cmd(p){busy=true;try{const a=await api(p,{});$("msg").textContent=a.text}catch(e){$("msg").textContent=e.message}busy=false;load()}
$("f").onsubmit=async e=>{e.preventDefault();$("le").textContent="";try{const a=await api("/api/login",{code:$("code").value,password:$("pw").value});$("code").value="";$("pw").value="";if(a.ok)load();else $("le").textContent=a.text}catch(x){$("le").textContent="нет связи"}};
$("pause").onclick=()=>cmd("/api/pause");$("resume").onclick=()=>cmd("/api/resume");$("panic").onclick=()=>{if(confirm("Выключить агента? Включить можно только в программе"))cmd("/api/panic")};
$("out").onclick=async()=>{try{await api("/api/logout",{})}catch(e){}csrf="";show(false)};
$("sum").onclick=async()=>{try{$("sumt").textContent=(await api("/api/summary")).text}catch(e){}};
show(false);load();
</script></body></html>"""


# ---------------------------------------------------------------- сервер

class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False                          # в Windows повторное использование порта позволило бы его перехватить
    request_queue_size = 16

    def __init__(self, addr, handler, panel, ctx=None):
        self.address_family = socket.AF_INET6 if ":" in addr[0] else socket.AF_INET
        self.panel, self.ctx, self.slots = panel, ctx, threading.Semaphore(MAX_THREADS)
        super().__init__(addr, handler)

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        self.socket.bind(self.server_address)
        self.server_address = self.socket.getsockname()
        self.server_name, self.server_port = self.server_address[:2]

    def process_request(self, request, client_address):
        if not self.slots.acquire(blocking=False):        # слишком много соединений сразу
            self.shutdown_request(request)
            return
        super().process_request(request, client_address)

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.slots.release()

    def finish_request(self, request, client_address):
        request.settimeout(10)
        if not self.ctx:
            return super().finish_request(request, client_address)
        s = self.ctx.wrap_socket(request, server_side=True)
        try:
            super().finish_request(s, client_address)
        finally:
            try:
                s.close()
            except OSError:
                pass

    def handle_error(self, request, client_address):      # обрывы связи в журнал не пишем
        pass


class Handler(BaseHTTPRequestHandler):
    server_version, sys_version = "", ""
    timeout = 10
    error_message_format = ""

    def version_string(self):
        return "panel"

    def log_message(self, *a):
        pass

    # ---------- ответы
    def send(self, code: int, body: bytes, ctype: str, extra: tuple = (), nonce: str = ""):
        self.send_response(code)
        for k, v in (("Content-Type", ctype), ("Content-Length", str(len(body))), ("Cache-Control", "no-store"), ("X-Content-Type-Options", "nosniff"),
                     ("X-Frame-Options", "DENY"), ("Referrer-Policy", "no-referrer"), ("Cross-Origin-Resource-Policy", "same-origin"),
                     ("Permissions-Policy", "camera=(), microphone=(), geolocation=()"),
                     ("Content-Security-Policy", "default-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
                      + (f"; connect-src 'self'; script-src 'nonce-{nonce}'; style-src 'nonce-{nonce}'" if nonce else "")), *extra):
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def out(self, d: dict, code: int = 200, extra: tuple = ()):
        self.send(code, json.dumps(d, ensure_ascii=False).encode(), "application/json; charset=utf-8", extra)

    # ---------- проверки
    @property
    def panel(self) -> "Panel":
        return self.server.panel

    def host_ok(self) -> bool:
        """Чужое имя в Host: подмена DNS. Origin, если есть, должен совпасть с Host."""
        h = (self.headers.get("Host") or "").lower()
        if h not in self.panel.hosts():
            return False
        o = self.headers.get("Origin")
        return o is None or o.lower() in (f"http://{h}", f"https://{h}")

    def token(self) -> str:
        for part in (self.headers.get("Cookie") or "").split(";"):
            k, _, v = part.strip().partition("=")
            if k == "panel":
                return v[:200]
        return ""

    def body(self) -> dict | None:
        try:                                             # сначала дочитываем: закрыть соединение с непрочитанным значит оборвать ответ
            n = int(self.headers.get("Content-Length") or -1)
            raw = self.rfile.read(min(n, MAX_BODY * 8)) if n > 0 else b""
            if not 0 <= n <= MAX_BODY or not (self.headers.get("Content-Type") or "").startswith("application/json"):
                return None
            d = json.loads(raw or b"{}")
            return d if isinstance(d, dict) else None
        except (ValueError, OSError):
            return None

    # ---------- запросы
    def do_GET(self):
        if not self.host_ok():
            return self.out({"text": "нет"}, 403)
        if self.path == "/":
            n = secrets.token_urlsafe(16)
            return self.send(200, PAGE.replace("@N", n).encode(), "text/html; charset=utf-8", nonce=n)
        s = self.panel.auth.session(self.token())
        if self.path not in ("/api/state", "/api/summary"):
            return self.out({"text": "нет"}, 404)
        if not s:
            return self.out({"text": "нужен вход"}, 401)
        if self.path == "/api/state":
            return self.out({**self.panel.state(), "csrf": s["csrf"]})
        self.out({"text": self.panel.call(self.panel.summary())})

    def do_POST(self):
        d, ip = self.body(), self.client_address[0]
        if not self.host_ok():
            return self.out({"text": "нет"}, 403)
        if d is None or self.headers.get("X-Panel") is None:           # форма с чужого сайта такой заголовок поставить не может
            return self.out({"text": "неверный запрос"}, 400)
        p = self.panel
        if self.path == "/api/login":
            tok, err = p.auth.login(ip, d.get("code", ""), d.get("password", ""), p.live.get("pw") or "", int(p.live.get("hours") or 12))
            if err:
                p.note(tr("панель: неудачный вход с {ip}").format(ip=ip), "WARN")
                return self.out({"ok": False, "text": err}, 401)
            p.note(tr("панель: вход с {ip}").format(ip=ip))
            c = f"panel={tok}; HttpOnly; SameSite=Strict; Path=/; Max-Age={int(p.live.get('hours') or 12) * 3600}" + ("; Secure" if self.server.ctx else "")
            return self.out({"ok": True}, 200, (("Set-Cookie", c),))
        s = p.auth.session(self.token())
        if not s:
            return self.out({"text": "нужен вход"}, 401)
        if not hmac.compare_digest(self.headers.get("X-Panel", "").encode(), s["csrf"].encode()):
            return self.out({"text": "неверный запрос"}, 403)
        if self.path == "/api/logout":
            p.auth.logout(self.token())
            return self.out({"ok": True}, 200, (("Set-Cookie", "panel=; HttpOnly; SameSite=Strict; Path=/; Max-Age=0"),))
        if self.path == "/api/panic":                     # прямо из потока сервера: сработает, даже если программа зависла
            panic.trigger("панель")
            return self.out({"text": "Агент выключен. Включить можно только в программе"})
        fn = {"/api/act": lambda: p.act(str(d.get("what", "")), str(d.get("key", ""))), "/api/pause": lambda: p.command("pause"),
              "/api/resume": lambda: p.command("resume")}.get(self.path)
        if not fn:
            return self.out({"text": "нет"}, 404)
        self.out({"text": p.call(fn())})


class Panel:
    """Живёт рядом с агентом: свой поток сервера, а решения выполняются в главном цикле программы."""

    def __init__(self, agent):
        self.a = agent
        self.auth = Auth()
        self.srv: Server | None = None
        self.loop: asyncio.AbstractEventLoop | None = None
        self.error = ""
        self.at = ("", 0)
        self.live: dict = {}                             # настройки на момент запуска: правки в окне действуют после «Применить»

    @property
    def cfg(self) -> dict:
        return self.a.f["web"]

    def running(self) -> bool:
        return self.srv is not None

    def hosts(self) -> set[str]:
        host, port = self.at
        h = f"[{host}]" if ":" in host else host
        out = {f"{h}:{port}"} | {x for n in names(self.live) for x in (n, f"{n}:{port}")}
        if ipaddress.ip_address(host).is_loopback:
            out |= {f"localhost:{port}", f"127.0.0.1:{port}"}
        return out

    def url(self) -> str:
        host, port = self.at
        h = f"[{host}]" if ":" in host else host
        return f"{'https' if self.srv and self.srv.ctx else 'http'}://{h}:{port}/" if self.srv else ""

    def start(self, loop=None) -> str:
        """Пусто: запущена. Иначе причина отказа."""
        self.stop()
        self.live = dict(self.cfg)
        self.error = refuse(self.live)
        if self.error:
            return self.error
        try:
            self.loop = loop or asyncio.get_event_loop()
            ctx = None
            if self.live.get("cert") and self.live.get("key"):
                ctx = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
                ctx.minimum_version = ssl.TLSVersion.TLSv1_2
                ctx.load_cert_chain(self.live["cert"], self.live["key"])
            host, port = self.live["host"].strip(), int(self.live["port"])
            if not ctx and not ipaddress.ip_address(host).is_loopback and not is_tailscale(host):
                self.error = tr("этот адрес не от Tailscale: без сертификата HTTPS на нём нельзя")
                return self.error
            self.srv = Server((host, port), Handler, self, ctx)
            self.at = (host, self.srv.server_port)
            threading.Thread(target=self.srv.serve_forever, kwargs={"poll_interval": 0.3}, daemon=True, name="web-panel").start()
        except Exception as e:
            self.srv = None
            self.error = tr("не запустилась: {e}").format(e=e)
        return self.error

    def stop(self):
        s, self.srv = self.srv, None
        self.auth.kick_all()
        if s:
            threading.Thread(target=lambda: (s.shutdown(), s.server_close()), daemon=True).start()

    def note(self, text: str, level: str = "INFO"):
        if self.loop:
            self.loop.call_soon_threadsafe(lambda: self.a.log(text, level))

    def call(self, coro) -> str:
        """Из потока сервера в главный цикл программы."""
        f = asyncio.run_coroutine_threadsafe(coro, self.loop)
        try:
            return f.result(90)
        except Exception as e:
            f.cancel()
            return f"не получилось: {str(e)[:150] or type(e).__name__}"

    # ---------- что умеет панель
    def state(self) -> dict:
        async def go():
            now, rows = time.time(), []
            for d in sorted(self.a.drafts.values(), key=lambda d: -d.created)[:50]:
                m = int((now - (d.created or now)) / 60)
                rows.append({"id": d.id, "key": draft_key(d), "who": d.sender, "quote": d.quote[:1000], "tr": (d.tr or "")[:1000], "text": d.text,
                             "note": d.note, "blocked": d.text == guard.BLOCKED, "ago": f"{m} мин" if m < 60 else f"{m // 60} ч"})
            st = await self.a.control_cmd("status")
            return {"status": ("ПАНИКА: отправка запрещена\n" if panic.active() else "") + st, "drafts": rows}
        r = self.call(go())
        return r if isinstance(r, dict) else {"status": r, "drafts": []}

    async def summary(self) -> str:
        return self.a.summary_text() or "Пока пусто"

    async def act(self, what: str, key: str) -> str:
        if what not in ("send", "more", "no"):
            return "не понял"
        if not self.a.running:
            return "агент выключен: включите его в программе"
        num = int(key.split(".")[0]) if key.split(".")[0].isdigit() else 0
        d = self.a.drafts.get(num)
        if what == "send" and d and d.text == guard.BLOCKED:
            return "этот ответ остановлен защитой, отправить его нельзя"
        res = await self.a.control.act(what, key)
        self.a.log(tr("панель: черновик №{n}: {r}").format(n=num, r=res))
        return res

    async def command(self, cmd: str) -> str:
        return await self.a.control_cmd(cmd, "60" if cmd == "pause" else "")


HELP = """1. На этом компьютере панель открывается по адресу http://127.0.0.1:8765/, с телефона её так не видно.
2. Для телефона нужен Tailscale на компьютере и на телефоне под одним аккаунтом (ставите и настраиваете сами).
3. Узнайте адрес компьютера в Tailscale (начинается на 100.), впишите его в «Адрес», задайте пароль и включите панель.
4. На телефоне откройте http://адрес:8765/, в программе нажмите «Показать код входа», введите код и пароль.
Windows может спросить про доступ к сети: для Tailscale разрешите только частные сети. Порт на роутере не открывайте."""
