"""Демо-данные для скриншотов: запуск `app.py --demo`. В обычном режиме не используются."""

GROUPS = [
    {"id": -1001, "title": "Разработка мода", "members": 326},
    {"id": -1002, "title": "Колледж", "members": 94},
    {"id": -1003, "title": "Друзья", "members": 12},
]


def fill(w):
    s = w.s
    s.group_title = "Разработка мода"
    s.model = "qwen3.5:4b"
    m = w.main
    m.refresh_header()
    m.add_event({"kind": "pause", "who": "@toxic_user", "sender_id": 1, "time": "14:15", "until": "14:35",
                 "reason": "Слишком активная переписка (3 ответа за 10 мин)"})
    m.add_event({"kind": "urgent", "who": "@dev_guy", "quote": "у тебя есть старая сборка 1.20.1? очень нужно",
                 "time": "14:15", "chat_id": 0, "msg_id": 0, "link": "tg://"})
    m.add_event({"kind": "skip", "who": "@random_user", "time": "14:20",
                 "reason": "Не к нам (не тегнули и не ответ на моё сообщение)"})
    m.add_event({"kind": "replied", "who": "@modder_42", "quote": "а когда выйдет новая версия?",
                 "answer": "планирую на этой неделе, ещё тестирую генерацию карт", "time": "14:27"})
    m.set_stats({"replied": 28, "urgent": 4, "skipped": 11})
    m.add_draft({"id": 101, "chat_id": 0, "msg_id": 0, "sender": "@player1337",
                 "quote": "а это вообще легально?)", "text": "в пределах разумного — да, это просто модификация игры",
                 "time": "14:28"})
    m.add_draft({"id": 102, "chat_id": 0, "msg_id": 0, "sender": "@modder_42",
                 "quote": "можешь скинуть конфиг генерации?", "text": "да, ща скину, минуту", "time": "14:32"})
    m.seg_ask.setChecked(True)
    for lv, t in (("INFO", "агент включён, слежу за группой «Разработка мода»"),
                  ("INFO", "ответил @modder_42: планирую на этой неделе"), ("WARN", "срочный вопрос от @dev_guy"),
                  ("WARN", "пауза перепалки с @toxic_user на 20 мин"), ("ERROR", "ошибка нейросети: timed out")):
        m.add_log({"time": "14:2" + str(len(m.log_rows)) + ":05", "level": lv, "text": t})
    m.switch.setChecked(True)
