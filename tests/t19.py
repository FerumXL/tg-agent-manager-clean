from fake import *
import learn as L, control as K
ck("safe",L.safe_example("Паша как дела","норм, Паше привет",["Паша","Паш"])==("друг как дела","норм, друг привет"))
ck("unsafe",all(L.safe_example(q,"ок ага",[]) is None for q in ("мой номер 89001112233","глянь https://x.y","пиши @vasya","скинь пароль","[голосовое: х]","x"*200)))
a=make(confirm_mode=True); a.f["control"]["saved"]=False
def dr(q,chat=-5,men=True,sender=7): a.pace=F.Pace(); a._last_said.clear(); run(a,E(q,chat=chat,men=men,sender=sender)); return list(a.drafts.values())[-1]
d=dr("какой майнкрафт лучше"); asyncio.run(a.send_draft(d.id,"джава лучше, бедрок мусор")); ck("edit",a.learn.items[-1]["kind"]=="edit" and a.learn.items[-1]["now"].startswith("джава"))
d=dr("привет всем"); asyncio.run(a.send_draft(d.id,d.text)); ck("accept",a.learn.items[-1]["kind"]=="accept")
d=dr("ты тормоз"); a.reject_draft(d.id,"грубо"); ck("reject",a.learn.items[-1]["why"]=="грубо" and d.id not in a.drafts)
d=dr("старое"); d.created-=99*3600; k=len(a.learn.items); a.expire_drafts(); ck("expire not reject",len(a.learn.items)==k)
d=dr("сложный вопрос"); asyncio.run(a.regenerate(d.id)); ck("more",a.learn.items[-1]["kind"]=="more" and a.learn.items[-1]["was"]=="ок ответ"); a.drop_draft(d.id)
d=dr("через телегу"); asyncio.run(a.control.act("no",K.draft_key(d),"слишком длинно")); ck("tg reason",a.learn.items[-1]["why"]=="слишком длинно" and K.parse_reply("- грубо")==("no","грубо") and K.parse_reply("-")==("no","") and K.parse_reply("- 5")[0]=="")

async def svc(): a._add_draft(-5,1,"w","/summary","коротко: x","12:00",7,{}); await a.send_draft(list(a.drafts)[-1],"правка")
k=len(a.learn.items); asyncio.run(svc()); ck("service not learned",len(a.learn.items)==k)
a.learn.add("edit",8,"личное про майнкрафт","а","секрет лички"); a.learn.add("edit",-99,"майнкрафт чужой","а","чужая группа")
ex=a.learned("майнкрафт какой взять",[]); ck("examples",ex[0]==("какой майнкрафт лучше","джава лучше, бедрок мусор") and not any("секрет" in x[1] or "чужая" in x[1] for x in ex) and len(ex)<=3)
ck("exclude",not any(x[1].startswith("джава") for x in a.learned("майнкрафт",["джава лучше, бедрок мусор"])))
a.learn.add("edit",-5,"займи 500 до завтра","нет","давай сходим"); ck("money not example",not any("займи" in x[0] for x in a.learned("займи до завтра",[])))
a.seen.people["5"]="@Serega"; a.learn.add("edit",-5,"Serega где","а","Serega спит"); ck("names hidden",not any("serega" in (x[0]+x[1]).lower() for x in a.learned("где он",[])))
# в облако: образцы есть, чужого нет, отклонённое не повторяется
got=[]; real=make(); real.learn=a.learn; del real.__dict__["generate"]; out=["Тип: ОТВЕТ\nТекст: ок ответ"]
real.cloud.chat=lambda sy,us,*x,**k: got.append(sy) or out[0]
r=real.generate("ты тормоз опять","x",None,[],True); ck("rejected blocked",r=="" and len(got)==2)
out[0]="Тип: ОТВЕТ\nТекст: джава"; r=real.generate("майнкрафт какой?","x",None,[],True); ck("in prompt",r=="джава" and "бедрок мусор" in got[-1] and "секрет" not in got[-1])
real.f["learn"]["on"]=False; got.clear(); real.generate("майнкрафт какой?","x",None,[],True); ck("off",got[-1]==c.cloud_prompt(real.s,[],F.prompt_parts(real.f)))
e=c.Agent(real.s,lambda k,d:None); e.learn=L.Learn(F.APP_DIR/"none.json"); ck("empty same",e.learned("майнкрафт",[])==[] and e._learn_bad("x")==[])
st=a.learn.stats(); ck("stats",st["all"]["accept"]==1 and st["all"]["reject"]==2 and dict(st["why"])=={"грубо":1,"слишком длинно":1} and st["chats"][-5]["accept"]==1); ck("advice","Без правок" in L.advice(st) and "мало" in L.advice({"all":dict.fromkeys(L.KINDS,0),"why":[]}))
a.learn.items[0]["ts"]-=8*86400; ck("week",a.learn.stats()["all"]["edit"]==st["all"]["edit"]-1); ck("persist",len(L.Learn().items)==len(a.learn.items)); a.learn.drop(a.learn.items[0]); a.learn.clear(); ck("clear",not L.Learn().items)
a.f["learn"]["on"]=False; d=dr("не учим"); a.reject_draft(d.id); ck("off no record",not a.learn.items)
done()
