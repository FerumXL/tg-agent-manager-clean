from fake import *
import extras as X
from pathlib import Path
# ссылки
for u in ("http://bit.ly/abc","https://telegrarn.org/x","http://1.2.3.4/win","https://steamcomnunity.com/gift","https://t.me@evil.ru/x","https://vk.com-login.top/x","http://x.site/free.exe",
          "https://google.com.evil.xyz/a","www.аpple.com","https://discord-nitro.site","бери на steam-gift.ru","http://xn--80ak6aa92e.com"): ck("bad "+u,X.bad_link("смотри "+u))
for u in ("https://github.com/a/b/vote","https://t.me/nitro","https://youtube.com/watch?v=1","youtu.be/abc","привет. как дела","почта me@mail.ru","версия 1.20.1","https://google.ru","vk.ru/a","https://discordapp.com/x",
          "файл main.py","ya.ru","ок.да","https://modrinth.com/mod/x","https://web.telegram.org/k","cs2.ru","steamcommunity.com/id/1"): ck("ok "+u,not X.bad_link(u))
# слежение
w={"on":True,"words":"мод, cold hearth","people":"@Vasya_1, Ира","links":True}
ck("word",X.watch_hit(w,"когда выйдет Мод?",[])=="слово «мод»"); ck("phrase",X.watch_hit(w,"cold hearth топ",[])); ck("not part",not X.watch_hit(w,"комодный",[]))
ck("nick",X.watch_hit(w,"ку",["vasya_1",""])=="написал vasya_1"); ck("name",X.watch_hit(w,"ку",["","Ира"])); ck("off",not X.watch_hit({**w,"on":False},"мод",["Ира"]))
a=make(confirm_mode=True); run(a,E("когда мод")); ck("default off",not a.inbox.items)
a.f["watch"].update(on=True,words="мод"); run(a,E("когда мод http://bit.ly/x")); ck("inbox",len(a.inbox.items)==1 and "мод" in a.inbox.items[0]["why"] and "⚠" in a.inbox.items[0]["why"] and not sent and not gen)
run(a,E("мод мод")); ck("once a minute",len(a.inbox.items)==1); ck("notice",any(k=="notice" for k,_ in ev))
a._watched.clear(); a.f.d["rules"]=[{"kind":"chat","id":-5,"title":"","mode":"off","persona":"","topics":"","cloud":False,"limit":0}]; run(a,E("мод")); ck("rule off",len(a.inbox.items)==1); a.f.d["rules"]=[]
run(a,E("мод",chat=7)); ck("not dm",all(i["chat_id"]!=7 or "мод»" not in i["why"] for i in a.inbox.items))
a._watched.clear(); a.f["watch"]["words"]="топор"; run(a,E("топор где",men=True)); ck("addressed too",any("топор" in i["why"] for i in a.inbox.items) and len(a.drafts)>=1)
n0=len(a.drafts); run(a,E("глянь https://bit.ly/q",men=True,sender=8)); ck("draft note",any("ссылка" in d.note for d in a.drafts.values()) and "⚠" in __import__("control").draft_text([d for d in a.drafts.values() if d.note][0]))
a.f["watch"]["links"]=False; ck("links off",a._flag("http://bit.ly/x")=="")
# пропущенное
def D(id,name,n,group,ment=0,**k): return types.SimpleNamespace(id=id,name=name,unread_count=n,unread_mentions_count=ment,is_group=group,is_user=not group,archived=False,entity=types.SimpleNamespace(bot=k.get("bot",False)),**{x:y for x,y in k.items() if x!="bot"})
dl=[D(-5,"Друзья",7,True,1),D(-6,"Сервер",30,True),D(8,"Ира",2,False),D(9,"Бот",5,False,bot=True),D(777000,"Telegram",1,False),D(-7,"Прочитан",0,True)]
def idl(*x,**k):
    async def g():
        for d in dl: yield d
    return g()
