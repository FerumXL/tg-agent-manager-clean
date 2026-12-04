import re
from fake import *
import remote as R, panic, control as K
# --- разбор
P=lambda t: R.parse(t,"me")
ck("aliases",[P(x) for x in ("/off","/ВЫКЛ"," / Status ","/статус","/chat  off","/чат выкл","/д","/агент x",".д шутка","/agent")]==
   [("off",""),("off",""),("status",""),("status",""),("chat","off"),("chat","выкл"),("d",""),("d","x"),("d","шутка"),("d","")])
ck("not commands",all(P(x) is None for x in ("привет /off",".off","/ok@other_bot 5","/unknown","","> /off","/")))
now=time.mktime((2026,12,4,10,0,0,0,0,-1))
ck("durations",[R.hm(R.duration(x,now)[0],now) for x in ("2ч","30м","1ч30м","90","18:00","до 9")]==["12:00","10:30","11:30","11:30","18:00","05.12 09:00"])
ck("duration note",R.duration("2ч на тренировке",now)[1]=="на тренировке" and R.duration("на тренировке",now)==(0.0,"на тренировке"))
cd=R.Codes(); x=cd.issue("on",now); ck("code ok",cd.check("on",x,now+5) and not cd.check("on",x,now+6))
x=cd.issue("on",now); ck("code expires",not cd.check("on",x,now+200))
x=cd.issue("on",now); [cd.check("on","0000",now) for _ in range(3)]; ck("code burns after 3",not cd.check("on",x,now))
rt=R.Rate(3,60); ck("rate",[rt.ok(now+i) for i in range(4)]==[True,True,True,False] and rt.ok(now+70))
ck("d kinds",[R.d_kind(x)[0] for x in ("коротко","3 варианта","шутка","вежливо отказать","перепиши мой текст","согласись, но занят")]==["short","three","joke","refuse","rewrite",""]
   and R.d_kind("шутка про кота")[1]=="про кота")
# --- агент
dele=[]
async def delm(self,chat,ids,revoke=False): dele.append((chat,tuple(ids),revoke))
Cl.delete_messages=delm
a=make(confirm_mode=False); a.f["control"]["saved"]=True; a.f["control"]["feedback"]="saved"   # 3.0: старое поведение, новое в t32
sw=[]
async def on_remote(on): sw.append(on); a.running=on
a.on_remote=on_remote
def O(t,chat=-5,fwd=None,via=None):
    e=E(t,chat=chat,sender=99,fwd=fwd); e.message.out=True; e.message.via_bot_id=via; return e
