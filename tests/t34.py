"""3.0.1: окно подтверждения внутри async-слота не ломает другие задачи; «оглохший» Telegram → перезапуск."""
import os; os.environ["QT_QPA_PLATFORM"] = "offscreen"   # ни одного настоящего окна на экране
import sys, asyncio, time, os, re, glob
from fake import ck, done, make, Cl
import pages, qasync
from PySide6.QtWidgets import QApplication, QMessageBox, QFileDialog
from PySide6.QtCore import QTimer

q = QApplication.instance() or QApplication([]); q.setQuitOnLastWindowClosed(False)   # в программе окно и трей остаются
loop = qasync.QEventLoop(q); asyncio.set_event_loop(loop)
errs = []
loop.set_exception_handler(lambda _l, c: errs.append(str(c.get("exception") or c.get("message"))))


def press(answer):                       # «пользователь» нажимает кнопку в открытом окне
    def go():
        for w in q.topLevelWidgets():
            if isinstance(w, QMessageBox) and w.isVisible():
                w.button(answer).click(); return
            if isinstance(w, QFileDialog) and w.isVisible():
                w.reject(); return
        QTimer.singleShot(50, go)
    QTimer.singleShot(300, go)


async def other(cnt, stop):              # «приём сообщений Telegram» — должен идти, пока открыто окно
    while not stop.is_set():
        cnt[0] += 1; await asyncio.sleep(0.02)


async def scenario(dialog):
    cnt, stop = [0], asyncio.Event()
    t = asyncio.ensure_future(other(cnt, stop))
    await asyncio.sleep(0.05)
    res = await dialog()
    before = cnt[0]; await asyncio.sleep(0.2)
    stop.set(); await asyncio.sleep(0.05)
    return res, cnt[0] > before, t.done() and not t.cancelled()


async def go():
    # 2) новый: ask_a — других задач не трогает, ответ верный
    errs.clear(); press(QMessageBox.Yes)
    r, alive, fin = await scenario(lambda: pages.ask_a(None, "новый вопрос"))
    ck("ask_a да", r is True); ck("ask_a задачи живы", alive and fin); ck("ask_a без ошибок цикла", not errs)
    errs.clear(); press(QMessageBox.No)
    r, alive, fin = await scenario(lambda: pages.ask_a(None, "новый вопрос"))
    ck("ask_a нет", r is False); ck("ask_a нет: без ошибок", not errs and alive)
    errs.clear(); press(QMessageBox.Ok)
    r, alive, fin = await scenario(lambda: pages.info_a(None, "сообщение"))
    ck("info_a без ошибок", not errs and alive and fin)
    errs.clear(); press(None)
    r, alive, fin = await scenario(lambda: pages.open_file_a(None, "файл", "*.*"))
    ck("open_file_a отмена", r == "" and not errs and alive)

    # 3) «оглох»: Telegram не отвечает на проверку два раза подряд → причина для перезапуска
    a = make()
    a.DEAF_WAIT = 0.1; a.DEAF_EVERY = 0
    class Deaf(Cl):
        async def __call__(self, req): await asyncio.sleep(5)
    class Ok(Cl):
        async def __call__(self, req): return "state"
    class Net(Cl):
        async def __call__(self, req): raise ConnectionError("x")
    a.client = Ok(); a.running = True
    await a.watch(); ck("ответил: не глухой", not a._deaf and a._deaf_n == 0 and a._watch_ts > 0)
    a.client = Deaf()
    await a.watch(); ck("1 раз без ответа: ещё ждём", not a._deaf and a._deaf_n == 1)
    a.client = Ok(); await a.watch(); ck("ответил: счётчик сброшен", a._deaf_n == 0)
    a.client = Net(); await a.watch(); ck("ошибка сети: не глухой (переподключение отдельно)", not a._deaf)
    a.client = Deaf(); await a.watch(); await a.watch()
    ck("2 подряд без ответа: перезапуск", a._deaf == "агент перестал получать ответы Telegram")
    b = make(); b.client = Deaf(); b.running = True; b.DEAF_WAIT = 0.1
    b._deaf_last = time.time(); await b.watch(); ck("не чаще раза в 2 минуты", not b.__dict__.get("_deaf_n"))

    # 4) в async-слотах окна больше нет блокирующих окон
    bad = []
    for f in ["app.py"] + glob.glob("pages*.py"):
        L = open(f, encoding="utf-8").read().split("\n")
        for i, l in enumerate(L):
            if "asyncSlot" in l and L[i + 1].strip().startswith("async def"):
                ind = len(L[i + 1]) - len(L[i + 1].lstrip()); j = i + 2
                while j < len(L) and (not L[j].strip() or len(L[j]) - len(L[j].lstrip()) > ind):
                    if re.search(r"(?<![\w.])ask\(|QMessageBox\.(question|information|warning|critical)|\.exec\(|QFileDialog\.get|QInputDialog\.get", L[j]):
                        bad.append(f"{f}:{j + 1}")
                    j += 1
    ck("нет блокирующих окон в async-слотах " + " ".join(bad), not bad)

async def old_way():                     # старый способ: блокирующий вопрос внутри задачи — ошибка 04.12
    errs.clear(); press(QMessageBox.Yes)
    async def old(): return pages.ask(None, "старый вопрос")
    await scenario(old)

with loop:
    loop.run_until_complete(go())
    try:
        loop.run_until_complete(asyncio.wait_for(old_way(), 3))
    except BaseException:
        pass
    ck("старый способ воспроизводит ошибку (цикл ломается)", any("Cannot enter into task" in e for e in errs))
done()
os._exit(0)
