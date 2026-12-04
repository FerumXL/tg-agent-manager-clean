import sys, os, json, time, asyncio, types, shutil
sys.path.insert(0, sys.argv[1])
from pathlib import Path
import features as F
for p in F.APP_DIR.glob("*"):
    shutil.rmtree(p) if p.is_dir() else p.unlink()
import agent_core as c
bad=[]; n=[0]
def ck(name,x):
    n[0]+=1
    if not x: bad.append(name); print("FAIL",name)
# --- файлы
F.save_json(F.APP_DIR/"x.json",{"a":1}); ck("json",F.load_json(F.APP_DIR/"x.json",{})=={"a":1})
(F.APP_DIR/"x.json").write_text("{bad"); ck("broken",F.load_json(F.APP_DIR/"x.json",{"d":1})=={"d":1} and (F.APP_DIR/"x.json.broken").exists()); (F.APP_DIR/"x.json").unlink()
# --- личность
f=F.Features(); s=c.Settings(); import importlib
ck("neutral",F.prompt_parts(f)==c.NO_PARTS and c.cloud_prompt(s,[],F.prompt_parts(f))==c.cloud_prompt(s,[]))
f.d["persona"]["active"]="Вежливый секретарь"; p=c.cloud_prompt(s,[],F.prompt_parts(f)); ck("polite","спокойный" in p and "до восьми слов" in p and "не отменяют" in p)
f.d["persona"]["active"]="Молчун"; ck("silent","Тип: МОЛЧУ" in c.cloud_prompt(s,[],F.prompt_parts(f)) and c.parse_cloud("Тип: МОЛЧУ")[0]=="МОЛЧУ")
f.d["persona"]["custom"]["Моя"]={"tone":"rough","likes":"игры","avoid":"учёба","always_me":"мод"}; f.d["persona"]["active"]="Моя"; f.save()
p=c.cloud_prompt(s,[],F.prompt_parts(F.Features())); ck("own",all(x in p for x in("грубоват","игры","учёба","Ещё ВЛАДЕЛЕЦ","мод")))
f.d["persona"]["active"]="нет такой"; ck("missing persona",F.prompt_parts(f)["persona"]=="")
ck("ctx persona","ехидн" in F.prompt_parts(f,{"persona":"Ехидный"})["persona"])
ck("topics","только на темы: игры" in F.prompt_parts(f,{"topics":"игры"})["decide"])
ck("notes off",F.prompt_parts(f,{"notes":"секрет"},use_notes=False)["notes"]=="" and "секрет" in F.prompt_parts(f,{"notes":"секрет"})["notes"])
# --- правила
R=[{"kind":"chat","id":-1,"mode":"off"},{"kind":"person","id":5,"mode":"vip"},{"kind":"chat","id":-2,"mode":"notify","persona":"Молчун","cloud":True,"limit":7}]
ck("off",F.apply_rules(R,-1,9)["mode"]=="off"); ck("vip wins",F.apply_rules(R,-1,5)["mode"]=="vip"); r=F.apply_rules(R,-2,9); ck("chat rule",(r["mode"],r["persona"],r["cloud"],r["limit"])==("notify","Молчун",True,7)); ck("none",F.apply_rules(R,3,3)=={"mode":"default","persona":"","topics":"","tone":"","cloud":False,"limit":0})
# --- расписание
T=lambda h,m=0,d=2: time.mktime((2026,12,d,h,m,0,0,0,-1))   # 2.12.2026 среда
ck("win",F.in_window(T(23,30),"23:00","08:00",[2]) and F.in_window(T(3,0,3),"23:00","08:00",[2]) and not F.in_window(T(3,0,2),"23:00","08:00",[2]) and not F.in_window(T(12),"23:00","08:00",[2]))
ck("same",F.in_window(T(1),"00:00","00:00",[2]))
S=dict(F.DEFAULTS["schedule"]); D=lambda now,lo=0,lc=0,**k: F.schedule_decision({**S,**k},now,lo,lc)[0]
ck("default go",D(T(12))=="go"); ck("quiet",D(T(23,30),mode="quiet")=="notify" and D(T(12),mode="quiet")=="go"); ck("only",D(T(12),mode="only")=="notify")
ck("own pause",D(T(12),lc=T(12)-60)=="skip" and D(T(12),lc=T(12)-200)=="go"); ck("away",D(T(12),presence="away")=="notify" and D(T(12),presence="away",away_until=T(13))=="go")
ck("idle",D(T(12),lo=T(12)-60,presence="idle",)=="notify" and D(T(12),lo=T(12)-700,presence="idle")=="go"); ck("mute",D(T(12),mute_until=T(13),away_until=T(13))=="notify")
ck("own beats away",D(T(12),lc=T(12)-5,away_until=T(13))=="skip")
# --- темп
P=F.Pace(); now=1000.0
for i in range(4): P.sent(1,2,now+i)
ck("per min",P.check(1,9,now+5,4,0) and not P.check(1,9,now+70,4,0)); ck("gap",P.check(1,2,now+10,0,30) and not P.check(1,2,now+50,0,30))
P=F.Pace(); t=now; res=""
for i in range(5):
    P.sent(1,2,t); res+=P.incoming(1,2,f"x{i}",t+1); t+=20
