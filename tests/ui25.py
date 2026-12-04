import sys, asyncio, os, time, traceback, types
OUT=sys.argv[2] if len(sys.argv)>2 else ""
sys.path.insert(0, "."); sys.argv=["app.py","--demo"]
import app, qasync, pages, features as F, media, extras
from PySide6.QtWidgets import QApplication, QMessageBox, QPushButton, QLineEdit
from widgets import CheckBox
q=QApplication([]); loop=qasync.QEventLoop(q); asyncio.set_event_loop(loop); q.setStyleSheet(app.qss())
app.Settings=lambda *a,**k: __import__("agent_core").Settings(setup_done=True, group_id=-5, group_title="Друзья", cloud_on=True, cloud_url="https://example.invalid/v1", cloud_key="k")
w=app.Window(); w.tray.hide(); a=w.agent; w.open_main(rebuild=True); m=w.main; w.resize(1155,700)
def ck(n,x): print("OK  " if x else "FAIL",n)
def grab(i):
    if OUT:
        p=m.page_w[i]; m.go(i); q.processEvents(); w.grab().save(f"{OUT}/p{i}.png"); p.scroll.verticalScrollBar().setValue(p.scroll.verticalScrollBar().maximum()); q.processEvents(); w.grab().save(f"{OUT}/p{i}b.png")
def box(p, t): return next(c for c in p.findChildren(CheckBox) if t in c.text())
try:
    QMessageBox.question=staticmethod(lambda *x: QMessageBox.Yes)
    K=m.page_w[17]; m.go(17); n=len(a.kb.items); K.example(); ck("пример заполнил поля", K.t.text().startswith("ПРИМЕР:") and K.wh.text() and K.sy.text()); ck("пример не сохранён", len(a.kb.items)==n)
    K.store(); ck("сохранённый пример агент не берёт", len(a.kb.items)==n+1 and "Здесь ваш ответ" not in a.kb.pick("fabric версия"))
    K.t.setText("Fabric"); K.x.setPlainText("Нужен для мода."); K.wh.setText("загрузчик модов"); K.sy.setText("лоадер"); K.store(); i=a.kb.items[-1]; ck("поля сохранены", i["what"]=="загрузчик модов" and i["syn"]=="лоадер")
    K.shown(); K.q.setText("что за лоадер"); ck("проверка видит синоним", "Fabric (загрузчик модов)" in K.found.text()); K.load(i); ck("правка показывает", K.wh.text()=="загрузчик модов" and K.sy.text()=="лоадер"); K.wh.setText("другое"); K.store(); ck("правка сохранилась", a.kb.items[-1]["what"]=="другое"); grab(17)
    I=m.page_w[8]; c=box(I,"Личные вопросы обо мне"); ck("личное включено", c.isChecked()); c.setChecked(False); ck("личное выключается", a.f["important"]["private"] is False); c.setChecked(True); grab(8)
    M=m.page_w[14]; m.go(14); c=box(M,"Прогревать модель"); ck("прогрев выключен", not c.isChecked() and not a.media.warm.alive()); calls=[]; a.media.warm_up=lambda: calls.append(1); c.setChecked(True); ck("галочка зовёт прогрев", calls and a.f["media"]["warm"]); c.setChecked(False)
    ck("оценка длины", "Самая длинная запись" in M.est.text() and "Прогрева нет" in M.est.text()); grab(14)
    w.apply_language("en"); ck("english", w.main is not m)
except Exception: traceback.print_exc()
os._exit(0)
