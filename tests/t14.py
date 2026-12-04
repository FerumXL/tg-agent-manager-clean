import sys, json, threading, http.server, asyncio, types, os
sys.path.insert(0, sys.argv[1])
import agent_core as c
hits=[]; mode=["ok"]
class H(http.server.BaseHTTPRequestHandler):
    def log_message(self,*a): pass
    def do_POST(self):
        b=json.loads(self.rfile.read(int(self.headers["Content-Length"]))); hits.append((self.path,b,self.headers["Authorization"]))
        if mode[0]=="old" and "max_completion_tokens" in b: self.send_response(400); self.end_headers(); return
        if mode[0] in("402","429","500","403b"):
            self.send_response(int(mode[0][:3])); self.end_headers(); self.wfile.write(b"insufficient balance"); return
        if mode[0]=="401": self.send_response(401); self.end_headers(); return
        if mode[0]=="redir": self.send_response(302); self.send_header("Location","http://127.0.0.1:%d/x"%P); self.end_headers(); return
        self.send_response(200); self.end_headers(); self.wfile.write(json.dumps({"choices":[{"message":{"content":("Тип: ВЛАДЕЛЕЦ" if kind[0]=="ВЛАДЕЛЕЦ" else "мусор без формата" if kind[0]=="КТО" else "Тип: ОТВЕТ\nТекст: "+(mode[1] if len(mode)>1 else "норм ответ из облака"))}}]}).encode())
    def do_GET(self):
        self.send_response(200); self.end_headers(); self.wfile.write(json.dumps({"data":[{"id":"b"},{"id":"text-embed-1"},{"id":"a"}]}).encode())
srv=http.server.ThreadingHTTPServer(("127.0.0.1",0),H); P=srv.server_port; threading.Thread(target=srv.serve_forever,daemon=True).start()
s=c.Settings(cloud_on=True,cloud_url=f"http://127.0.0.1:{P}/v1",cloud_key="KEYSECRET",group_id=-5,signature="",debounce_sec=0,confirm_mode=False,api_hash="",urgent_to_saved=False)
logs=[]; a=c.Agent(s,lambda k,d:None); a.log=lambda t,l="INFO": logs.append(a._redact(t)); a.liked_for=lambda t:[]; a._bump=lambda k:None
kind=["МОЛЧУ"]; a.ollama.chat=a.ollama.embed=lambda *x,**k: (_ for _ in ()).throw(AssertionError("OLLAMA"))
G=lambda q,chat=True: a.generate(q,f"Переписка:\nВася: {q} @vasya_1 +79001234567\nВладелец: ага\n\nОтветь на последнее сообщение: «{q}»",None,[],chat)
def ck(n,x): print("OK " if x else "FAIL",n)
ck("answer",G("как жизнь")=="норм ответ из облака"); u=hits[-1][1]["messages"][1]["content"]
ck("anon",not any(x in u for x in("Вася","vasya","+7900")) and "Друг 1" in u and "Владелец:" in u); print(u)
n=len(hits); ck("no chat flag",G("как жизнь",False)=="" and len(hits)==n)
kind[0]="ВЛАДЕЛЕЦ"; ck("urgent",G("где ты")=="СРОЧНО" and len(hits)==n+1)
kind[0]="КТО"; ck("who",G("ты кто")=="" and len(hits)==n+3)
kind[0]="МОЛЧУ"; ck("money ans",G("взял за 3к")=="норм ответ из облака"); n=len(hits); ck("dm words",G("займи денег",False)=="СРОЧНО" and len(hits)==n); ck("models",a.cloud.models()==["a","b"])
s.cloud_on=False; a.ollama.chat=lambda *x,**k:"Тип: МОЛЧУ"; ck("ollama only",G("как жизнь")=="" and len(hits)==n); s.cloud_on=True
mode[0]="old"; ck("old api",G("как")=="норм ответ из облака")
mode[0]="401"; ck("401",G("как")=="" and "неверный ключ" in " ".join(logs[-3:]))   # 3.0: дальше запасная местная
n=len(hits); mode[0]="redir"; ck("redirect",G("как")=="" and len(hits)==n+1)
mode[:]=["ok","давай встретимся, приду"]; n=len(hits); ck("overreach",G("как")=="" and len(hits)==n+2)
mode[:]=["ok"]; s.cloud_url="http://evil.example/v1"; ck("http refused",G("как")=="" and "https" in " ".join(logs[-3:])); s.cloud_url=f"http://127.0.0.1:{P}/v1"

