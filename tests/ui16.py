import sys, asyncio, os, time, traceback, json, types
src=sys.argv[1]; sys.path.insert(0, src); sys.argv=["app.py","--demo"]
import app, qasync, pages, features as F
from PySide6.QtWidgets import QApplication, QMessageBox
q=QApplication([]); loop=qasync.QEventLoop(q); asyncio.set_event_loop(loop); q.setStyleSheet(app.qss())
app.Settings=lambda *a,**k: __import__("agent_core").Settings(setup_done=True, group_id=-5, group_title="Друзья", cloud_on=True, cloud_url="https://example.invalid/v1", cloud_key="k")
w=app.Window(); w.tray.hide(); m=w.main; a=w.agent; notes=[]; w.notify=lambda *x: notes.append(x)
def ck(n,x): print("OK  " if x else "FAIL",n)
try:
    # автозапуск на подставном реестре
    reg={}
    class K:
        def __enter__(s): return s
        def __exit__(s,*x): pass
    def q_(k,n):
        if n not in reg: raise FileNotFoundError
        return (reg[n],1)
    def del_(k,n):
        if n not in reg: raise FileNotFoundError
        reg.pop(n)
    sys.modules["winreg"]=types.SimpleNamespace(HKEY_CURRENT_USER=1,KEY_SET_VALUE=2,REG_SZ=1,OpenKey=lambda *x: K(),QueryValueEx=q_,SetValueEx=lambda k,n,z,t,v: reg.__setitem__(n,v),DeleteValue=del_)
    ck("autostart off", not pages.autostart_on()); pages.set_autostart(True); ck("autostart on", pages.autostart_on() and reg["TGAgentManager"].startswith('"')); pages.set_autostart(False); pages.set_autostart(False); ck("autostart removed", not reg)
    n=time.time(); ck("restart limit", [app.may_restart(n+i) for i in range(4)]==[True,True,True,False] and app.may_restart(n+1000))
    # тик: напоминание, сводка, копия, старые черновики
    app.DEMO=False
    a.f["important"].update(remind_min=1,summary_time="00:00"); i=a.inbox.add(who="@a",quote="важно",chat_id=1,msg_id=1); i["ts"]-=999; a.journal.add("replied",who="@a",quote="q",answer="b")
    a.drafts[1]=__import__("agent_core").Draft(1,-5,1,"@p","q","t","12:00",1,time.time()-99*3600); m.add_draft(vars(a.drafts[1]),notify=False)
    w.s.save(); a.f.save(); w._tick()
    ck("tick remind", any("Ждёт" in x[0] for x in notes)); ck("tick summary", any("Сводка" in x[0] for x in notes)); ck("tick draft expired", not a.drafts and not m.draft_cards); ck("tick backup", len(list(F.BACKUP_DIR.glob("auto_*")))==1)
    k=len(notes); w._tick(); ck("tick once", len(notes)==k)
    # журнал прошлых запусков
    from agent_core import LOG_FILE
    LOG_FILE.write_text("2026-12-01 10:00:00 INFO: старая запись\n2026-12-01 10:01:00 ERROR: сбой связи\n"+"".join(f"2026-12-03 10:00:0{j} INFO: x\n" for j in range(len(m.log_rows))),encoding="utf-8")
    m.load_old_logs(); ck("old logs", "старая запись" in m.log_rows[0].line and len(m.log_rows)>=2); m.log_find.setText("сбой"); ck("log search", sum(not r.isHidden() for r in m.log_rows)==1)
    # другой вариант
    c_=__import__("agent_core"); a.generate=lambda *x: "новый вариант"; a._add_draft(-5,9,"@z","как дела","норм","12:00",5,{"last":"как дела","user":"u","seen":[],"chat":True,"ctx":{},"avoid":[]})
    card=list(m.draft_cards.values())[0]; card.other(); t0=time.time()
    async def wait(f):
        while not f() and time.time()-t0<5: await asyncio.sleep(.05)
    loop.run_until_complete(wait(lambda: card.edit.text()=="новый вариант")); ck("other variant", card.edit.text()=="новый вариант")
    asked=[]; QMessageBox.question=staticmethod(lambda *x: asked.append(x[2]) or QMessageBox.Yes); card.auto(); ck("auto asks", "сам, без вопроса" in asked[0] and len(a.f["auto_ok"])==1)
    # предпросмотр и проверка связи
    P=m.page_w[5]; P.phrase.setText("привет"); P.preview(); loop.run_until_complete(wait(lambda: "новый" in P.out.text())); ck("preview", P.out.text().startswith("новый вариант"))
    P.phrase.setText("займи 500"); P.preview(); loop.run_until_complete(wait(lambda: "важное" in P.out.text())); ck("preview money", "важное" in P.out.text())
    a.cloud.models=lambda: ["m1","m2"]; a.ollama.version=lambda: None; import media as _md; _md.run_worker=lambda j,t: {"ok":True,"whisper":True}; Y=m.page_w[12]; Y.health(); t0=time.time(); loop.run_until_complete(wait(lambda: Y.hl.count()>=8)); ck("health rows", Y.hl.count()>=8)
    # восстановление копии: режим и включение не меняются сами
    w.s.confirm_mode=False; w.s.style="старый стиль"; w.s.save(); b=F.make_backup("manual"); w.s.confirm_mode=True; w.s.style="новый"; w.s.enabled=False; w.s.save(); quit_=[]; w.really_quit=lambda: quit_.append(1)
    Y.fill(); Y.bak.setCurrentIndex(Y.bak.findData(str(b))); Y.restore(); d=json.load(open(F.APP_DIR/"settings.json",encoding="utf-8")); ck("restore", quit_ and d["style"]=="старый стиль" and d["confirm_mode"] is True)
    # ошибки слотов
    ck("notice", (w.on_agent_event("notice",{"title":"t","text":"x"}), notes[-1][2]==("page",10))[1])
    m.go(7); from PySide6.QtTest import QTest; ck("shortcuts", len(m.findChildren(app.QShortcut))==12)
    w.set_mode(False); 
    # английский язык не ломает новые вкладки
    w.apply_language("en"); ck("english rebuild", w.main is not m and len(w.main.page_w)>=14)
except Exception: traceback.print_exc()
os._exit(0)