ck("fast loop","30 минут" in res and P.incoming(1,2,"z",t)); P=F.Pace(); t=now; res=""
for i in range(6): P.sent(1,2,t); res=P.incoming(1,2,"бип",t+10) or res; t+=20
ck("same loop",bool(res)); P=F.Pace(); t=now; res=""
for i in range(12): P.sent(1,2,t); res=P.incoming(1,2,f"разное {i}",t+12) or res; t+=30
ck("human ok",not res); P=F.Pace(); P.sent(1,2,now); ck("burst ok",not any(P.incoming(1,2,f"часть{i}",now+.5*i) for i in range(6)))
ck("typing",F.Pace.typing_delay("a"*100,{"typing":True,"typing_cps":25,"typing_max":8})==5.0 and F.Pace.typing_delay("a"*9999,{"typing":True,"typing_cps":25,"typing_max":8})==8 and F.Pace.typing_delay("a",{"typing":False})==0)
# --- важное
I=dict(F.DEFAULTS["important"]); W=lambda t,**k: F.important_reason(t,{**I,**k})
ck("money",all(W(x)=="деньги" for x in("займи 500","одолжишь?","переведи 300","верни долг")) and not any(W(x) for x in("купил за 3к","денег нет","переведи на английский","мне батя дал денег","займись делом","верни мне мозг")))
ck("kw",W("Контрольная завтра",keywords="контрольн, мама") and not W("законтрольный",keywords="контрольн") and not W("контрольная шутка",keywords="контрольн",ignore="шутка")); ck("time",W("давай в 18:30",time=True) and not W("давай в 18:30") and not W("счёт 3:0",time=True))
b=F.Inbox(); i=b.add(who="@a",quote="q",chat_id=5,msg_id=7); b.add(who="@b",quote="q2",chat_id=-9,msg_id=8); ck("inbox",len(F.Inbox().waiting())==2)
ck("group reply",b.owner_wrote(-9,False,3)==0 and b.owner_wrote(-9,False,8)==1); ck("dm closes",b.owner_wrote(5,True,None)==1 and not b.waiting())
x=b.add(who="@c",quote="z"); ck("remind",not b.due(time.time(),10) and len(b.due(time.time()+700,10))==1 and not b.due(time.time()+800,10) and not b.due(time.time()+9999,0)); b.done(x["id"])
j=F.Journal(); j.add("replied",who="@a",quote="q",answer="w"); j.add("urgent",who="@b"); t=F.day_summary(j.read(F.day_start(time.time())),[x],{"req":3,"total":2000}); ck("summary","Ответов: 1, важных: 1" in t and "Облако: 3" in t and "@c" in t and "«w»" in t)
j.path.write_text(j.path.read_text(encoding="utf-8")+"мусор\n"+json.dumps({"ts":1,"kind":"old"})+"\n",encoding="utf-8"); j.trim(); ck("trim",len(j.read())==2)
# --- память
m=F.Memory()
for k in range(25): m.remember(5,"@a",f"q{k}","a",-5)
m.set(5,notes="любит майн"); m2=F.Memory(); ck("memory",len(m2.get(5)["log"])==20 and m2.notes_for(5)=="любит майн" and m2.get(5)["log"][-1]["c"]==-5); m2.forget(5); ck("forget",F.Memory().get(5)["log"]==[])
se=F.Seen(); se.add(-5,"Группа",7,"@x"); se.add(None,"",8,"@y"); ck("seen",F.Seen().chats=={"-5":"Группа"} and len(F.Seen().people)==2)
# --- расходы
u=F.UsageLog(); u.add_request(-5,"m"); u.add_request(-5,"m"); u.add_tokens({"prompt_tokens":1000,"completion_tokens":100,"total_tokens":1100}); u2=F.UsageLog(); ck("usage",u2.chat_today(-5)==2 and u2.day()["total"]==1100 and len(u2.last(14))==14 and u2.last(14)[-1][1]["req"]==2)
ck("cost",abs(F.cost_of({"in":1e6,"out":1e6,"total":2e6},{"price_in":1,"price_out":5})-6)<1e-9)
u3=F.UsageLog(F.APP_DIR/"u3.json"); u3.migrate("2026-12-01",50,900); u3.migrate("2026-12-01",70,900); ck("migrate",u3.days["2026-12-01"]["req"]==50)
import threading
th=[threading.Thread(target=lambda:[u2.add_request(k,"m") for k in range(20)]) for _ in range(5)]; [x.start() for x in th]; [x.join() for x in th]; ck("threads",u2.day()["req"]==102 and F.UsageLog().day()["req"]==102)
ab="Люблю Майнкрафт.\n"+"\n".join(f"Факт номер {k} про разное." for k in range(100))+"\nМод выйдет когда будет готов."; ra=F.relevant_about(ab,"когда мод готов?"); ck("about",len(ra)<=1200 and "Мод выйдет" in ra and F.relevant_about("коротко","x")=="коротко")
# --- одобрять похожие
A=[{"chat_id":-5,"quote":"как дела бот"}]; ck("auto ok",F.auto_ok_match(A,-5,"бот как дела?") and not F.auto_ok_match(A,-6,"бот как дела?") and not F.auto_ok_match(A,-5,"займи денег бот") and not F.auto_ok_match(A,-5,""))
# --- версии, экспорт, копии
f=F.Features(); s=c.Settings(style="один",about="тайна",cloud_key="KEY",api_hash="HASH",confirm_mode=True,enabled=False); v=F.Versions(); snap=F.make_snapshot(s,f); v.add("a",snap); s.style="два"; f.d["prompt"]["extra"]="новое"
ck("diff","-один" in F.diff_text(snap,F.make_snapshot(s,f)) and F.diff_text(snap,snap)=="Отличий нет"); F.apply_snapshot(s,f,F.Versions().get(1)["data"]); ck("restore ver",s.style=="один" and f["prompt"]["extra"]=="")
e=F.export_settings(s,f); ck("export clean",not any(x in e for x in("KEY","HASH","тайна","cloud_url","group","auto_ok","rules","confirm_mode"))); ck("export about","тайна" in F.export_settings(s,f,True))
d=json.loads(e); d["settings"].update(style="из файла",confirm_mode=False,enabled=True,cloud_key="EVIL",context_messages="строка"); d["features"]["rules"]=[1]; d["features"]["pace"]["per_min"]=2
F.import_settings(json.dumps(d),s,f); ck("import",s.style=="из файла" and s.confirm_mode and not s.enabled and s.cloud_key=="KEY" and isinstance(s.context_messages,int) and f["rules"]==[] and f["pace"]["per_min"]==2)
try: F.import_settings('{"app":"x"}',s,f); ck("import foreign",False)
except ValueError: ck("import foreign",True)
s.confirm_mode=False; s.save(); bk=F.make_backup("manual",2); s.style="после"; s.confirm_mode=True; s.enabled=False; s.save(); F.restore_backup(bk); q=c.Settings.load(); ck("restore",q.style=="из файла" and q.confirm_mode is True and q.enabled is False)
ck("no session copied",not list(bk.glob("*.session*"))); time.sleep(1.1); F.make_backup("manual",1); ck("keep",len(list(F.BACKUP_DIR.glob("manual_*")))==1); ck("daily",F.daily_backup() is not None and F.daily_backup() is None)
c.SETTINGS_FILE.write_text("{битый",encoding="utf-8"); ck("broken settings",c.Settings.load().style=="из файла")
c.SETTINGS_FILE.write_text(json.dumps({"style":"старый"}),encoding="utf-8"); ck("old file mode",c.Settings.load().confirm_mode is False); c.SETTINGS_FILE.unlink(); ck("new install asks",c.Settings.load().confirm_mode is True)
ck("phrases",len(F.parse_phrases(F.PHRASES))==16 and F.parse_phrases("а | абракадабра\n\n| x")==[("а","")])
# --- агент: поток сообщения
for p in F.APP_DIR.glob("*.json"): p.unlink()
ev=[]; s=c.Settings(cloud_on=True,cloud_url="http://127.0.0.1:1/v1",cloud_key="K",group_id=-5,signature="",debounce_sec=0,urgent_to_saved=False,confirm_mode=False,setup_done=True)
a=c.Agent(s,lambda k,d:ev.append((k,d))); a.log=lambda t,l="INFO":None; a.f["pace"]["typing"]=False; sent=[]; gen=[]; hist=[]
class Cl:
    def iter_messages(self,*x,**k):
        async def g():
            for m in hist: yield m
        return g()
    async def send_message(self,*x,**k): sent.append(x); return types.SimpleNamespace(id=len(sent)+100)
    def is_connected(self): return True
