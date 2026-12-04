import sys, asyncio, os, time, traceback, json
sys.path.insert(0, "."); sys.argv=["app.py","--demo"]
import app, qasync, pages, features as F, vault, doctor
from PySide6.QtWidgets import QApplication, QMessageBox, QPushButton
from PySide6.QtCore import Qt
q=QApplication([]); loop=qasync.QEventLoop(q); asyncio.set_event_loop(loop)
app.Settings=lambda *a,**k: __import__("agent_core").Settings(setup_done=True, group_id=-5, group_title="Друзья", cloud_on=True, cloud_url="https://example.invalid/v1", cloud_key="k")
w=app.Window(); w.tray.hide(); a=w.agent; a.s.model='qwen2.5:7b'; w.s.model='qwen2.5:7b'; w.open_main(rebuild=True); m=w.main
def ck(n,x): print("OK  " if x else "FAIL",n)
def wait(f,t=6):
    t0=time.time()
    async def g():
        while not f() and time.time()-t0<t: await asyncio.sleep(.05)
    loop.run_until_complete(g()); return f()
try:
    m.go(12); Y=m.page_w[12]; asked=[]; QMessageBox.question=staticmethod(lambda *x: asked.append(x[2]) or QMessageBox.Yes); warn=[]; QMessageBox.warning=staticmethod(lambda *x: warn.append(x[2]))
    async def rows(_): return [("Ollama","bad","не запущена","Запустите Ollama","") ,("Модель новее","warn","есть qwen3.5:4b","Переключить?","model:qwen3.5:4b"),("Диск","ok","100 ГБ","","folder"),("Облако","bad","нет ключа","x","settings")]
    doctor.run=rows; Y.health(); ck("rows", wait(lambda: Y.hl.count()==4))
    bt=[b for b in Y.findChildren(QPushButton) if b.text() in ("Переключить","Открыть папку","Открыть")]; ck("buttons", sorted(b.text() for b in bt)==["Открыть","Открыть папку","Переключить"])
    ck("model untouched before", a.s.model!="qwen3.5:4b"); Y.act("settings"); ck("goes to settings", m.pages.currentIndex()==2)
    Y.act("model:qwen3.5:4b"); ck("model switched by button only", a.s.model=="qwen3.5:4b" and "запасной" in asked[-1]); m=w.main; Y=m.page_w[12]
    # секреты
    ck("hash hidden", Y.hash_row.isHidden()); a.s.lost={"api_hash":"dpapi:x"}; Y.secrets(); ck("hash asked", not Y.hash_row.isHidden() and "api_hash" in Y.sec.text())
    Y.hash.setText("bad"); Y.save_hash(); ck("bad hash refused", warn and a.s.lost); Y.hash.setText("0"*32); Y.save_hash(); ck("hash saved sealed", a.s.api_hash=="0"*32 and not a.s.lost and Y.hash_row.isHidden() and Y.hash.text()=="")
    raw=(F.APP_DIR/"settings.json").read_text(encoding="utf-8"); ck("sealed on disk", "0"*32 not in raw and "dpapi:" in raw)
    a.s.lost={"cloud_key":"dpapi:y"}; Y.secrets(); ck("cloud key asked", "Настройки" in Y.sec.text() and Y.hash_row.isHidden()); a.s.lost={}
    m.demo=False; b=F.make_backup("manual"); (b/"settings.json").write_text(json.dumps({"cloud_key":"plainplainplain1"})); Y.fill(); ck("old copies button", not Y.b_old.isHidden()); Y.protect(); ck("protected", Y.b_old.isHidden() and "plainplain" not in (b/"settings.json").read_text())
    Y.fill(); Y.bak.setCurrentIndex(Y.bak.findData(str(b))); ck("preview bad copy", "повреждён" in Y.binfo.text()); n=len(warn); Y.restore(); ck("bad copy not restored", len(warn)==n+1)
    b=F.make_backup("manual2"); Y.fill(); Y.bak.setCurrentIndex(Y.bak.findData(str(b))); ck("preview good", "Копия цела" in Y.binfo.text() and "КБ" in Y.binfo.text())
    ck("guard defaults", a.f["guard"]=={"on":True,"attack":"draft","lock_session":False})
    w.apply_language("en"); ck("english", w.main.page_w[12] is not Y)
except Exception: traceback.print_exc()
os._exit(0)
