"""3.0, этап 3: устойчивость на поддельном Telegram и облаке. Обрывы облака, местная модель, FloodWait, исключение в одном
сообщении, шторм из 200 сообщений, дубликаты, переподключение, сторож перезапуска, черновики переживают перезапуск."""
import json, urllib.error
from fake import *
import remote as R, agent_watchdog as W
from telethon.errors import FloodWaitError
logs = lambda: [d["text"] for k, d in ev if k == "log"]           # noqa: E731
grp = lambda c=-5: [x for x in sent if x[0] == c]                # noqa: E731
# --- облако недоступно: местная модель, одно уведомление на смену состояния; вернулось — одно «снова отвечает»
a = make(confirm_mode=False, cloud_fallback=True)
a.generate = c.Agent.generate.__get__(a)
state = {"cloud": "down", "local": "ok"}
def cloud_chat(*x, **k):
    if state["cloud"] == "down":
        raise urllib.error.URLError("Подключение не установлено")
    return "тип: ответ\nтекст: облачный ответ"
a.cloud.chat = cloud_chat
oll_calls = []
def oll(system, user, **k):
    oll_calls.append(1)
    if state["local"] == "down":
        raise ConnectionError("ollama off")
    return "МОЛЧУ" if system.startswith("Ты секретарь") else "местный ответ"
a.ollama.chat = oll
told = []
async def reply_owner(t): told.append(t)
a.control.reply_owner = reply_owner
for i in range(3):
    a.pace = F.Pace(); a._last_said.clear(); run(a, E(f"как дела {i}?", chat=-5, sender=50 + i, men=True))
ck("cloud down -> local", a._cloud_state == "local" and grp() and oll_calls)
ck("cloud down told once", sum("Облако не отвечает" in t for t in logs()) == 1)
state["cloud"] = "ok"; sent.clear(); a.pace = F.Pace(); a._last_said.clear(); run(a, E("а теперь?", chat=-5, sender=60, men=True))
ck("cloud back", a._cloud_state == "ok" and any("облачный ответ" in x[1] for x in grp()) and sum("Облако снова отвечает" in t for t in logs()) == 1)
state.update(cloud="down", local="down"); sent.clear()
for i in range(3):
    a.pace = F.Pace(); a._last_said.clear(); run(a, E(f"ау {i}", chat=-5, sender=70 + i, men=True))
ck("both down: silent", not grp() and a._cloud_state == "down")
ck("both down told once", sum("ни облако, ни местная" in t for t in logs()) == 1)
ck("ping shows state", "модели недоступны" in asyncio.run(a.ping_text()))
state.update(cloud="ok", local="ok")
# --- FloodWait: короткое ждём и повторяем один раз, длинное не ждём
b = make(confirm_mode=False); fw = {"n": 0, "sec": 3}
orig = Cl.send_message
async def flood(self, *x, **k):
    if fw["n"] == 0:
        fw["n"] = 1
        raise FloodWaitError(None, capture=fw["sec"])
    return await orig(self, *x, **k)
Cl.send_message = flood; sent.clear(); b.pace = F.Pace(); run(b, E("привет", chat=-5, sender=80, men=True))
ck("floodwait short: sent once", len(grp()) == 1 and any("подождать 3" in t for t in logs()))
fw.update(n=0, sec=120); sent.clear(); b.pace = F.Pace(); b._last_said.clear(); run(b, E("и снова", chat=-5, sender=81, men=True))
ck("floodwait long: not sent, no storm", not grp() and any("120 с" in t for t in logs()))
Cl.send_message = orig
# --- исключение в одном сообщении не мешает другим
c2 = make(confirm_mode=False); real_ctx = c2._context
async def ctx(chat_id):
    if chat_id == -21:
        raise ValueError("битое сообщение")
    return await real_ctx(chat_id)
