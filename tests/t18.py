from fake import *
import control as K, panic, threading, http.server, ctypes
TOK="123456789:"+"A"*35
ck("parse",[K.parse_reply(x)[0] for x in ("+","Ок","да!","отправить","?","другой вариант","ещё","-","нет","отклонить","👍","👎")]==["send"]*4+["more"]*3+["no"]*3+["send","no"])
ck("parse other",K.parse_reply("=сам напишу")==("edit","сам напишу") and all(K.parse_reply(x)[0]=="" for x in ("","=","привет","не знаю","дай подумать","нет, не так")))
a=make(confirm_mode=True); a.f["control"]["saved"]=True
O=lambda t,reply_to=None,fwd=None: (lambda e:(setattr(e.message,"reply_to_msg_id",reply_to),setattr(e.message,"out",True),e)[2])(E(t,chat=99,sender=99,fwd=fwd))
me=lambda: [x for x in sent if x[0]=="me"]
toG=lambda: [x for x in sent if x[0]==-5]
run(a,E("как дела",men=True)); d=list(a.drafts.values())[0]
ck("dup to saved",len(me())==1 and "Черновик №1" in me()[0][1] and "ок ответ" in me()[0][1] and me()[0][1].startswith(K.MARK) and not toG())
mid=next(iter(a.control.saved))
run(a,O("привет",reply_to=mid),out=True); ck("unclear",not toG() and "не понял" in me()[-1][1] and d.id in a.drafts)
run(a,O("+"),out=True); ck("plain + ignored",not toG())
run(a,O("+",reply_to=mid,fwd=object()),out=True); ck("forwarded + ignored",not toG())
run(a,E("+",chat=-5,sender=8,reply=M("x",out=True))); ck("foreign + ignored",all("ок ответ"!=x[1] or x[0]=="me" for x in toG()))
[a.drop_draft(i) for i in list(a.drafts) if i!=d.id]
run(a,O("?",reply_to=mid),out=True); ck("more",d.text=="другой" and not toG() and any(x[0]=="edit" and "другой" in x[3] for x in sent) and ("draft_text",{"id":d.id,"text":"другой"}) in ev)
run(a,O("+",reply_to=mid),out=True); ck("send",toG()[-1][1]=="другой" and d.id not in a.drafts and ("draft_gone",{"id":d.id}) in ev and any(x[0]=="edit" and "отправлен" in x[3] for x in sent))
n=len(toG()); run(a,O("+",reply_to=mid),out=True); ck("second + nothing",len(toG())==n)
a.pace=F.Pace(); run(a,E("ещё вопрос",men=True,sender=21)); d=list(a.drafts.values())[-1]; mid=max(a.control.saved); run(a,O("=своими словами",reply_to=mid),out=True); ck("edit",toG()[-1][1]=="своими словами" and not a.drafts)
a.pace=F.Pace(); run(a,E("третий",men=True,sender=22)); mid=max(a.control.saved); n=len(toG()); run(a,O("-",reply_to=mid),out=True); ck("reject",len(toG())==n and not a.drafts)
# номера и старый ключ
a.pace=F.Pace(); run(a,E("четвёртый",men=True,sender=23)); d=list(a.drafts.values())[-1]; old=K.draft_key(d); d.text="правка в окне"
ck("stale key",asyncio.run(a.control.act("send",old))=="черновик изменился, смотрите новый текст" and len(toG())==n)
run(a,O("/drafts"),out=True); ck("/drafts","правка в окне" in me()[-1][1]); run(a,O("/no"),out=True); ck("/no empty","номер" in me()[-1][1])
run(a,O(f"/ok {d.id}"),out=True); ck("/ok",toG()[-1][1]=="правка в окне"); run(a,O("/ok 777"),out=True); ck("/ok none","уже нет" in me()[-1][1])
run(a,O("/help"),out=True); ck("help marked",me()[-1][1].startswith(K.MARK) and a.f["schedule"]["away_until"]==0)
h=me()[-1][1]; e=O(h); run(a,e,out=True); ck("own help not command",a.f["schedule"]["away_until"]==0)
a.f["control"]["saved"]=False; a.pace=F.Pace(); k=len(me()); run(a,E("пятый",men=True,sender=24)); ck("saved off",len(me())==k and len(a.drafts)==1)
# двойное подтверждение одновременно
d=list(a.drafts.values())[0]; n=len(toG())
async def slow(*x,**k): await asyncio.sleep(.05); sent.append(x); return types.SimpleNamespace(id=5000)
async def both():
    r=a.client.send_message; a.client.send_message=slow
    res=await asyncio.gather(a.control.act("send",K.draft_key(d)),a.send_draft(d.id),a.control.act("send",K.draft_key(d))); a.client.send_message=r; return res