LK=["МОЛЧУ"]; a.prompt_for=lambda *x:"LOCAL"
def oc(sy,u,**k): return "Тип: "+LK[0] if sy==c.SECRETARY_PROMPT else "ответ квена"
def dead(*x,**k): raise OSError("down")
for md in("402","429","403b"):
    mode[:]=[md]; a.ollama.chat=oc; a.cloud._blocked=0; n=len(hits); ck("fb "+md,G("как")=="ответ квена" and len(hits)==n+1)
    ck("blocked "+md,G("как")=="ответ квена" and len(hits)==n+1)
LK[0]="ВЛАДЕЛЕЦ"; ck("fb urgent",G("как")=="СРОЧНО"); LK[0]="МОЛЧУ"; ck("fb money",G("займи денег")=="")
ck("fb DM silent",G("как",False)=="")
a.ollama.chat=dead; ck("ollama dead",G("как")=="" and G("займи денег")=="СРОЧНО")
s.cloud_fallback=False; a.ollama.chat=oc; ck("fb off",G("как")==""); s.cloud_fallback=True
a.cloud._blocked=0; mode[:]=["500"]; ck("500 -> fb (3.0)",G("как")=="ответ квена")
mode[:]=["ok"]; a.cloud._count=600; ck("day limit",G("как")=="ответ квена"); a.cloud._count=0
ck("back to cloud",G("как")=="норм ответ из облака"); a.ollama.chat=dead
ck("no key in logs",not any("KEYSECRET" in x for x in logs))
sent=[]
class Cl:
    def iter_messages(self,*x,**k):
        async def g():
            if False: yield
        return g()
    async def send_message(self,*x,**k): sent.append(x); return types.SimpleNamespace(id=1)
a.client=Cl()
I=[3]   # 3.0: на одно сообщение второй раз не отвечаем, поэтому id разные
def ev(chat,priv,men):
    async def gs(): return types.SimpleNamespace(username="vasya_1",first_name="В")
    async def gc(): return types.SimpleNamespace(title="G",username=None)
    I[0]+=1
    return types.SimpleNamespace(sender_id=7,chat_id=chat,is_private=priv,id=I[0],raw_text="как жизнь",message=types.SimpleNamespace(mentioned=men,is_reply=False),get_sender=gs,get_chat=gc)
async def main():
    for nm,e,w in(("friends+tag",ev(-5,False,True),1),("friends no tag",ev(-5,False,False),0),("other group",ev(-6,False,True),0),("DM",ev(7,True,True),0)):
        n=len(hits); await a._handle(e); ck(nm,len(hits)-n==w)
    a._last_said.clear(); await a._handle(ev(-5,False,True)); a._last_said.clear(); await a._handle(ev(-5,False,True))
    n=len(hits); a._last_said.clear(); await a._handle(ev(-5,False,True)); ck("spat pause",len(hits)==n and len(sent)==3)
asyncio.run(main())
os.environ["QT_QPA_PLATFORM"]="offscreen"

s2=c.Settings(signature="",group_id=-5,all_chats=False); b=c.Agent(s2,lambda k,d:None); b.log=lambda *x:None; b._bump=lambda k:None
b.client=Cl(); asyncio.run(b._send(-5,77,"привет","w","q")); ck("sent no trailing",sent[-1][1]=="привет")
b2=c.Agent(s2,lambda k,d:None); ck("sent persisted",(-5,1) in b2._sent_ids)
async def ctx():
    async def g():
        for i,o in((1,True),(9,True)): yield types.SimpleNamespace(id=i,out=o,text="t%d"%i,voice=None,sender_id=0)
    b2.client=types.SimpleNamespace(iter_messages=lambda *x,**k:g()); return await b2._context(-5)
r=asyncio.run(ctx()); ck("context agent vs me","Агент: t1" in r and "Владелец: t9" in r)
got=[]
async def om(chat):
    b2._handle=lambda e,*x: got.append(1) or asyncio.sleep(0)
    e=ev(chat,chat>0,True); e.is_channel=False;e.is_group=chat<0;b2.me_id=99; e.message.mentioned=True; await b2._on_message(e); await asyncio.sleep(0.01)
asyncio.run(om(7)); ck("dm off",not got); asyncio.run(om(-5)); ck("group on",len(got)==1); s2.all_chats=True; asyncio.run(om(7)); ck("dm on",len(got)==2)
a.cloud._tokens=5; a.cloud._save_usage(); ck("usage persisted",c.Cloud(s).usage()==(a.cloud._count,5))
s.about="делаю мод"; ck("about in prompts","делаю мод" in c.cloud_prompt(s,[]) and "делаю мод" in c.system_prompt(s))
import app; print("app import ok")