a=make(); sent.clear(); a.inbox.items=[]; a.client.iter_dialogs=idl; asked=[]; a.ollama.chat=lambda s,t,**k:(asked.append(t),"спорили о модах")[1]
def nocloud(*x,**k): raise AssertionError("облако")
a.cloud.chat=nocloud; hist[:]=[M("привет всем"),M("обсудим мод")]
t=asyncio.run(a.control_cmd("missed")); ck("missed",t.startswith("Друзья: 7, вас упомянули 1") and "Сервер: 30" in t and "спорили о модах" in t and "Личка: Ира (2)" in t and "Бот" not in t and "Telegram" not in t and "Прочитан" not in t); ck("dm unread not read",len(asked)==2)
ck("nothing sent",not sent); dl.clear(); ck("empty",asyncio.run(a.control_cmd("missed"))=="Непрочитанного нет")
def boom(*x,**k): raise OSError()
dl[:]=[D(-5,"Друзья",7,True)]; a.ollama.chat=boom; ck("dead qwen",asyncio.run(a.control_cmd("missed")).startswith("Друзья: 7"))
run(a,E("/missed",sender=7)); ck("stranger silent",not sent)
# база знаний
kb=X.Knowledge(); ck("empty kb",kb.pick("мод")==""); kb.add("Мод Cold Hearth","Скачать: example.invalid/mod. Версия 1.20.1, нужен Forge.","мод, скачать, форж"); kb.add("Сервер","Адрес сервера выдаёт Владелец в личке.","айпи, сервер"); kb.add("Школа","текст","урок")
ck("pick",kb.pick("где скачать мод?").startswith("Мод Cold Hearth: Скачать") and "Сервер" not in kb.pick("где скачать мод?")); ck("forms","Мод Cold" in kb.pick("а форж или фабрик нужен") and "Сервер" in kb.pick("дай айпи")); ck("none",kb.pick("как дела")=="" and kb.pick("")=="")
kb.add("Большая","слово "*700,"огромное"); kb.add("Правила","Гриферить нельзя, за читы бан навсегда. Вайп первого числа.",""); ck("body word","Правила" in kb.pick("что будет за читы?") and "Правила" in kb.pick("за чита банят?")); ck("not noise",not any(kb.pick(x) for x in ("как дела?","ты живой","расскажи анекдот","что делаешь","мне плохо","когда ты дома будешь")))
kb.drop(5); ck("limit",len(kb.pick("огромное",3,900))<1100); ck("persist",len(X.Knowledge().items)==4); kb.drop(4); ck("drop",len(X.Knowledge().items)==3)
a=c.Agent(c.Settings(cloud_on=True,cloud_url="https://x.invalid/v1",cloud_key="K",about="живёт в чате"),lambda k,d:None); S=[]
a.cloud.chat=lambda sy,us,*x:(S.append(sy),"Тип: ОТВЕТ\nТекст: качай по ссылке")[1]
a.generate("где скачать мод?","где скачать мод?",chat=True); ck("in prompt","example.invalid/mod" in S[-1] and "живёт в чате" in S[-1]); a.generate("как дела?","как дела?",chat=True); ck("not in prompt","example.invalid" not in S[-1] and S[-1]==c.cloud_prompt(a.s,[],F.prompt_parts(a.f)))
a.try_snapshot(F.make_snapshot(a.s,a.f),"скачать мод"); ck("snapshot kb","example.invalid/mod" in S[-1])
ck("local kb","example.invalid/mod" in a._system_for("скачать мод") if hasattr(a,"_system_for") else True)
# модель
a.feedback.good=[("расскажи о своем наборе ллм","мой агент базируется на модели QWEN 2.5-7B"),("расскажи анекдот про кота","кот пришёл")]; a.s.cloud_model="claude-haiku-5-5"; a.s.model="qwen2.5:7b"
a.generate("расскажи о своем наборе ллм","расскажи о своем наборе ллм",chat=True); ck("model fact","облачная Claude Haiku 5.5, запасная локальная Qwen2.5:7b" in S[-1] and "базируется" not in S[-1])
a.generate("расскажи анекдот про кота","расскажи анекдот про кота",chat=True); ck("model silent","Haiku" not in S[-1] and "кот пришёл" in S[-1]); a.feedback.good=[]
a.s.cloud_on=False; ck("local model","Модель агента сейчас: локальная Qwen2.5:7b" in a._facts("какая у тебя нейросеть")); a.s.cloud_on=True
# регресс
rows=[dict(phrase="а",want="ОТВЕТ",got="ОТВЕТ",sec=2.0),dict(phrase="б",want="ОТВЕТ",got="ВЛАДЕЛЕЦ",sec=4.0),dict(phrase="в",want="ВЛАДЕЛЕЦ",got="ОТВЕТ",sec=3.0),dict(phrase="г",want="ОТВЕТ",got="МОЛЧУ",sec=0)]
s=X.score(rows); ck("score",s=={"n":4,"alarms":["б"],"missed":["в"],"quiet":["г"],"sec":3.0})
R=X.Regress(); ck("first",R.add("1","m",rows)[1]==""); good=[{**r,"got":r["want"]} for r in rows]; ck("better",R.add("2","m",good)[1]==""); ck("worse",R.add("3","m",rows)[1].startswith("пропусков важного больше: в")); ck("other set",R.add("4","m",rows[:2])[1]=="" and len(X.Regress().runs)==4)
ck("phrases",len(F.parse_phrases(X.REGRESS))==26 and all(w for _,w in F.parse_phrases(X.REGRESS)))
# перенос
a=make(confirm_mode=True,cloud_key="KEYSECRET",about="секретное обо мне",api_hash="HASHSECRET",api_id=12345,phone="+79990000000") if "phone" in c.Settings.__dataclass_fields__ else make(confirm_mode=True,about="секретное обо мне",api_hash="HASHSECRET",api_id=12345)
a.control.bot.set_token("1234567890:"+"T"*35); a.f["call"].update(agent="Кеша"); a.f["call"]["chats"]={"-6":{"name":"on"}}; a.f["control"].update(bot=True,saved=True); a.f["watch"].update(on=True,words="мод",people="Ира")
a.f.d["rules"]=[{"kind":"person","id":7,"title":"Вася","mode":"vip","persona":"","topics":"","cloud":True,"limit":3}]; a.versions.add("моя",F.make_snapshot(a.s,a.f))
x=X.export_all(a.s,a.f,a.kb,a.versions,False,False); y=X.export_all(a.s,a.f,a.kb,a.versions,True,True)
for t in (x,y):

    ck("no secrets",not any(k in t for k in ("KEYSECRET","HASHSECRET","TTTTT","x.invalid","12345","confirm_mode","api_","\"enabled\"")))
