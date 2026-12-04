from fake import *
import saver as S
N=["кеша"]
for x in ("лол","ахахах","ХАХАХА","ок","ага ок","😂😂","!!!","спс","кек лол","пон","@owner лол","кеша лол","ору","понял"): ck("triv "+x,S.trivial(x,N))
for x in ("ок?","лол ты где","кеша","@owner","да","нет","привет","займи","ок займи 500","помоги","лол владелец","[стикер 😂]","хочу спать","бот ты мусор","","ахах а ты придёшь","плохо мне"): ck("keep "+x,not S.trivial(x,N))
ck("score",S.junk_score("Мусор: 95")==95 and S.junk_score("мусор:100%")==100 and S.junk_score("не знаю")==0 and S.junk_score("")==0)
cfg=dict(F.DEFAULTS["saver"]); q=[]
A=lambda sy,us,t,n:(q.append(us),"Мусор: 97")[1]
ck("off",S.prefilter({**cfg,"level":"off"},"лол",[],A)==""); ck("rules only",S.prefilter(cfg,"мда вот так",[],A)=="" and not q)
ck("qwen",S.prefilter({**cfg,"level":"qwen"},"мда вот так",[],A).startswith("предфильтр: мусор 97"))
for x in ("ты где","займи сотку","го катку","что делаешь","мне плохо","владелец ау","завтра в 5","x"*60): q.clear(); ck("never ask "+x[:9],S.prefilter({**cfg,"level":"qwen"},x,[],A)=="" and not q)
ck("threshold",S.prefilter({**cfg,"level":"qwen","threshold":99},"мда вот так",[],A)=="")
def dead(*x): raise OSError()
ck("dead qwen",S.prefilter({**cfg,"level":"qwen"},"мда вот так",[],dead)=="")
# сжатие
Cx=S.Compressor(); ctx="\n".join(f"Друг {i%3}: сообщение номер {i} "+"слово "*12 for i in range(20)); on={**cfg,"on":True}; calls=[]
def sm(sy,us,t,n): calls.append(us); return "Друг 1 спорил: о модах"
r=Cx.squeeze(ctx,on,sm); ck("squeeze",len(r)<len(ctx)/2 and r.splitlines()[-1]==ctx.splitlines()[-1] and len(r.splitlines())==6 and "спорил - о модах" in r); Cx.squeeze(ctx,on,sm); ck("cached",len(calls)==1)
ck("off same",Cx.squeeze(ctx,cfg,sm)==ctx and Cx.squeeze("коротко",on,sm)=="коротко"); ck("dead",len(S.Compressor().squeeze(ctx,on,dead))<len(ctx))
ck("anon idem",c.anonymize("Друг 2: привет\nДруг 1: ку")=="Друг 2: привет\nДруг 1: ку" and c.anonymize("Друг: привет")=="Друг 1: привет")
# в агенте
a=make(); run(a,E("лол",men=True)); ck("junk silent",not gen and not sent and a.cloud.log.day()["saved"]==1 and a.cloud.usage()[0]==0)
run(a,E("лол ты где",men=True)); ck("not junk",len(gen)==1)
a.pace=F.Pace(); run(a,E("/ask лол")); ck("command passes",len(gen)==2)
a.pace=F.Pace(); run(a,E("лол",chat=7,sender=7)); ck("dm untouched",len(gen)==3 and gen[-1][2] is False)
a.f["saver"]["level"]="off"; a.pace=F.Pace(); run(a,E("ок",men=True,sender=9)); ck("off passes",len(gen)==4)
S.ask_fast=lambda u,m,sy,us,t,n:(calls.append(us),"Друг 1 спорил")[1]; a.f["saver"].update(on=True); a.f["saver"]["from"]=100; calls.clear()
hist[:]=[M(f"реплика {i} "+"слово "*8,name="Ира") for i in range(15)]; a.pace=F.Pace(); run(a,E("ну и что думаешь",men=True,sender=10)); ck("names hidden in summary",calls and "Ира" not in calls[-1] and "раньше, коротко" in gen[-1][1] and "Ира" not in gen[-1][1])
done()