me=lambda: [x for x in sent if x[0]=="me"]
grp=lambda: [x for x in sent if x[0]==-5]
last=lambda: me()[-1][1] if me() else ""
def cmd(t,chat=-5,**k): a._rate=R.Rate(99,60); run(a,O(t,chat,**k),out=True); return last()
r=cmd("/status"); ck("status to saved","Версия" in r and r.startswith(K.MARK) and not grp())
ck("cmd deleted",dele and dele[-1]==(-5,(eid[0],),True))
ck("cmd not my message",-5 not in a.last_owner_chat)
n=len(dele); cmd("/status",chat=99); ck("saved not deleted",len(dele)==n)
a.f["control"]["delete_cmd"]=False; cmd("/ver"); ck("delete off",len(dele)==n and "TG Agent Manager" in last()); a.f["control"]["delete_cmd"]=True
ck("journal cmd",any(r_["kind"]=="cmd" and r_["quote"]=="/ver" and "answer" not in r_ for r_ in a.journal.read(0)))
# вкл/выкл
cmd("/выкл"); ck("off",sw==[False] and not a.running and "выключен" in last())
cmd("/off"); ck("off twice","уже выключен" in last() and sw==[False])
r=cmd("/on"); code=re.search(r"/on (\d{4})",r); ck("on asks code",code and sw==[False])
cmd("/on 0000"); ck("wrong code",sw==[False] and "неверный" in last())
r=cmd("/on"); code=re.search(r"/on (\d{4})",r)[1]; cmd(f"/вкл {code}"); ck("on with code",sw==[False,True] and a.running and a.s.confirm_mode is True and ("mode",{"ask":True}) in ev)
cmd("/off"); a.s.confirm_mode=False
for t in ("/on сам","/on auto","/вкл отвечать сам"): cmd(t); ck("no auto via on "+t,"не включается" in last() and a.s.confirm_mode is False and not a.running)
cmd("/mode auto"); cmd("/режим отвечать сам"); ck("no auto via mode","только в программе" in last() and a.s.confirm_mode is False)
a.s.confirm_mode=True; cmd("/mode"); ck("mode shows",a.s.confirm_mode is True)
panic.trigger("тест"); r=cmd("/on"); ck("panic blocks on","После паники" in r and not a.running); panic.clear(); a.s.confirm_mode=False
# чужие, пересланные, через бота, свои ответы агента
k=len(sw); a.running=True
run(a,E("/off",chat=-5,sender=7,men=True)); ck("foreign off ignored",a.running and len(sw)==k)
run(a,O("/off",fwd=object()),out=True); ck("forwarded ignored",a.running and len(sw)==k)
run(a,O("/off",via=123),out=True); ck("via bot ignored",a.running and len(sw)==k)
e=O("/off"); a._sent_ids[(-5,e.message.id)]=None; run(a,e,out=True); ck("agent own text ignored",a.running and len(sw)==k)
# чаты
cmd("/chat off"); ck("chat off",F.apply_rules(a.f["rules"],-5,7)["mode"]=="off")
a.pace=F.Pace(); g=len(grp()); run(a,E("эй",men=True)); ck("chat off silent",len(grp())==g)
cmd("/chat status"); ck("chat status","Никогда" in last())
cmd("/чат вкл"); ck("chat on",F.apply_rules(a.f["rules"],-5,7)["mode"]=="default")
cmd("/chat off",chat=99); ck("chat in saved asks","в нужном чате" in last())
cmd("/mute чат 30м"); ck("chat mute",a.f["schedule"]["chat_mute"].get("-5",0)>time.time()+1700)
a.pace=F.Pace(); g=len(grp()); run(a,E("эй ты",men=True)); ck("chat muted",len(grp())==g)
cmd("/unmute"); ck("unmute chat","-5" not in a.f["schedule"]["chat_mute"])
a.pace=F.Pace(); g=len(grp()); run(a,E("эй снова",men=True)); ck("answers after unmute",len(grp())==g+1)
cmd("/mute 2ч"); ck("mute all",abs(a.f["schedule"]["mute_until"]-time.time()-7200)<60); cmd("/unmute",chat=99); ck("unmute all",a.f["schedule"]["mute_until"]==0)
cmd("/pause 1ч"); ck("pause",a.f["schedule"]["mute_until"]>time.time()+3500); cmd("/resume"); ck("resume",a.f["schedule"]["mute_until"]==0)
cmd("/away 2ч на тренировке"); ck("away",a.f["schedule"]["away_note"]=="на тренировке" and a.f["schedule"]["away_until"]>time.time()+7000)
cmd("/сплю"); ck("sleep",a.f["schedule"]["sleep"] and a.f["schedule"]["mute_until"]>time.time()); cmd("/wake"); ck("wake",a.f["schedule"]["mute_until"]==0)
a.f["schedule"]["away_until"]=0
cmd("/mute чат 10м"); cmd("/who"); ck("who","молчу до" in last() and "Где агент" in last()); cmd("/unmute")
for t,w in (("/cost","Облако сегодня"),("/stats","Черновики"),("/queue","Черновиков нет"),("/help","/д"),("/ver","TG Agent Manager")): cmd(t); ck(t,w in last())
# черновики
a.s.confirm_mode=True; a.pace=F.Pace(); run(a,E("как дела",men=True,sender=31)); d=list(a.drafts.values())[-1]
cmd(f"/redo {d.id} короче"); ck("redo hint","Сделай короче" in gen[-1][1] and d.text=="другой")
cmd(f"/redo {d.id} вбок"); ck("redo bad word","можно: короче" in last())
g=len(grp()); cmd(f"/edit {d.id} сам скажу"); ck("edit sends",grp()[-1][1]=="сам скажу" and d.id not in a.drafts)
a.pace=F.Pace(); run(a,E("второй",men=True,sender=32)); d=list(a.drafts.values())[-1]; cmd(f"/no {d.id}"); ck("no",d.id not in a.drafts)
a.pace=F.Pace(); run(a,E("третий",men=True,sender=33)); d=list(a.drafts.values())[-1]; cmd(f"/ок {d.id}"); ck("ok",d.id not in a.drafts and grp()[-1][1]=="ок ответ")
cmd("/ok"); ck("ok no num","номер" in last())
# настройки на лету
cmd("/name Кеша"); ck("name",a.f.agent_name()=="Кеша"); cmd("/имя Владелец"); ck("name not owner",a.f.agent_name()=="Кеша" and "не ваше" in last())
cmd("/style вкл"); cmd("/стиль сила 70"); ck("style",a.f["twin"]["on"] and a.f["twin"]["strength"]==70); cmd("/style выкл"); ck("style off",not a.f["twin"]["on"])
cmd("/tone ехидный"); a.s.confirm_mode=False; a.pace=F.Pace(); run(a,E("эй тон",men=True,sender=34)); ck("tone in ctx",gen[-1][3]["tone"]=="sarcastic")
pp=F.prompt_parts(a.f,gen[-1][3]); ck("tone in prompt",bool(pp["persona"]) and "ехид" in pp["persona"].lower())
cmd("/rude вкл"); ck("rude",F.apply_rules(a.f["rules"],-5,7)["tone"]=="rough"); cmd("/rude выкл"); ck("rude off",F.apply_rules(a.f["rules"],-5,7)["tone"]=="")
cmd("/tone молчун"); ck("tone persona",F.apply_rules(a.f["rules"],-5,7)["persona"]=="Молчун"); cmd("/tone обычный")
ck("neutral prompt same",F.prompt_parts(a.f,{"tone":""})["persona"]=="")
# пауза «сам пишу» не от команд; лимит частоты
a.f["schedule"]["own_pause_min"]=2; a.last_owner_chat.clear(); run(a,O("/status"),out=True); a.pace=F.Pace(); g=len(grp())
run(a,E("вопрос после команды",men=True,sender=35)); ck("command no own pause",len(grp())==g+1); a.f["schedule"]["own_pause_min"]=0
a._rate=R.Rate(12,60); k=len(me())
for i in range(14): run(a,O("/ver"),out=True)
ck("rate limit",len(me())-k==12)
# бот
a._rate=R.Rate(99,60); said=[]
async def say(t): said.append(t)
a.control._say=say
asyncio.run(a.control.on_update({"message":{"from":{"id":99},"chat":{"type":"private"},"text":"/статус"}})); ck("bot cmd","Версия" in said[-1])
asyncio.run(a.control.on_update({"message":{"from":{"id":7},"chat":{"type":"private"},"text":"/off"}})); ck("bot foreign",a.running and len(said)==1)
asyncio.run(a.control.on_update({"message":{"from":{"id":99},"chat":{"type":"private"},"text":"/off","forward_date":1}})); ck("bot forwarded",a.running and len(said)==1)
asyncio.run(a.control.on_update({"message":{"from":{"id":99},"chat":{"type":"private"},"text":"/on сам"}})); ck("bot no auto","не включается" in said[-1])
# ожидание команд при выключенном агенте
a.running=False; a.f["control"]["remote_on"]=False; k=len(me())
asyncio.run(a._on_standby(O("/status",chat=99))); ck("standby off by default",len(me())==k)
a.f["control"]["remote_on"]=True
real=asyncio.sleep
async def ns(t=0,*x): await real(0)
asyncio.sleep=ns
try:
    asyncio.run(a._on_standby(O("/status",chat=99))); ck("standby status",len(me())==k+1 and "выключен" in last())
    asyncio.run(a._on_standby(O("/д привет",chat=99))); ck("standby ignores /д",len(me())==k+1)
    a.running=True; asyncio.run(a._on_standby(O("/status",chat=99))); ck("standby quiet when running",len(me())==k+1)
finally: asyncio.sleep=real
ck("no secrets in journal","KEYSECRET" not in json.dumps(a.journal.read(0),ensure_ascii=False))
done()
