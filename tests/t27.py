"""Веб-панель: адреса, вход, попытки, сессии, подделка запросов, черновики, паника."""
from fake import *
import http.client, socket, webpanel as WP, control as CT, guard as G, panic, threading, pathlib, tempfile, extras as X
def free():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p
PW = WP.hash_password("test-password-1")
cfg = lambda **k: {**F.DEFAULTS["web"], **k}
# ---- какие адреса разрешены
ck("по умолчанию выключена", F.DEFAULTS["web"]["on"] is False and F.DEFAULTS["web"]["host"] == "127.0.0.1" and F.DEFAULTS["web"]["pw"] == "")
ck("свой компьютер", WP.refuse(cfg()) == "" and WP.refuse(cfg(host="::1")) == "")
for h in ("0.0.0.0", "::", "", "localhost", "example.com", "8.8.8.8", "224.0.0.1", "192.168.1.5", "100.64.0.1", "10.0.0.2"): ck(f"без пароля нельзя {h}", WP.refuse(cfg(host=h)) != "")
for h in ("0.0.0.0", "::", "8.8.8.8", "1.1.1.1", "192.168.1.5", "10.0.0.2", "169.254.1.1", "fe80::1"): ck(f"с паролем без сертификата нельзя {h}", WP.refuse(cfg(host=h, pw=PW)) != "")
ck("tailscale с паролем", WP.refuse(cfg(host="100.101.102.103", pw=PW)) == "" and WP.refuse(cfg(host="fd7a:115c:a1e0::5", pw=PW)) == "")
ck("имя без пароля", WP.refuse(cfg(names="pc.tail.ts.net")) != "" and WP.refuse(cfg(names="pc.tail.ts.net", pw=PW)) == ""); ck("плохое имя", WP.refuse(cfg(names="a/b", pw=PW)) != "")
ck("порт", WP.refuse(cfg(port=80)) != "" and WP.refuse(cfg(port=0)) != ""); ck("сертификата нет на диске", WP.refuse(cfg(host="192.168.1.5", pw=PW, cert="x", key="y")) != "")
d = pathlib.Path(tempfile.mkdtemp()); (d / "c").write_text("x"); ck("сеть с сертификатом", WP.refuse(cfg(host="192.168.1.5", pw=PW, cert=str(d / "c"), key=str(d / "c"))) == "" and WP.refuse(cfg(host="0.0.0.0", pw=PW, cert=str(d / "c"), key=str(d / "c"))) != "")
ck("отпечаток", WP.check_password("test-password-1", PW) and not WP.check_password("x", PW) and not WP.check_password("", PW) and not WP.check_password("x", "мусор") and "test-password" not in PW and PW != WP.hash_password("test-password-1"))
# ---- код и попытки
A = WP.Auth(); T = [1000.0]; A.now = lambda: T[0]
ck("нет кода: входа нет", A.login("1", "", "", "", 12)[0] == ""); A = WP.Auth(); A.now = lambda: T[0]
c = A.new_code(); ck("код", len(c) == 9 and all(x in WP.ALPHABET for x in c.replace("-", ""))); tok, e = A.login("1", c.lower(), "", "", 12); ck("вход", tok and not e and A.session(tok)); ck("код одноразовый", A.login("2", c, "", "", 12)[0] == "" and A.code == "")
c = A.new_code(); T[0] += 301; ck("код протух", A.login("3", c, "", "", 12)[0] == ""); c = A.new_code(); ck("с паролем: мало кода", A.login("4", c, "", PW, 12)[0] == "" and A.login("4", c, "нет", PW, 12)[0] == ""); ck("с паролем", A.login("4", c, "test-password-1", PW, 12)[0] != "")
c = A.new_code(); [A.login("5", "AAAA-AAAA", "", "", 12) for _ in range(5)]; ck("5 ошибок: код сгорел", A.code == "" and A.login("5", c, "", "", 12)[0] == ""); c = A.new_code(); r = A.login("5", c, "", "", 12); ck("адрес заперт даже с верным кодом", r[0] == "" and "слишком много" in r[1]); ck("другой адрес входит", A.login("6", c, "", "", 12)[0] != "")
T[0] += 901; c = A.new_code(); ck("через 15 минут снова можно", A.login("5", c, "", "", 12)[0] != "")
B = WP.Auth(); B.now = lambda: T[0]
for i in range(20): B.login(f"ip{i}", "x", "", "", 12)
c = B.new_code(); ck("общий предел с разных адресов", "слишком много" in B.login("свежий", c, "", "", 12)[1])
D = WP.Auth(); D.now = lambda: T[0]; toks = []
for i in range(5): c = D.new_code(); toks.append(D.login("7", c, "", "", 12)[0]); T[0] += 1
ck("не больше трёх входов", len(D.sessions) == 3 and not D.session(toks[0]) and D.session(toks[4])); ck("на диске и в памяти не сам ключ", all(t not in json.dumps(D.sessions) for t in toks)); T[0] += 13 * 3600; ck("сессия кончилась", not D.session(toks[4])); D.kick_all()
ck("чужие ключи", not D.session("") and not D.session("x" * 5000))
# ---- живой сервер
async def main():
    a = make(confirm_mode=True); a.f["web"]["port"] = port = free(); p = a.web; logs = []; a.log = lambda t, l="INFO", *x: logs.append(str(t))
    def add(text="ок, зайду", quote="зайдёшь?", sid=7):
        i = max(list(a.drafts) or [0]) + 1; a.drafts[i] = c_.Draft(i, -5, 100 + i, "Вася <b>", quote, text, "12:00", sid, time.time()); return a.drafts[i]
    c_ = __import__("agent_core")
    def rq(m, path, body=None, h=None, host=None, raw=None):
        k = http.client.HTTPConnection("127.0.0.1", port, timeout=20); hd = {"Host": host or f"127.0.0.1:{port}", **(h or {})}
        b = raw if raw is not None else json.dumps(body).encode() if body is not None else None
        if b is not None: hd.setdefault("Content-Type", "application/json")
        k.request(m, path, b, hd); r = k.getresponse(); t = r.read().decode(); k.close()
        try: j = json.loads(t)
        except ValueError: j = {"html": t}
        return r.status, j, r.headers
    R = lambda *x, **k: asyncio.to_thread(rq, *x, **k)
    ck("запуск", p.start(asyncio.get_running_loop()) == "" and p.running() and p.url() == f"http://127.0.0.1:{port}/")
    ck("порт занят: отказ без падения", "не запустилась" in WP.Panel(a).start(asyncio.get_running_loop()))
    add(); panic_calls = []; panic.trigger = lambda why="": panic_calls.append(why)
    s, j, h = await R("GET", "/"); ck(f"страница входа без данных", s == 200 and "Вася" not in j["html"] and "зайдёшь" not in j["html"] and "скину" not in j["html"]); csp = h["Content-Security-Policy"]
    ck("заголовки", "default-src 'none'" in csp and "unsafe" not in csp and h["X-Frame-Options"] == "DENY" and h["Cache-Control"] == "no-store" and "Python" not in (h["Server"] or "") and "nonce-" in csp)
    for m, path in (("GET", "/api/state"), ("GET", "/api/summary"), ("POST", "/api/act"), ("POST", "/api/pause"), ("POST", "/api/resume"), ("POST", "/api/panic"), ("POST", "/api/logout")):
        s, j, _ = await R(m, path, {} if m == "POST" else None, {"X-Panel": "x"} if m == "POST" else None); ck(f"без входа {path}", s == 401 and set(j) == {"text"})
    ck("без входа паника не сработала", not panic_calls)
    for path in ("/../settings.json", "/settings.json", "/api/settings", "/api/mode", "/%2e%2e/x", "//x"): s, j, _ = await R("GET", path); ck(f"нет пути {path}", s == 404)
    code = p.auth.new_code(); L = {"X-Panel": "login"}
    s, _, _ = await R("POST", "/api/login", {"code": code}, L, host="evil.example"); ck("чужое имя узла", s == 403); s, _, _ = await R("GET", "/", host=f"evil.example:{port}"); ck("подмена DNS", s == 403)
    s, _, _ = await R("POST", "/api/login", {"code": code}, {**L, "Origin": "https://evil.example"}); ck("чужой сайт", s == 403); s, _, _ = await R("POST", "/api/login", {"code": code}, {}); ck("без заголовка", s == 400)
    s, _, _ = await R("POST", "/api/login", None, {**L, "Content-Type": "text/plain"}, raw=json.dumps({"code": code}).encode()); ck("форма", s == 400); s, _, _ = await R("POST", "/api/login", None, L, raw=b"{" + b" " * 9000); ck("большой запрос", s == 400)
    s, _, _ = await R("POST", "/api/login", None, L, raw=b"[1]"); ck("не объект", s == 400); s, _, _ = await R("POST", "/api/login", None, L, raw=b"\xff\xfe"); ck("мусор", s == 400)
    s, j, h = await R("POST", "/api/login", {"code": "AAAA-AAAA"}, L); ck("неверный код", s == 401 and not h.get("Set-Cookie")); s, j, h = await R("POST", "/api/login", {"code": {"a": 1}, "password": [1]}, L); ck("код не строка", s == 401)
    s, j, h = await R("POST", "/api/login", {"code": code}, L); sc = h["Set-Cookie"]; ck("вход по сети", s == 200 and "HttpOnly" in sc and "SameSite=Strict" in sc); K = {"Cookie": sc.split(";")[0]}; tok = sc.split(";")[0][6:]
    s, j, _ = await R("GET", "/api/state", None, K); ck("состояние", s == 200 and len(j["drafts"]) == 1 and j["drafts"][0]["who"] == "Вася <b>" and "Режим" in j["status"]); H = {**K, "X-Panel": j["csrf"]}
    ck("нет лишнего", not any(x in json.dumps(j) for x in (a.s.cloud_key or "НЕТКЛЮЧА", "api_hash", "cloud_key")))
    key = j["drafts"][0]["key"]; s, _, _ = await R("POST", "/api/act", {"what": "send", "key": key}, {**K, "X-Panel": "wrong"}); ck("чужая метка", s == 403 and not sent); s, _, _ = await R("POST", "/api/act", {"what": "send", "key": key}, K); ck("без метки", s == 400 and not sent)
    s, j, _ = await R("POST", "/api/act", {"what": "send", "key": "1.00000000"}, H); ck("чужой ключ черновика", "изменился" in j["text"] and not sent); s, j, _ = await R("POST", "/api/act", {"what": "edit", "key": key}, H); ck("только три действия", j["text"] == "не понял" and not sent)
    a.running = False; s, j, _ = await R("POST", "/api/act", {"what": "send", "key": key}, H); ck("агент выключен: не отправляет", "выключен" in j["text"] and not sent); a.running = True
    s, j, _ = await R("POST", "/api/act", {"what": "send", "key": key}, H); ck(f"отправлено {j}", j["text"] == "отправлено" and len([x for x in sent if x[0] not in ("me", "edit")]) == 1 and not a.drafts); s, j, _ = await R("POST", "/api/act", {"what": "send", "key": key}, H); ck("второй раз нельзя", "уже нет" in j["text"])
    n = len(sent); d1 = add("нет"); s, j, _ = await R("POST", "/api/act", {"what": "no", "key": CT.draft_key(d1)}, H); ck("отклонено", j["text"] == "отклонено" and not a.drafts and len(sent) == n)
    d1 = add("старый"); a.regenerate = lambda i: regen(i)
    async def regen(i): a.drafts[i].text = "новый"; return "новый"
    old = CT.draft_key(d1); s, j, _ = await R("POST", "/api/act", {"what": "more", "key": old}, H); ck("другой вариант", "другой" in j["text"] and d1.text == "новый"); s, j, _ = await R("POST", "/api/act", {"what": "send", "key": old}, H); ck("старый текст уже не подтвердить", "изменился" in j["text"] and len(sent) == n); a.drafts.clear()
    d1 = add(G.BLOCKED); s, j, _ = await R("GET", "/api/state", None, K); ck("остановленный помечен", j["drafts"][0]["blocked"]); s, j, _ = await R("POST", "/api/act", {"what": "send", "key": CT.draft_key(d1)}, H); ck("остановленный не уходит", "защитой" in j["text"] and len(sent) == n); a.drafts.clear()
    s, j, _ = await R("POST", "/api/pause", {}, H); ck("пауза", "Молчу" in j["text"] and a.f["schedule"]["mute_until"] > time.time()); s, j, _ = await R("POST", "/api/resume", {}, H); ck("обычный режим", a.f["schedule"]["mute_until"] == 0)
    mode = a.s.confirm_mode; s, j, _ = await R("GET", "/api/summary", None, K); ck("сводка", s == 200 and isinstance(j["text"], str)); ck("режим не меняется", a.s.confirm_mode == mode)
    s, j, _ = await R("POST", "/api/panic", {}, H); ck("паника", panic_calls == ["панель"] and "выключен" in j["text"])
    d1 = add("после паники"); chk = panic.check; panic.check = lambda: (_ for _ in ()).throw(RuntimeError("паника")); s, j, _ = await R("POST", "/api/act", {"what": "send", "key": CT.draft_key(d1)}, H); ck("после паники не отправить", "не получилось" in j["text"] and len(sent) == n); panic.check = chk; a.drafts.clear()
    a.f["web"]["names"] = "pc.evil"; s, _, _ = await R("GET", "/", host="pc.evil"); ck("имя без «Применить» не действует", s == 403); a.f["web"]["names"] = ""
    s, j, _ = await R("POST", "/api/logout", {}, H); s, _, _ = await R("GET", "/api/state", None, K); ck("выход", s == 401)
    for _ in range(6): s, j, _ = await R("POST", "/api/login", {"code": "BBBB-BBBB"}, L)
    ck("перебор по сети заперт", "слишком много" in j["text"]); code = p.auth.new_code(); s, j, _ = await R("POST", "/api/login", {"code": code}, L); ck("и верный код не поможет", s == 401)
    drop = 0
    for i in range(150):
        try: await R("POST", "/api/login", None, {**L, "Content-Type": "text/plain"}, raw=b"{}" * 2000 if i % 2 else b"{}", host=None if i % 3 else "evil.example")
        except OSError: drop += 1
    ck(f"отказ без обрыва связи {drop}", drop == 0)
    # молчуны не занимают сервер
    hold = [socket.create_connection(("127.0.0.1", port)) for _ in range(30)]; await asyncio.sleep(.5); ck("лишние соединения закрыты, программа жива", threading.active_count() < 40); [x.close() for x in hold]; await asyncio.sleep(.8)
    s, _, _ = await R("GET", "/"); ck("после наплыва отвечает", s == 200)
    ck("в журнале нет кодов и ключей", not any(tok in x or code.replace("-", "") in x or code in x for x in logs) and any("неудачный вход" in x for x in logs))
    p.stop(); await asyncio.sleep(1)
    try: await R("GET", "/"); ck("остановлена", False)
    except OSError: ck("остановлена", True)
    ck("выключенная не слушает", not p.running() and p.url() == "")
    a.f["web"].update(host="0.0.0.0"); ck("плохой адрес не запускается", p.start(asyncio.get_running_loop()) != "" and not p.running())
    a.f["web"].update(host="100.64.0.9", pw=PW); ck("адрес как у Tailscale, но не он", WP.is_tailscale("100.64.0.9") is False and "не от Tailscale" in p.start(asyncio.get_running_loop()) and not p.running())
    ck("обычные адреса не Tailscale", not WP.is_tailscale("192.168.1.5") and not WP.is_tailscale("127.0.0.1")); a.f["web"].update(host="0.0.0.0", pw=""); p.start(asyncio.get_running_loop())
    import doctor; rows = await doctor.run(a); ck("doctor молчит о выключенной", not any("Панель" in r[0] for r in rows)); a.f["web"]["on"] = True; rows = await doctor.run(a); ck("doctor о незапущенной", any("Панель" in r[0] and r[1] == doctor.WARN and "слушать" in r[3] for r in rows)); a.f["web"]["on"] = False
    # экспорт, копия
    a.f["web"].update(on=True, pw=PW, host="127.0.0.1"); t = X.export_all(a.s, a.f, a.kb, a.versions, True, True); ck("в экспорт не попадает", "scrypt$" not in t and '"web"' not in t)
    F.save_json(F.APP_DIR / "features.json", a.f.d); F.save_json(F.APP_DIR / "settings.json", {"enabled": False, "confirm_mode": True}); b = F.make_backup(); F.restore_backup(b); ck("копия панель не открывает", F.load_json(F.APP_DIR / "features.json", {})["web"]["on"] is False)
asyncio.run(main()); done()
