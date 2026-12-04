import sys, asyncio, os, time, traceback, random
src, outdir, theme = sys.argv[1:4]
sys.path.insert(0, src); sys.argv=["app.py","--demo"]
import tempfile, json
d=tempfile.mkdtemp(); real=tempfile.mkdtemp
tempfile.mkdtemp=lambda *a,**k: d
os.makedirs(d+"/TGAgentManager"); open(d+"/TGAgentManager/features.json","w").write(json.dumps({"ui":{"theme":theme}}))
import app, qasync, pages, features as F
from PySide6.QtWidgets import QApplication, QMessageBox
q=QApplication([]); loop=qasync.QEventLoop(q); asyncio.set_event_loop(loop); q.setStyleSheet(app.qss())
app.Settings=lambda *a,**k: __import__("agent_core").Settings(setup_done=True, group_id=-5, group_title="Друзья", cloud_on=True, cloud_url="https://example.invalid/v1", cloud_key="k", style="пиши коротко", bans="без оскорблений")
w=app.Window(); w.tray.hide(); m=w.main; a=w.agent
try:
    for k,n in ((11,"@pavel"),(12,"@misha"),(13,"Вова")): a.seen.add(-5,"Друзья",k,n)
    a.seen.add(-6,"Сервер майнкрафт")
    a.f["persona"]["custom"]["Моя личность"]={**F.NEUTRAL,"tone":"friendly","humor":"some","likes":"Minecraft, Баротравма, мемы","avoid":"учёба","always_me":"работа над модом"}
    a.f["persona"]["active"]="Моя личность"
    a.f.d["rules"]=[{"kind":"chat","id":-6,"title":"Сервер майнкрафт","mode":"notify","persona":"","topics":"","cloud":False,"limit":0},{"kind":"person","id":11,"title":"@pavel","mode":"vip","persona":"Ехидный","topics":"","cloud":False,"limit":0}]
    a.inbox.add(who="@pavel",quote="займи 500 до завтра",why="деньги",chat_id=5,msg_id=1,link="tg://"); a.inbox.add(who="Вова (Друзья)",quote="когда встречаемся?",chat_id=-5,msg_id=2,link="tg://")
    a.memory.remember(11,"@pavel","слон или медведь?","медведь, но только весной",-5); a.memory.set(11,notes="любит моды, отвечать с юмором")
    random.seed(3)
    for i in range(13,-1,-1):
        k=time.strftime("%Y-%m-%d",time.localtime(time.time()-i*86400)); r=random.randint(5,120); a.cloud.log.days[k]={"req":r,"in":r*1800,"out":r*60,"total":r*1860,"chats":{"-5":r},"models":{"claude-haiku-5-5":r}}
    a.cloud._day=time.strftime("%Y-%m-%d"); a.cloud._count=a.cloud.log.day()["req"]; a.cloud._tokens=a.cloud.log.day()["total"]
    a.versions.add("начальная",F.make_snapshot(w.s,a.f)); a.f["auto_ok"].append({"chat_id":-5,"quote":"как дела бот","who":"x","ts":0})
    for i in (1,2): a.drafts[i]=__import__("agent_core").Draft(i,-5,i,"@pavel","слон или медведь, кто победит?","медведь. слон большой, но медведь злее\nи быстрее" if i==1 else "слон","12:30",11,time.time())
    w.open_main(rebuild=True); m=w.main; w.resize(1155,700)
    m.page_w[8].summary(); F.make_backup("manual")
    m.page_w[12].fill()
    for i,n in ((0,"home"),(1,"confirm"),(5,"persona"),(6,"rules"),(7,"schedule"),(8,"important"),(9,"memory"),(10,"costs"),(11,"prompts"),(12,"system"),(2,"settings"),(4,"logs")):
        m.go(i); q.processEvents(); w.ensurePolished(); w.grab().save(f"{outdir}/{theme}_{n}.png")
        p=m.page_w[i]
        if isinstance(p,pages.Page) and theme=="dark":
            s=p.scroll.widget(); p.scroll.verticalScrollBar().setValue(p.scroll.verticalScrollBar().maximum()); q.processEvents(); w.grab().save(f"{outdir}/{theme}_{n}2.png")
    m._index(); print("search", len(m._found), [x for x in m._found if "Тон" in x or "Тихие" in x.lower()][:4])
    m.jump(next(x for x in m._found if "Темп" in x)); print("jump page", m.pages.currentIndex())
    # взаимодействие без сети
    QMessageBox.question=staticmethod(lambda *a,**k: QMessageBox.Yes)
    P=m.page_w[5]; P.create("Вторая"); P.do_rename("Вторая","Третья"); print("persona", a.f["persona"]["active"], "Третья" in a.f.personas()); P.remove(); print("after del", a.f["persona"]["active"])
    R=m.page_w[6]; n=len(a.f["rules"]); R.kind.setCurrentIndex(1); R.add(); print("rule add", len(a.f["rules"])==n+1); R.drop(a.f["rules"][-1]); print("rule del", len(a.f["rules"])==n)
    S=m.page_w[7]; S.away(30); print("away", S.state.text()); S.mute(60); print("mute", S.state.text()); S.reset()
    I=m.page_w[8]; I.all_done(); print("inbox", a.inbox.waiting()==[], m.nav_btns[8].badge.text())
    c=list(m.draft_cards.values()); m.reject_all(); print("rejected", len(a.drafts)==0); m.drop_auto(a.f["auto_ok"][0])
    w.set_persona("Молчун"); print("tray persona", P.sel.currentData()); w._fill_tray_pers(); w._fill_tray_mode(); print("tray", len(w.tray_pers.actions()), len(w.tray_mode.actions()))
    print("mode before", w.s.confirm_mode); w.set_mode(False); print("mode after yes", w.s.confirm_mode); w.set_mode(True); QMessageBox.question=staticmethod(lambda *a,**k: QMessageBox.No); w.set_mode(False); print("mode after no", w.s.confirm_mode)
    X=m.page_w[11]; X.do_import(F.export_settings(w.s,a.f)); q.processEvents()
    q.processEvents(); print("rebuilt", w.main is not m)
    a.cloud.chat=lambda sy,us,**k: "Тип: ВЛАДЕЛЕЦ" if "владелец" in us.lower() else "Тип: ОТВЕТ\nТекст: норм"
    X=w.main.page_w[11]; loop.run_until_complete(X.compare(F.parse_phrases(F.PHRASES),a.versions.items[0]["data"],"начальная")); print(X.res.toPlainText().split("\n")[0]); X.grab().save(f"{outdir}/{theme}_cmp.png")
    X.diff(); print("diff", X.dif.toPlainText()[:60].replace("\n","/"))
    w._tick() if False else None
    from PySide6.QtGui import QCloseEvent
except Exception: traceback.print_exc()
os._exit(0)