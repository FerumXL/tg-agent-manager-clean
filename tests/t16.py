from fake import *
import calls as C
# --- имя
ck("clean", C.clean_name(" Кеша! ")=="Кеша" and C.clean_name("Владелец")=="" and C.clean_name("7")=="" and C.clean_name("Кирюха",("Кирюха",))=="" and C.clean_name("a"*99)=="a"*24)
N=C.aliases({"agent":"Кеша","aliases":"кешаня, Владелец"}); ck("aliases",N==["кешаня","кеша"])
yes={"Кеша, как дела?":"как дела?","кеша что делаешь":"что делаешь","эй Кеша привет":"привет","Эй, Кеша!":"","@кеша ты тут":"ты тут","ну кеша, расскажи":"расскажи","что думаешь, Кеша?":"что думаешь?","Кеша":"","привет кеша, переведи":"переведи","КЕША!!! спишь":"спишь","кешаня, ау":"ау","Кеша расскажи анекдот":"расскажи анекдот"}
for k,v in yes.items(): ck("call "+k, C.by_name(k,N)==v) if C.by_name(k,N)==v else (ck("call "+k,False),print(repr(C.by_name(k,N))))
for k in ("вчера кеша сказал глупость","а где кеша живёт","Кешу видел?","кешар норм","спросил у Кеши","Кеша сказал что он бот","кеша это попугай","Кеша не понял меня","я люблю Кешу и Васю","мой попугай кеша умер","Кеша и Вася поругались","Кеша вчера тупил",""): ck("not call "+k, C.by_name(k,N) is None)
ck("no name", C.by_name("Кеша, привет",[]) is None)
cfg=F.Features()["call"]; cfg["agent"]="Кеша"; cfg["commands"]="/спроси, бот"
B=lambda t: C.by_command(t,cfg,"me_user")
ck("cmds", B("/ask как дела")==("ask","как дела") and B("/кеша ты тут")==("ask","ты тут") and B("/спроси что")==("ask","что") and B("/бот х")==("ask","х") and B("/summary 20")==("summary","20") and B("/итог")==("summary","") and B("/status")==("status",""))
ck("foreign", B("/ask@other_bot x") is None and B("/ask@me_user x")==("ask","x") and B("/start") is None and B("текст /ask") is None and B("/askme") is None)
# --- напоминания
now=time.mktime((2026,12,3,12,0,0,0,0,-1)); R=lambda t: C.parse_remind(t,now)
ck("rem", R("10м чай")==(now+600,"чай") and R("через 2 часа позвонить маме")==(now+7200,"позвонить маме") and R("18:30 ужин")==(now+6.5*3600,"ужин") and R("завтра в 9:00 школа")==(now+21*3600,"школа") and R("10:00 x")==(now+22*3600,"x") and R("через час")==(now+3600,"напоминание") and R("30 min tea")==(now+1800,"tea"))
ck("rem bad", R("когда-нибудь") is None and R("5000 дней x") is None and R("5 сек x") is None and R("сегодня 10:00 x") is None)
ck("rem strip", R("10м глянь https://evil.x @vasya")[1]=="глянь")
r=C.Reminders(); ids=[r.add(at=now+i,text="t",chat_id=-5,msg_id=1,sender_id=7,who="@v") for i in range(6)]; ck("rem max", ids[5]==0 and len(C.Reminders().items)==5)
ck("rem due", len(r.due(now+2))==3 and len(r.items)==2 and not C.Reminders(F.APP_DIR/"zz.json").due(now)); ck("rem old", r.due(now+9999)==[] and not r.items)
ck("translate", C.parse_translate("en привет мир")==("английский","привет мир") and C.parse_translate("на английский привет")==("английский","привет") and C.parse_translate("hello there")==("","hello there") and C.pick_lang("","hello")=="русский" and C.pick_lang("","привет")=="английский")
ck("unmask", C.unmask("Друг 1 и Друг 12 спорят",{"Вася":"Друг 1","Ира":"Друг 12"})=="Вася и Ира спорят")
q=C.Quota(); [q.use(-5,7) for _ in range(3)]; ck("quota", C.Quota().left(-5,7,3,0)=="person" and not q.left(-5,8,3,0) and q.left(-5,8,0,3)=="chat" and q.tell_once(-5,7) and not q.tell_once(-5,7)); q.d["day"]="x"; ck("quota day", not q.left(-5,7,3,3))
# --- промпт
f=F.Features(); s=c.Settings(); base=c.cloud_prompt(s,[]); ck("neutral same", F.prompt_parts(f)==c.NO_PARTS and c.cloud_prompt(s,[],F.prompt_parts(f))==base and c.system_prompt(s)==c.system_prompt(s,parts=F.prompt_parts(f)))
f["call"]["agent"]="Кеша"; p=c.cloud_prompt(s,[],F.prompt_parts(f)); ck("name in prompt","зовут Кеша" in p and "помощника Владельца, а не человека" in p and "зовут Кеша" in c.system_prompt(s,parts=F.prompt_parts(f)) and "кеша".lower() in c.secretary_reply("КТО","m",f.agent_name()).lower())
f["call"]["agent"]="Владелец"; ck("owner name refused", F.prompt_parts(f)==c.NO_PARTS)
# --- в чате
a=make(); a.f["call"]["agent"]="Кеша"; a.f["control"]["feedback"]="saved"   # 3.0: старое поведение
run(a,E("Кеша, как дела?")); ck("by name", len(sent)==1 and gen[-1][2] is True and gen[-1][0]=="Кеша, как дела?")
run(a,E("вчера кеша сказал")); ck("middle ignored", len(gen)==1)
run(a,E("/ask сколько будет 2+2")); ck("/ask", gen[-1][0]=="сколько будет 2+2" and len(sent)==2)
run(a,E("Кеша, привет",chat=-6)); ck("other group off", len(gen)==2)
a.f["call"]["chats"]["-6"]={"name":"on"}; run(a,E("Кеша, привет",chat=-6)); ck("other group on, no cloud", len(gen)==3 and gen[-1][2] is False)
a.f["call"]["chats"]["-5"]={"name":"off","cmd":"off","tag":"off","reply":"off"}; g=len(gen); run(a,E("Кеша, ау"),E("/ask x"),E("привет",men=True),E("ответ",reply=M("x",out=True))); ck("all off here", len(gen)==g); a.f["call"]["chats"].clear()
a.pace=F.Pace(); run(a,E("Кеша, что тут написано?",reply=M("в лесу родилась ёлочка"))); ck("question about", "ёлочка" in gen[-1][1] and "Вопрос про сообщение" in gen[-1][1])
n0=(len(sent),len(gen),len(ev)); run(a,*[E(x) for x in ("/status","/pause","/panic","/memory vasya","/mode ask","/away")],E("/resume",men=True)); ck("control ignored", (len(sent),len(gen))==n0[:2] and a.f["schedule"]["mute_until"]==0)
run(a,E("/ask привет",fwd=object())); ck("forward ignored", len(gen)==n0[1])
a.pace=F.Pace(); w=len(a.inbox.waiting()); run(a,E("Кеша, займи 500")); ck("money to owner", len(a.inbox.waiting())==w+1)
# итог и перевод через подставное облако
got=[]
a.cloud.chat=lambda sy,us,*x,**k: got.append((sy,us)) or "Друг 1 спорил с другими"
hist[:]=[M("я против",name="Ира"),M("звони +79001234567",name="Вася"),M("/ask x",name="Вася")]
a.pace=F.Pace(); run(a,E("/summary 10")); ck("summary", sent[-1][1].startswith("коротко: ") and "Вася" in sent[-1][1] and "Вася" not in got[-1][1] and "Ира" not in got[-1][1] and "+7900" not in got[-1][1] and "/ask" not in got[-1][1])
a.pace=F.Pace(); run(a,E("/translate en",reply=M("привет мир"))); ck("translate", sent[-1][1].startswith("перевод: ") and "английский" in got[-1][0] and "привет мир" in got[-1][1])
loc=[]; a.ollama.chat=lambda sy,us,**k: loc.append(us) or "локально"; g=len(got); a.f["call"]["chats"]["-6"]={"cmd":"on"}; a.pace=F.Pace(); run(a,E("/summary",chat=-6)); ck("summary other local", len(got)==g and loc and sent[-1][1]=="коротко: локально")
a.f["call"]["chats"]["8"]={"cmd":"on"}; a.pace=F.Pace(); run(a,E("/translate en тайна",chat=8)); ck("dm local only", len(got)==g and len(loc)==2)
# напоминание
a.pace=F.Pace(); run(a,E("/remind 10м чай")); ck("remind ack", sent[-1][1].startswith("ок, напомню в") and len(a.reminders.items)==1)
a.reminders.items[0]["at"]=time.time()-1; asyncio.run(a.tick()); ck("remind fires", sent[-1][1]=="напоминаю: чай" and not a.reminders.items)
a.pace=F.Pace(); w=len(a.inbox.waiting()); run(a,E("/напомни владельцу про деньги")); ck("remind owner", len(a.inbox.waiting())==w+1 and not a.reminders.items)
# очередь одобрения
a.s.confirm_mode=True; a.pace=F.Pace(); k=sum(x[0]!="me" for x in sent); run(a,E("/remind 10м суп"),E("Кеша, ку"),E("/summary")); ck("all to queue", sum(x[0]!="me" for x in sent)==k and len(a.drafts)==3 and len(a.reminders.items)==1)
d=next(x for x in a.drafts.values() if "напомню" in x.text); a.drop_draft(d.id); ck("reject removes reminder", not a.reminders.items)
ck("regen service", asyncio.run(a.regenerate(d.id))=="")
a.s.confirm_mode=False; a.drafts.clear()
# квоты
a.f["call"].update(per_person=2,per_chat=0); a.quota=C.Quota(F.APP_DIR/"q2.json"); a.pace=F.Pace(); g=len(gen); k=len(sent)
run(a,*[E(f"Кеша, вопрос {i}",sender=77) for i in range(3)]); ck("quota refuse", len(gen)==g+2 and "лимит" in sent[-1][1]); k=len(sent); run(a,E("Кеша, ещё",sender=77)); ck("quota silent", len(sent)==k and len(gen)==g+2)
a.pace=F.Pace(); run(a,E("Кеша, я другой",sender=78)); ck("quota other ok", len(gen)==g+3); a.f["call"].update(per_person=0)
# команды владельца
O=lambda t,chat=-5,fwd=None: E(t,chat=chat,sender=99,fwd=fwd)
k=len(sent); run(a,O("/status",99),out=True); ck("status saved", sent[-1][0]=="me" and "Агент работает" in sent[-1][1] and "KEYSECRET" not in sent[-1][1])
run(a,O("/away 30"),out=True); ck("away", a.f["schedule"]["away_until"]>time.time()+1700 and sent[-1][0]=="me" and -5 not in a.last_owner_chat)
run(a,O("/pause 10"),out=True); ck("pause", a.f["schedule"]["mute_until"]>time.time()); run(a,O("/resume"),out=True); ck("resume", a.f["schedule"]["mute_until"]==0)
k=len(sent); run(a,O("/pause",99,fwd=object()),out=True); ck("fwd control ignored", a.f["schedule"]["mute_until"]==0 and len(sent)==k)
run(a,O("/mode auto"),out=True); ck("mode auto refused", a.s.confirm_mode is False and "только в программе" in sent[-1][1]); run(a,O("/mode ask"),out=True); ck("mode ask", a.s.confirm_mode is True); a.s.confirm_mode=False
a.memory.set(7,name="@vasya_1",notes="любит майн"); run(a,O("/memory vasya"),out=True); ck("memory", "любит майн" in sent[-1][1] and sent[-1][0]=="me")
a.pace=F.Pace(); run(a,O("/summary"),out=True); ck("owner summary", sent[-1][0]==-5 and sent[-1][1].startswith("коротко"))
ck("no slash", (asyncio.run(a._send(-5,1,"/panic сейчас","w","q")), sent[-1][1])[1]=="panic сейчас")
run(a,O("сам пишу"),out=True); ck("owner time", -5 in a.last_owner_chat)
# старый features.json без нового раздела
F.save_json(F.APP_DIR/"features.json",{"persona":{"active":"Молчун"},"call":{"agent":"Кеша"}}); g=F.Features(); ck("compat", g["call"]["per_person"]==60 and g["call"]["agent"]=="Кеша" and g["persona"]["active"]=="Молчун")
done()