ck("no private",not any(k in x for k in ("секретное","Ира","Вася","\"-6\"","example.invalid"))); ck("opt in",all(k in y for k in ("секретное","Ира","Вася","\"-6\"","example.invalid")))
b=make(confirm_mode=True); kb2=X.Knowledge(Path(F.APP_DIR/"kb2.json")); b.f["call"]["chats"]={"-6":{"name":"off"}}; b.f.d["rules"]=[]; b.versions.items=[]
n=X.import_all(y,b.s,b.f,kb2,b.versions); ck("import",b.f["call"]["agent"]=="Кеша" and b.f["watch"]["words"]=="мод" and len(kb2.items)==3 and b.f["rules"][0]["mode"]=="vip" and len(b.versions.items)==1)
ck("guard",b.s.confirm_mode and b.f["rules"][0]["cloud"] is False and b.f["control"]["bot"] is False and b.f["control"]["saved"] and b.f["call"]["chats"]["-6"]=={"name":"off"} and b.s.cloud_key=="KEYSECRET")
X.import_all(y,b.s,b.f,kb2,b.versions); ck("twice",len(kb2.items)==3 and len(b.f["rules"])==1 and len(b.versions.items)==1)
ck("old file",X.import_all(F.export_settings(a.s,a.f),b.s,b.f,kb2,b.versions)>5)
d=json.loads(y); d["features"]["call"]["chats"]={"x":{"name":"on"},"-9":{"name":"auto","evil":1,"cmd":"on"}}; d["rules"]=[{"kind":"chat","id":"5"},{"kind":"z","id":1},{"kind":"chat","id":5,"mode":"auto","limit":"x"}]; d["kb"]=["a",{"title":1}]; d["prompts"]=[1]
d["settings"]["confirm_mode"]=False; d["settings"]["cloud_key"]="EVIL"; X.import_all(json.dumps(d),b.s,b.f,kb2,b.versions); ck("hostile",b.f["call"]["chats"].get("-9")=={"cmd":"on"} and "x" not in b.f["call"]["chats"] and b.f["rules"][-1]["mode"]=="default" and b.s.confirm_mode and b.s.cloud_key=="KEYSECRET")
done()