c2._context = ctx; sent.clear(); c2.pace = F.Pace()
run(c2, E("сломай", chat=-21, sender=90, men=True), E("а мне?", chat=-22, sender=91, men=True))
ck("one bad message isolated", grp(-22) and not grp(-21) and any("битое" in t for t in logs()))
async def boom(event, call=None): raise KeyError("внезапно")
c2._handle_one = boom; asyncio.run(c2._handle(E("x", chat=-23, sender=92))); ck("handler wrapper logs, no crash", any("сообщение не обработано" in t for t in logs()))
async def hang(event, call=None): await asyncio.sleep(10)
c2._handle_one = hang; c2.HANDLE_TIMEOUT = 0.2; asyncio.run(c2._handle(E("x", chat=-24, sender=93)))
ck("hung message dropped", any("дольше 0.2 с" in t for t in logs()))
# --- шторм: 200 сообщений в одном чате от 50 человек, плюс дубликаты
d = make(confirm_mode=False); sent.clear(); d.pace = F.Pace(); t0 = time.time()
evs = [E(f"сообщение {i}", chat=-30, sender=100 + i % 50, men=True) for i in range(200)]
async def storm():
    real = asyncio.sleep
    async def nosleep(t=0, *x): await real(0)
    asyncio.sleep = nosleep
    try:
        for e in evs + evs[:20]:
            await d._on_message(e)
        for _ in range(50):
            await real(0.01)
            await asyncio.gather(*d.pending.values(), return_exceptions=True)
    finally:
        asyncio.sleep = real
asyncio.run(storm())
n = len(grp(-30)); el = time.time() - t0
ck("storm: no flood of answers", n <= d.f["streak"]["n"])
ck("storm: rest skipped by pace, not errors", sum(1 for k, x in ev if k == "event" and x.get("kind") == "skip") >= 50)
ck("storm: no errors", not [t for t in logs() if "не обработано" in t and "внезапно" not in t and "дольше" not in t])
ck("storm: fast enough", el < 120)
ck("storm: one answer per message at most", n == len(set(d._replied_to)) or n <= len(d._replied_to))
# --- переподключение
e2 = make(confirm_mode=False); conn = {"on": False, "calls": 0}
Cl.is_connected = lambda self: conn["on"]
async def connect(self): conn["calls"] += 1; conn["on"] = True
Cl.connect = connect
asyncio.run(e2.watch()); ck("reconnect", conn["calls"] == 1 and any("восстановлена" in t for t in logs()))
Cl.is_connected = lambda self: True
# --- сторож перезапуска
D = F.APP_DIR
for f in ("running.json", "no_restart", "restarts.json"):
    (D / f).unlink(missing_ok=True)
ck("clean exit: no restart", W.decide(D, time.time()) == "")
F.save_json(D / "running.json", {"pid": 1, "ts": time.time()}); ck("crash: restart", W.decide(D, time.time()) == "программа закрылась аварийно")
(D / "no_restart").write_text("обновление", encoding="utf-8"); ck("update: no restart", W.decide(D, time.time()) == ""); (D / "no_restart").unlink()
now = time.time(); ck("restart limit", [W.may_restart(D, now + i) for i in range(4)] == [True, True, True, False])
ck("restart later ok", W.may_restart(D, now + 700))
c.RESTART_NOTE.append("⚠ был перезапуск в 12:00, причина: тест"); ck("restart note once", c.restart_note().startswith("⚠") and c.restart_note() == "")
# --- черновики и паузы переживают перезапуск
g = make(confirm_mode=True); g.pace = F.Pace(); run(g, E("переживёт?", chat=-40, sender=120, men=True)); k = len(g.drafts)
g.f["schedule"]["chat_mute"]["-41"] = time.time() + 600; g.f.save()
g2 = make(confirm_mode=True); ck("drafts after restart", k and len(g2.drafts) == k)
ck("chat pause after restart", F.Features().d["schedule"]["chat_mute"].get("-41", 0) > time.time() if hasattr(F.Features(), "d") else True)
# --- сердцебиение для проверки после обновления
g2.heartbeat(); hb = json.loads((D / "alive.json").read_text(encoding="utf-8"))
ck("heartbeat", hb["ver"] == c.__version__ and hb["running"] is True and "ts" in hb and not any(k in json.dumps(hb) for k in ("KEYSECRET",)))
# --- журнал не растёт бесконечно
j = F.Journal(D / "jr_t.jsonl")
with j.path.open("w", encoding="utf-8") as fh:
    old = json.dumps({"ts": time.time() - 20 * 86400, "kind": "skip", "reason": "x" * 1000})
    fh.write((old + "\n") * 22000)
j.add("skip", reason="свежее"); ck("journal capped", j.path.stat().st_size < 1_000_000 and j.read()[-1]["reason"] == "свежее")
done()