asyncio.run(both()); ck("no double send",len(toG())==n+1)
# ошибка отправки: черновик цел
a.pace=F.Pace(); run(a,E("шестой",men=True,sender=25)); d=list(a.drafts.values())[0]
async def boom(*x,**k): raise OSError("сеть")
r=a.client.send_message; a.client.send_message=boom
try: asyncio.run(a.control.act("send",K.draft_key(d))); ck("err",False)
except OSError: ck("err keeps draft",d.id in a.drafts and not a._sending and not a.control._busy)
a.client.send_message=r
# --- бот: подставной сервер Bot API
hits=[]; ups=[]
class H(http.server.BaseHTTPRequestHandler):
    def log_message(s,*x): pass
    def do_POST(s):
        b=json.loads(s.rfile.read(int(s.headers["Content-Length"]))); m=s.path.rsplit("/",1)[-1]; hits.append((m,b,s.path))
        if m=="bad": s.send_response(401); s.end_headers(); s.wfile.write(b'{"ok":false,"description":"Unauthorized"}'); return
        res={"getMe":{"username":"my_bot"},"sendMessage":{"message_id":len(hits)},"getUpdates":[]}.get(m,True)
        if m=="getUpdates" and ups and b.get("offset")!=-1: res=[ups.pop(0)]
        s.send_response(200); s.end_headers(); s.wfile.write(json.dumps({"ok":True,"result":res}).encode())
sv=http.server.ThreadingHTTPServer(("127.0.0.1",0),H); threading.Thread(target=sv.serve_forever,daemon=True).start()
B=a.control.bot; B.base=f"http://127.0.0.1:{sv.server_port}"
for bad_ in ("привет","123:короткий"):
    try: B.set_token(bad_); ck("bad token",False)
    except ValueError: ck("bad token",True)
B.set_token(TOK); ck("token stored",K.BotApi().token==TOK and TOK not in a._redact("x "+TOK) and TOK not in F.export_settings(a.s,a.f,True))
try: B.call("bad")
except RuntimeError as e: ck("error no token",TOK not in str(e) and "401" in str(e))
B2=K.BotApi(base="http://127.0.0.1:1"); B2.d={"token":TOK}
try: B2.call("x")
except RuntimeError as e: ck("conn error no token",TOK not in str(e))
ck("getMe",asyncio.run(a.control.check_bot())=="my_bot")
a.f["control"]["bot"]=True; a.pace=F.Pace(); hits.clear(); run(a,E("через бота",men=True,sender=30)); d=list(a.drafts.values())[-1]
m_=[b for m,b,_ in hits if m=="sendMessage"]; ck("bot draft",len(m_)==1 and m_[0]["chat_id"]==99 and [x["text"] for row in m_[0]["reply_markup"]["inline_keyboard"] for x in row]==["Отправить","Другой вариант","Править","Отклонить"])
cb=lambda data,frm: {"update_id":1,"callback_query":{"id":"1","from":{"id":frm},"data":data}}
n=len(toG()); asyncio.run(a.control.on_update(cb("send|"+K.draft_key(d),555))); ck("foreign press",len(toG())==n and d.id in a.drafts)
asyncio.run(a.control.on_update({"update_id":2,"message":{"from":{"id":555},"chat":{"type":"private"},"text":"/panic"}})); ck("foreign panic",not panic.active())
asyncio.run(a.control.on_update(cb("send|1.deadbeef",99))); asyncio.run(a.control.on_update(cb("rm|"+K.draft_key(d),99))); asyncio.run(a.control.on_update(cb("",99))); ck("junk press",len(toG())==n and d.id in a.drafts)
asyncio.run(a.control.on_update(cb("more|"+K.draft_key(d),99))); ck("bot more",d.text=="другой")
asyncio.run(a.control.on_update(cb("send|"+K.draft_key(d),99))); ck("bot send",len(toG())==n+1 and d.id not in a.drafts)
hits.clear(); asyncio.run(a.control.on_update({"message":{"from":{"id":99},"chat":{"type":"private"},"text":"/status"}})); ck("bot status","Агент работает" in hits[-1][1]["text"])
hits.clear(); asyncio.run(a.control.on_update({"message":{"from":{"id":99},"chat":{"type":"group"},"text":"/status"}})); asyncio.run(a.control.on_update({"message":{"from":{"id":99},"chat":{"type":"private"},"text":"/pause","forward_origin":{}}})); time.sleep(.3); ck("bot group/forward ignored",not [h for h in hits if h[0]!="editMessageText"] and a.f["schedule"]["mute_until"]==0)
a.running=False; asyncio.run(a.control.on_update(cb("send|1",99))); hits[:]=[h for h in hits if h[0]!="editMessageText"]; ck("bot off when agent off",not hits); a.running=True
async def poll():
    ups.append({"update_id":7,"message":{"from":{"id":99},"chat":{"type":"private"},"text":"/away 5"}}); a.control.start(); await asyncio.sleep(1); a.control.stop(); await asyncio.sleep(.05)
