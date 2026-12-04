"""Общие подставные Telegram и облако для тестов."""
import asyncio, types, time, sys, os, shutil, json
sys.path.insert(0, sys.argv[1])
import features as F
for p in F.APP_DIR.glob("*"):
    shutil.rmtree(p) if p.is_dir() else p.unlink()
import agent_core as c
bad, n = [], [0]
def ck(name, x):
    n[0] += 1
    if not x: bad.append(name); print("FAIL", name)
def done(): print(f"проверок {n[0]}, провалов {len(bad)}", bad)
sent, ev, gen, hist = [], [], [], []
class Cl:
    async def send_message(self, *x, **k):
        sent.append(x); return types.SimpleNamespace(id=len(sent) + 1000)
    def iter_messages(self, *x, **k):
        async def g():
            for m in hist: yield m
        return g()
    async def edit_message(self, *x, **k): sent.append(("edit",) + x)
    def is_connected(self): return True
    def remove_event_handler(self, *x): pass
def make(**kw):
    s = c.Settings(**{**dict(group_id=-5, group_title="G", signature="", debounce_sec=0, confirm_mode=False, urgent_to_saved=False,
                   cloud_on=True, cloud_url="https://x.invalid/v1", cloud_key="KEYSECRET"), **kw})
    a = c.Agent(s, lambda k, d: ev.append((k, d))); a.client = Cl(); a.me_id = 99; a.running = True
    a.f["pace"]["typing"] = False; a.f["schedule"]["own_pause_min"] = 0
    def fake(last, user, avoid=None, seen=None, chat=False, ctx=None):
        gen.append((last, user, chat, ctx)); return "другой" if avoid else "ок ответ"
    a.generate = fake
    return a
eid = [0]
def M(text, out=False, sender=7, mid=0, name="Вася", **k):
    eid[0] += 1
    async def gs(): return types.SimpleNamespace(username="vasya_1", first_name=name, bot=False)
    return types.SimpleNamespace(**{**dict(id=mid or eid[0], text=text, raw_text=text, out=out, sender_id=99 if out else sender, get_sender=gs, voice=None, chat_id=-5,
                                 is_reply=False, reply_to_msg_id=None, fwd_from=None, mentioned=False, media=None), **k})
def E(text, chat=-5, sender=7, men=False, reply=None, fwd=None, msg=None):
    m = msg or M(text, sender=sender); m.mentioned = men; m.is_reply = reply is not None; m.fwd_from = fwd; m.raw_text = text
    async def gs(): return types.SimpleNamespace(username="vasya_1", first_name="Вася", bot=False)
    async def gc(): return types.SimpleNamespace(title="G", username=None)
    async def gr(): return reply
    return types.SimpleNamespace(sender_id=sender, chat_id=chat, is_private=chat > 0, is_group=chat < 0, is_channel=False, id=m.id, raw_text=text,
                                 message=m, get_sender=gs, get_chat=gc, get_reply_message=gr)
def run(a, *es, out=False):
    real = asyncio.sleep
    async def nosleep(t=0, *x): await real(0)
    async def go():
        asyncio.get_running_loop().set_exception_handler(h)
        for e in es:
            await (a._on_outgoing(e) if out else a._on_message(e))
            for _ in range(60): await real(0.003)
            await asyncio.gather(*a.pending.values(), return_exceptions=True)
            for _ in range(30): await real(0.003)
    a._last_said.clear(); a.pending.clear(); asyncio.sleep = nosleep
    h = lambda l, c: print("ОШИБКА", repr(c.get("exception")))
    
    try: asyncio.run(go())
    finally: asyncio.sleep = real
