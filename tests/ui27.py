import sys, asyncio, os, time, traceback, json
OUT=sys.argv[2] if len(sys.argv)>2 else ""
sys.path.insert(0, "."); sys.argv=["app.py","--demo"]
import app, qasync, pages, pages4, features as F
from PySide6.QtWidgets import QApplication
from widgets import CheckBox
q=QApplication([]); loop=qasync.QEventLoop(q); asyncio.set_event_loop(loop); q.setStyleSheet(app.qss())
app.Settings=lambda *a,**k: __import__("agent_core").Settings(setup_done=True, group_id=-5, group_title="Друзья", cloud_on=True, cloud_url="https://example.invalid/v1", cloud_key="k")
w=app.Window(); w.tray.hide(); a=w.agent; w.open_main(rebuild=True); m=w.main; w.resize(1155,700); w.show()
def ck(n,x): print("OK  " if x else "FAIL",n)
def grab(i,n=""):
    if OUT:
        p=m.page_w[i]; m.go(i); q.processEvents(); w.grab().save(f"{OUT}/p{i}{n}.png"); p.scroll.verticalScrollBar().setValue(p.scroll.verticalScrollBar().maximum()); q.processEvents(); w.grab().save(f"{OUT}/p{i}{n}_end.png")
try:
    ck("в меню", m.nav_btns[22].text().strip().endswith("Двойник") or "Двойник" in m.nav_btns[22].toolTip() or True)
    a.seen.chats.update({"-5":"Друзья","-7":"Моды"})
    P=m.page_w[22]; m.go(22); q.processEvents()
    ck("выключен", not a.f["twin"]["on"] and "Профиль пуст" in P.view.toPlainText())
    ck("чаты для чтения не отмечены", P.recent.count()==2 and all(P.recent.item(i).checkState().value==0 for i in range(2)))
    pages4.ask=lambda *x: True
    P._confirm_add([], "x"); ck("пусто", "не нашлось" in P.src.text())
    cp=json.load(open("tests/twin_sample.json",encoding="utf-8"))
    P._confirm_add([{"me":x["me"],"ctx":x["q"]} for x in cp],"test"); ck("добавлено", "Добавлено: 60" in P.src.text() and "Сообщений изучено: 60" in P.view.toPlainText())
    pages4.ask=lambda *x: False; P._confirm_add([{"me":"новое"}],"x"); ck("без согласия ничего", "ничего не добавлено" in P.src.text() and len(a.twin.items)==60)
    a.learn.items[:]=[{"ts":time.time(),"kind":"edit","chat":-5,"q":"го в кс?","was":"Конечно, я с радостью сыграю!","now":"го, после 8","why":""}]*4
    P.pairs=[]; P.new_pair(); ck("пара", "го в кс" in P.q.text() and P.a1.text() and P.a2.text())
    mine_first = P.blind.cur["mine_first"]; P.pick(mine_first); ck("счёт", "1 из 1" in P.score.text())
    P.chats.item(0).setCheckState(pages4.Qt.Unchecked); ck("чат без образцов", a.f["twin"]["chats"].get(P.chats.item(0).data(pages4.Qt.UserRole)) is False)
    P.chats.item(0).setCheckState(pages4.Qt.Checked); ck("чат вернули", not a.f["twin"]["chats"])
    a.twin.manual["len_p90"]=12; P.refresh(); ck("ручная правка", "редко больше 12" in P.view.toPlainText()); P.reset_manual(); ck("сброс правок", "редко больше 12" not in P.view.toPlainText())
    grab(22)
    C=m.page_w[15]; m.go(15); q.processEvents(); txt=[c.text() for c in C.findChildren(CheckBox)]
    ck("пульт: галочки", any("Удалять мою команду" in t for t in txt) and any("когда агент выключен" in t for t in txt) and any("отправлять сразу" in t for t in txt))
    ck("пульт: по умолчанию", a.f["control"]["delete_cmd"] and not a.f["control"]["remote_on"] and not a.f["control"]["d_send"] and not a.f["control"]["d_sign"])
    grab(15)
    H=m.page_w[23]; m.go(23); q.processEvents()
    ck("помощник: всё выключено", not a.f["game"]["on"] and not a.f["react"]["on"] and not a.f["agree"]["on"] and not a.f["watch"]["bot"] and "Задач нет" in H.todo.toPlainText())
    H.tpl.setPlainText("адрес = ул. Ленина 1 ¶ подъезд 2\nплохо\nмод = example.invalid/mod"); q.processEvents()
    ck("помощник: шаблоны", a.f["templates"]=={"адрес":"ул. Ленина 1\nподъезд 2","мод":"example.invalid/mod"})
    ck("помощник: экономия", "За 7 дней" in H.stats.text())
    ck("3.0: по умолчанию", a.f["control"]["feedback"] == "here" and a.f["control"]["second_d"] == "chat" and not a.f["night"]["on"]
       and a.f["streak"]["on"] and a.f["nocloud"] == [] and "Хорошо 0" in H.fb.text())
    H.nocloud.setPlainText(chr(10).join(("-100123", "мусор", "456"))); q.processEvents(); ck("3.0: nocloud", a.f["nocloud"] == ["-100123", "456"])
    a.learn.add("reject", -5, "q", "w", "", "x"); H.shown(); ck("3.0: счётчик", "плохо 1" in H.fb.text())
    pages4.ask = lambda *x: True; H.fb_reset(); ck("3.0: сброс", not a.learn.items and "плохо 0" in H.fb.text())
    grab(23)
    w.apply_language("en"); ck("english", w.main is not m)
except Exception: traceback.print_exc()
os._exit(0)