hits.clear(); asyncio.run(poll()); ck("poll",a.f["schedule"]["away_until"]>time.time() and hits[0][1]["offset"]==-1 and any(b.get("offset")==8 for m,b,_ in hits if m=="getUpdates"))
# --- паника
a.s.enabled=True; a.s.save(); a.f["control"]["bot"]=False; a.pace=F.Pace(); run(a,E("ждёт",men=True,sender=40)); nd=len(a.drafts); n=len(toG()); a.s.confirm_mode=False
async def pan():
    a._loop=asyncio.get_running_loop(); a._handler=a._out_handler=1
    t=asyncio.ensure_future(a._on_message(E("успеет?",men=True,sender=41))); a.s.debounce_sec=.2; await t
    t0=time.time(); await a._on_outgoing(O("/panic")); dt=time.time()-t0
    await asyncio.sleep(.6); return dt
dt=asyncio.run(pan()); st=json.load(open(F.APP_DIR/"settings.json",encoding="utf-8"))
ck("panic fast",dt<.2); ck("panic stops",not a.running and len(toG())==n and st["enabled"] is False and panic.FLAG.exists() and a._handler is None); ck("panic keeps queue",len(json.load(open(F.APP_DIR/"drafts.json",encoding="utf-8")))==nd)
ck("panic ack",panic._ack.is_set())
for fn in (lambda:a._send(-5,1,"x","w","q"),lambda:a.send_draft(list(a.drafts)[0]),a.start,lambda:a.control.act("send","1")):
    try: asyncio.run(fn()); ck("panic gate",False)
    except RuntimeError as e: ck("panic gate","паника" in str(e))
ck("flag survives restart",panic.active()); panic._stop.clear(); ck("flag alone",panic.active()); panic.clear(); ck("cleared",not panic.active())
# ошибки в остальном коде не мешают
def broken(r): raise ZeroDivisionError
panic._listeners.insert(0,broken); got=[]; panic.listen(got.append); (F.APP_DIR/"settings.json").write_text("{мусор",encoding="utf-8"); panic.trigger("т"); ck("broken listener + settings",panic.active() and got==["т"]); panic.clear(); panic._listeners[:]=[]
# зависшая программа: сторож завершает процесс
ex=[]; panic.exit_fn=ex.append; panic.hard_exit=True; t=time.time(); panic.trigger("завис"); time.sleep(4.6); ck("watchdog",ex==[3]); panic.clear(); ex.clear(); panic.trigger("ок"); panic.ack(); time.sleep(4.6); ck("no watchdog after ack",not ex); panic.clear(); panic.hard_exit=False
# настоящая клавиша Windows: регистрируем, но не нажимаем, шлём событие своему потоку
ok=panic.set_hotkey("ctrl+alt+shift+x"); ck("hotkey registered",ok and panic.hotkey_ok())
if ok:
    ctypes.windll.user32.PostThreadMessageW(panic._hotkey.tid,0x0312,1,0); time.sleep(.5); ck("hotkey fires",panic.active()); panic.clear(); t=panic._hotkey; ck("rebind",panic.set_hotkey("ctrl+shift+f10") and not t.is_alive()); panic.set_hotkey(""); ck("hotkey off",not panic.hotkey_ok())
done()
