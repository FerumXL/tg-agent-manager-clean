import sys, asyncio, os, time, traceback, json, types
OUT=sys.argv[2] if len(sys.argv)>2 else ""
sys.path.insert(0, "."); sys.argv=["app.py","--demo"]
import app, qasync, pages, pages3, life as L, features as F
from PySide6.QtWidgets import QApplication, QMessageBox, QPushButton, QLineEdit
q=QApplication([]); loop=qasync.QEventLoop(q); asyncio.set_event_loop(loop); q.setStyleSheet(app.qss())
app.Settings=lambda *a,**k: __import__("agent_core").Settings(setup_done=True, group_id=-5, group_title="Друзья", cloud_on=True, cloud_url="https://example.invalid/v1", cloud_key="k")
w=app.Window(); w.tray.hide(); a=w.agent; a.f["rules"].append({"kind":"person","id":7,"title":"Вася","mode":"default","persona":"","topics":"","cloud":False,"limit":0})
w.open_main(rebuild=True); m=w.main; w.resize(1155,700)
def ck(n,x): print("OK  " if x else "FAIL",n)
def grab(i):
    if OUT:
        p=m.page_w[i]; m.go(i); q.processEvents(); w.grab().save(f"{OUT}/p{i}.png"); p.scroll.verticalScrollBar().setValue(p.scroll.verticalScrollBar().maximum()); q.processEvents(); w.grab().save(f"{OUT}/p{i}b.png")
try:
    QMessageBox.question=staticmethod(lambda *x: QMessageBox.Yes)
    # план дня
    S=m.page_w[7]; m.go(7); ck("no plan", a.f["schedule"]["plan"]==[]); S.plan_add(); x=a.f["schedule"]["plan"][0]; ck("plan row", x["mode"]=="ask" and S.plan_l.count()==1)
    combo=[c for c in S.findChildren(pages.ComboBox) if c.findData("sleep")>=0][0]; ck("no auto choice", [combo.itemData(i) for i in range(combo.count())]==["ask","notify","sleep"]); combo.setCurrentIndex(combo.findData("sleep")); ck("mode set", x["mode"]=="sleep")
    x.update({"from":"00:00","to":"23:59"}); S.refresh(); ck("state shows plan", "План дня" in S.state.text() or "сплю" in S.state.text()); S.plan_day(x,0,False); ck("day", 0 not in x["days"]); S.plan_demo(); ck("demo off by default", all(not r["on"] for r in a.f["schedule"]["plan"][1:])); grab(7); S.plan_drop(x); ck("drop", len(a.f["schedule"]["plan"])==2); ck("mode untouched", w.s.confirm_mode is True)
    # профили
    R=m.page_w[6]; R.fill(); e=[e for e in R.findChildren(QLineEdit) if "развод" in e.placeholderText()][0]; e.setText("учёба"); ck("avoid saved", a.f["rules"][0]["avoid"]=="учёба"); c=[c for c in R.findChildren(pages.ComboBox) if c.findData("client")>=0][0]; c.setCurrentIndex(c.findData("client")); ck("tone saved", a.f["rules"][0]["tone"]=="client"); grab(6)
    # подозрительное
    W=m.page_w[18]; a.scam.items.clear(); a.scam.add(who="@x", who_id=5, chat="", quote="это ты на фото? bit.ly/a", why="«это ты на фото?»", link=""); W.shown(); bt=[b for b in W.findChildren(QPushButton) if b.text()=="Черновик жалобы"]; ck("scam row", len(bt)==1); import pages2; clip=[]; pages2.QGuiApplication=types.SimpleNamespace(clipboard=lambda: types.SimpleNamespace(setText=clip.append)); bt[0].click(); ck("complaint", "Жалоба" in W.sc_t.toPlainText() and "решаете вы" in W.sc_t.toPlainText() and clip[0].startswith("Жалоба")); grab(18)
    W.scam_drop(0); loop.run_until_complete(asyncio.sleep(.1)); ck("scam dropped", not a.scam.items)
    W.unanswered(); loop.run_until_complete(asyncio.sleep(.1)); ck("no telegram", "Нет связи" in W.uo.text())
    # журнал
    J=m.page_w[20]; ck("page", isinstance(J,pages3.DecisionsPage)); F.atomic_write(a.journal.path,"")
    a.seen.add(-6,"Сервер"); 
    for k,c_,r_ in (("replied",-5,""),("skip",-5,"предфильтр: пустая реакция"),("urgent",-6,"деньги"),("draft",7,"⚠ похоже на обман: приз"),("blocked",-6,"похоже на ключ или токен")): a.journal.add(k,who="@vasya",quote="сообщение",answer="ответ" if k=="replied" else "",reason=r_,chat_id=c_,by="вас тегнули")
    m.go(20); J.shown(); ck("rows", J.t.rowCount()==5 and J.chat.count()==4); J.kind.setCurrentIndex(J.kind.findData("skip")); ck("kind", J.t.rowCount()==1 and "предфильтр" in J.t.item(0,4).text()); J.kind.setCurrentIndex(0); J.chat.setCurrentIndex(J.chat.findData("-6")); ck("chat", J.t.rowCount()==2); J.chat.setCurrentIndex(0); J.find.setText("деньги"); ck("find", J.t.rowCount()==1); J.find.setText(""); grab(20)
    J.wipe(); ck("wipe", J.t.rowCount()==0)
    # расход
    C=m.page_w[10]; a.cloud.log.add_request(-5,"m",7); a.cloud.log.add_tokens({"total_tokens":1500},-5,7); a.cloud._day=time.strftime("%Y-%m-%d"); a.cloud._count=300; a.seen.people["7"]="Вася"; C.shown(); ck("people", "Вася 1 (1.5k)" in C.people.text()); ck("forecast", "К концу суток" in C.fc.text()); grab(10)
    # черновик с переводом
    a._add_draft(-5,9,"@john","hello how are you","fine","12:00",5,{}); card=list(m.draft_cards.values())[-1]; ck("no tr", card.tr_l.isHidden()); w.on_agent_event("draft_tr",{"id":card.d["id"],"tr":"привет"}); ck("tr shown", not card.tr_l.isHidden() and "привет" in card.tr_l.text())
    # сплю: без уведомления
    notes=[]; w.notify=lambda *x: notes.append(x); w.s.urgent_notify=True; ev={"kind":"urgent","who":"В","quote":"x","time":"1","reason":"деньги","chat_id":1,"msg_id":1,"link":"","inbox_id":1}
    m.add_event({**ev,"quiet":True}); ck("quiet", not notes); w.on_agent_event("event",ev); ck("loud", len(notes)==1)
    i=a.inbox.add(who="J",quote="lend me money",link="",chat_id=1,msg_id=1,why=""); i["tr"]="займи денег"; m.page_w[8].fill(); ck("inbox tr", any("займи денег" in l.text() for l in m.page_w[8].findChildren(pages.QLabel)))
    w.apply_language("en"); ck("english", w.main is not m)
except Exception: traceback.print_exc()
os._exit(0)