a.client=Cl(); a.me_id=99; ans=["ок ответ"]
def fake(last,user,avoid=None,seen=None,chat=False,ctx=None): gen.append((last,chat,ctx,avoid)); return ans[0] if not avoid else "другой ответ"
a.generate=fake; eid=[0]
def E(text,chat=-5,sender=7,men=True,reply=None):
    eid[0]+=1
    async def gs(): return types.SimpleNamespace(username="vasya_1",first_name="В",bot=False)
    async def gc(): return types.SimpleNamespace(title="G",username=None)
    return types.SimpleNamespace(sender_id=sender,chat_id=chat,is_private=chat>0,is_group=chat<0,is_channel=False,id=eid[0],raw_text=text,message=types.SimpleNamespace(id=eid[0],mentioned=men,is_reply=False,reply_to_msg_id=reply),get_sender=gs,get_chat=gc)
def run(*es):
    async def go():
        for e in es:
            await a._on_message(e); await asyncio.gather(*a.pending.values(),return_exceptions=True)
    a._last_said.clear(); a.pending.clear(); asyncio.run(go())
run(E("привет")); ck("reply",len(sent)==1 and gen[-1][1] is True and a.memory.get(7)["log"][0]["q"]=="привет")
n0=len(gen); run(E("займи 500")); ck("money no ai",len(gen)==n0 and len(a.inbox.waiting())==1 and sent[-1][1]=="передам владельцу")
a.f["rules"].append({"kind":"person","id":7,"mode":"off"}); n1=len(sent),len(gen); run(E("эй")); ck("off silent",(len(sent),len(gen))==n1)
a.f["rules"][0]["mode"]="notify"; run(E("эй")); ck("notify no send",len(sent)==n1[0] and len(gen)==n1[1]+1)
a.f["rules"][0]["mode"]="vip"; w=len(a.inbox.waiting()); run(E("эй ты")); ck("vip",len(a.inbox.waiting())==w+1 and len(sent)==n1[0])
a.f["rules"][0].update(mode="default",persona="Молчун",topics="игры"); a.pace=F.Pace(); run(E("эй ещё")); ck("rule ctx",gen[-1][2]["persona"]=="Молчун" and gen[-1][2]["topics"]=="игры" and len(sent)==n1[0]+1); a.f["rules"].clear()
a.f["schedule"]["mute_until"]=time.time()+99; n2=len(sent); run(E("а сейчас")); ck("mute",len(sent)==n2); a.f["schedule"]["mute_until"]=0
async def out(e):
    old=asyncio.sleep
    c.asyncio.sleep=lambda *_: old(0)
    try: await a._on_outgoing(e)
    finally: c.asyncio.sleep=old
