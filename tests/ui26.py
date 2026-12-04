import sys, asyncio, os, time, traceback
OUT=sys.argv[2] if len(sys.argv)>2 else ""
sys.path.insert(0, "."); sys.argv=["app.py","--demo"]
import app, qasync, pages, features as F, webpanel as WP
from PySide6.QtWidgets import QApplication, QMessageBox, QPushButton, QLineEdit
from widgets import CheckBox
q=QApplication([]); loop=qasync.QEventLoop(q); asyncio.set_event_loop(loop); q.setStyleSheet(app.qss())
app.Settings=lambda *a,**k: __import__("agent_core").Settings(setup_done=True, group_id=-5, group_title="Друзья", cloud_on=True, cloud_url="https://example.invalid/v1", cloud_key="k")
w=app.Window(); w.tray.hide(); a=w.agent; w.open_main(rebuild=True); m=w.main; w.resize(1155,700); w.show()
def ck(n,x): print("OK  " if x else "FAIL",n)
def grab(i,n=""):
    if OUT:
        p=m.page_w[i]; m.go(i); q.processEvents(); w.grab().save(f"{OUT}/p{i}{n}.png"); p.scroll.verticalScrollBar().setValue(p.scroll.verticalScrollBar().maximum()); q.processEvents(); w.grab().save(f"{OUT}/p{i}{n}b.png"); p.scroll.verticalScrollBar().setValue(0)
try:
    P=m.page_w[21]; m.go(21); q.processEvents(); c=P.findChildren(CheckBox)[0]; ck("выключена", not c.isChecked() and "Выключена" in P.state.text() and not P.b_code.isEnabled()); ck("в меню", any("С телефона" in b.t.text() for b in m.nav_btns))
    c.setChecked(True); ck("в демо не запускается", not a.web.running() and "демо" in P.state.text()); c.setChecked(False)
    P.pw.setText("коротко"); P.save_pw(); ck("короткий пароль", not a.f["web"]["pw"] and "короче" in P.note.text()); P.pw.setText("длинный-пароль-1"); P.save_pw(); ck("пароль", a.f["web"]["pw"].startswith("scrypt$") and not P.pw.text())
    P.pw.setText(""); P.save_pw(); ck("пароль убран", a.f["web"]["pw"]=="")
    m.demo=False; a.f["web"]["host"]="0.0.0.0"; a.f["web"]["on"]=True; P.apply(); ck("опасный адрес", not a.web.running() and "нельзя" in P.state.text()); grab(21,"_bad")
    a.f["web"]["host"]="127.0.0.1"; import socket; s=socket.socket(); s.bind(("127.0.0.1",0)); a.f["web"]["port"]=s.getsockname()[1]; s.close(); P.apply(); ck("работает", a.web.running() and "http://127.0.0.1" in P.state.text()); P.code(); ck("код показан", a.web.auth.code[:4] in P.codel.text() and P.b_code.isEnabled()); grab(21)
    tok,_=a.web.auth.login("127.0.0.1", a.web.auth.code, "", "", 12); P.refresh(); ck("кто вошёл", "127.0.0.1" in P.who.text() and not P.codel.text()); P.kick(); ck("выгнать", not a.web.auth.sessions and not P.who.text())
    a.f["web"]["on"]=False; P.apply(); ck("выключили", not a.web.running() and "Выключена" in P.state.text()); m.demo=True
    w.apply_language("en"); ck("english", w.main is not m)
except Exception: traceback.print_exc()
os._exit(0)
