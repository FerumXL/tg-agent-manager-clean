import sys, asyncio, os, time, traceback, json
src=sys.argv[1]; sys.path.insert(0, src); sys.argv=["app.py","--demo"]
import app, qasync, pages, pages2, features as F, types
from PySide6.QtWidgets import QApplication
q=QApplication([]); loop=qasync.QEventLoop(q); asyncio.set_event_loop(loop); q.setStyleSheet(app.qss())
app.Settings=lambda *a,**k: __import__("agent_core").Settings(setup_done=True, group_id=-5, group_title="Друзья", cloud_on=True, cloud_url="https://example.invalid/v1", cloud_key="k")
w=app.Window(); w.tray.hide(); a=w.agent; w.open_main(rebuild=True); m=w.main
def ck(n,x): print("OK  " if x else "FAIL",n)
pages2.ask=lambda *x: True
async def go():
    try:
        m.go(17); p=m.page_w[17]; p.store(); ck("empty refused",not a.kb.items)
        p.t.setText("Мод"); p.x.setPlainText("качать тут"); p.store(); ck("kb add",len(a.kb.items)==1)
        p.load(a.kb.items[0]); p.x.setPlainText("качать там"); p.store(); ck("kb edit",len(a.kb.items)==1 and a.kb.items[0]["text"]=="качать там")
        p.q.setText("где мод"); ck("probe","качать там" in p.found.text()); p.drop(a.kb.items[0]); ck("kb drop",not a.kb.items)
        m.go(18); p=m.page_w[18]; n=[0]
        def ts(s,t): n[0]+=1; return ("ВЛАДЕЛЕЦ","") if "ВЛАДЕЛЕЦ"==dict(F.parse_phrases(__import__("extras").REGRESS))[t] else ("ОТВЕТ","ок")
        a.try_snapshot=ts; rows=F.parse_phrases(__import__("extras").REGRESS); await p.run_set(rows)
        ck("regress",n[0]==26 and len(a.regress.runs)==1 and "Не хуже" in p.rn.text())
        a.try_snapshot=lambda s,t:("ОТВЕТ","ок"); await p.run_set(rows); ck("regress worse","Хуже прошлого" in p.rn.text() and p.b_r.isEnabled() and not p.b_s.isEnabled())
        def boom(s,t): raise RuntimeError("нет связи")
        a.try_snapshot=boom; await p.run_set(rows); ck("regress error","нет связи" in p.rn.text() and len(a.regress.runs)==2 and p.b_r.isEnabled())
        m.go(11); p=m.page_w[11]; a.f["call"]["agent"]="Кеша"; import extras; t=extras.export_all(m.s,a.f,a.kb,a.versions,False,False); a.f["call"]["agent"]=""; p.do_import(t); ck("import ui",a.f["call"]["agent"]=="Кеша" and a.f is m.agent.f)
    except Exception: traceback.print_exc()
    sys.stdout.flush(); os._exit(0)
with loop: loop.run_until_complete(go())