asyncio.run(out(E("сам пишу"))); n2=len(gen); a.pace=F.Pace(); run(E("ещё один")); ck("own pause",len(gen)==n2)
a.f["call"]["agent"]="Кеша"; a.pace=F.Pace(); run(E("Кеша, ты тут?")); ck("name call during own pause",len(gen)==n2+1); a.pace=F.Pace(); run(E("просто ответ")); ck("own pause still for replies",len(gen)==n2+1); a.f["call"]["agent"]=""; a.last_owner_chat.clear()
a._sent_ids[(-5,9999)]=None; e=E("агент"); e.message.id=9999; asyncio.run(out(e)); ck("agent msg not owner",-5 not in a.last_owner_chat)
a.pace=F.Pace()
for k in range(6): run(E(f"сообщение {k}",sender=20+k))
ck("rate limit",sum(1 for x in gen if x[0].startswith("сообщение"))==4)
a.pace=F.Pace(); run(E("дм",chat=7)); ck("dm no cloud",gen[-1][1] is False); run(E("др группа",chat=-6)); ck("other no cloud",gen[-1][1] is False)
a.f["rules"].append({"kind":"chat","id":-6,"mode":"default","cloud":True}); run(E("др группа 2",chat=-6)); ck("opt-in cloud",gen[-1][1] is True); run(E("дм 2",chat=7)); a.f["rules"].append({"kind":"chat","id":7,"cloud":True}); run(E("дм 3",chat=7)); ck("dm never cloud",gen[-1][1] is False); a.f["rules"].clear()
# черновики
s.confirm_mode=True; a.pace=F.Pace(); n3=len(sent); run(E("как дела бот",sender=40)); ck("draft",len(a.drafts)==1 and len(sent)==n3)
run(E("займи 700",sender=41)); ck("no ack in ask mode",len(sent)==n3)
d=list(a.drafts.values())[0]; ck("regen",asyncio.run(a.regenerate(d.id))=="другой ответ" and d.text=="другой ответ")
a2=c.Agent(s,lambda k,d:None); ck("draft persisted",len(a2.drafts)==1 and a2.drafts[d.id].text=="другой ответ"); ck("regen after restart",asyncio.run(a2.regenerate(d.id))=="")
a.f["auto_ok"].append({"chat_id":-5,"quote":"как дела бот"}); run(E("бот, как дела",sender=42)); ck("auto approve",len(sent)==n3+1 and len(a.drafts)==1); run(E("бот займи как дела",sender=43)); ck("auto not money",len(sent)==n3+1)
a.f["queue"]["auto_day"]=1; a.pace=F.Pace(); run(E("бот как дела",sender=44)); ck("auto limit",len(sent)==n3+1 and len(a.drafts)==2); a.f["auto_ok"].clear()
asyncio.run(a.send_draft(d.id,"правка")); ck("send draft",sent[-1][1]=="правка" and len(a.drafts)==1 and len(c.Agent(s,lambda k,d:None).drafts)==1)
for x in a.drafts.values(): x.created-=99*3600
ck("expire",len(a.expire_drafts())==1 and not a.drafts)
# бот-петля через агента
s.confirm_mode=False; a.pace=F.Pace(); a.f["pace"]["per_min"]=0; hits=len(sent)
for k in range(8): run(E("бип-боп",sender=60))
ck("loop stops",len(sent)-hits<=5); a.f["pace"]["per_min"]=4
# ошибка нейросети
def boom(*x,**k): raise RuntimeError("x")
a.generate=boom; a.pace=F.Pace(); run(E("ошибка",sender=70)); ck("burst cleared",(-5,70) not in a._burst and ev[-1][0]!="draft")
# сводка, проверка связи
a.f["important"]["summary_time"]="00:00"; ck("summary due",a.summary_due(time.time()) and not a.summary_due(time.time()) and "Ответов" in a.summary_text())
h=asyncio.run(a.health()); ck("health",h[0]==("Telegram",True,"подключён") and any(n=="Облако" and not ok for n,ok,_ in h))
class Dead(Cl):
    ok=False
    def is_connected(self): return self.ok
    async def connect(self): Dead.ok=True
a.client=Dead(); a.running=True; asyncio.run(a.watch()); ck("watch",Dead.ok)
# снимок для сравнения не меняет настройки
a.cloud.chat=lambda sy,us,**k: "Тип: ОТВЕТ\nТекст: "+("тест" if "ДРУГОЙ" in sy else "обычно"); snap=F.make_snapshot(s,a.f); snap["style"]="ДРУГОЙ"; st=s.style
ck("try snap",a.try_snapshot(snap,"привет")==("ОТВЕТ","тест") and s.style==st and a.try_snapshot(snap,"займи 5")[0]=="ВЛАДЕЛЕЦ")
got=[]; a.cloud.chat=lambda sy,us,**k: got.append(us) or "итог"; a.memory.people={}; a.memory.remember(7,"@v","личное","x",7); ck("summ dm never",a.summarize(7)=="" and not got); a.memory.remember(7,"@v","групповое @nick","x",-5); ck("summ group",a.summarize(7)=="итог" and "личное" not in got[0] and "@nick" not in got[0])
print(f"проверок {n[0]}, провалов {len(bad)}", bad)