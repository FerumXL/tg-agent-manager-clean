import re
from fake import *
import remote as R, panic, control as K, owner_tools as O
# --- время из фразы
now = time.mktime((2026, 12, 4, 10, 0, 0, 0, 0, -1))          # пятница 10:00
W = lambda t: (O.hm(O.when(t, now)[0], now) if O.when(t, now)[0] else "-", O.when(t, now)[1])   # noqa: E731
ck("when", [W(x) for x in ("завтра в 18 позвонить маме", "через 30 минут чай", "через 2 часа сервер", "18:30 тренировка", "позвонить в 6",
                           "купить хлеб", "в 2026 году", "через полчаса", "в субботу в 12:30 др", "05.12 17:00 встреча", "завтрак в 9")] ==
   [("завтра 18:00", "позвонить маме"), ("10:30", "чай"), ("12:00", "сервер"), ("18:30", "тренировка"), ("18:00", "позвонить"), ("-", "купить хлеб"),
    ("-", "в 2026 году"), ("10:30", ""), ("завтра 12:30", "др"), ("завтра 17:00", "встреча"), ("21:00", "завтрак")])
ck("what", O.what("напомни мне про звонок") == "звонок" and O.what("") == "напоминание")
ck("day_hm parse back", O.when(O.day_hm(now + 3 * 86400 + 600, now) + " x", now)[0] == now + 3 * 86400 + 600 - 0)
ck("agreement", O.agreement("ну что, встретимся в субботу в 18?", now)[0] == time.mktime((2026, 12, 5, 18, 0, 0, 0, 0, -1))
   and O.agreement("скинь лог", now) is None and O.agreement("встретимся как-нибудь", now) is None and O.agreement("в 18 был дома", now) is None)
ck("reaction", [O.reaction(x) for x in ("спасибо!", "ахаха", "ок", "ок, а когда?", "СПС", "лол)", "ты придёшь?")] == ["❤", "😁", "👍", "", "❤", "😁", ""])
ck("game", O.game_on({"on": True, "procs": "javaw.exe, cs2.exe"}, {"JAVAW.EXE".lower(), "explorer.exe"}) == "javaw.exe"
   and O.game_on({"on": False, "procs": "javaw.exe"}, {"javaw.exe"}) == "" and O.game_on({"on": True, "procs": ""}, {"javaw.exe"}) == "")
ck("saved minutes", O.saved_minutes(10, 2) == 5 and O.saved_minutes(0, 0) == 0 and O.saved_minutes(0, 4) == 0 and O.saved_minutes(2, 4) == 1)
ck("defaults off", not F.DEFAULTS["game"]["on"] and not F.DEFAULTS["react"]["on"] and not F.DEFAULTS["agree"]["on"] and not F.DEFAULTS["watch"]["bot"]
   and F.DEFAULTS["templates"] == {} and not F.DEFAULTS["react"]["in_ask"] and not F.DEFAULTS["game"]["later"])
ck("aliases D", [R.parse(x, "me") for x in ("/todo хлеб", "/напомни завтра в 9 x", "/т адрес", "/send 5 22:00", "/дела")] ==
   [("todo", "хлеб"), ("remind", "завтра в 9 x"), ("t", "адрес"), ("send", "5 22:00"), ("todo", "")])
# --- агент: мои команды
dele = []
async def delm(self, chat, ids, revoke=False): dele.append((chat, tuple(ids), revoke))
Cl.delete_messages = delm
calls_ = []
async def call_(self, req): calls_.append(req); return None
Cl.__call__ = call_
a = make(confirm_mode=True); a.f["control"]["saved"] = True; a.f["control"]["feedback"] = "saved"   # 3.0: старое поведение, новое в t32
a.todo = O.Todo(F.APP_DIR / "todo_t.json")
def OUT(t, chat=-5):
    e = E(t, chat=chat, sender=99); e.message.out = True; e.message.via_bot_id = None; return e
me = lambda: [x for x in sent if x[0] == "me"]                   # noqa: E731
grp = lambda: [x for x in sent if x[0] == -5]                    # noqa: E731
last = lambda: me()[-1][1] if me() else ""                       # noqa: E731
def cmd(t, chat=-5): a._rate = R.Rate(99, 60); run(a, OUT(t, chat), out=True); return last()
r = cmd("/todo купить хлеб"); ck("todo add", "№1" in r and a.todo.open()[0]["text"] == "купить хлеб" and not grp())
r = cmd("/дела"); ck("todo list", "1. купить хлеб" in r)
r = cmd("/todo готово 1"); ck("todo done", "готово" in r and not a.todo.open())
r = cmd("/todo в 18:30 забрать посылку"); ck("todo with time", "напомню" in r and a.todo.open()[-1]["at"] > 0 and a.todo.open()[-1]["text"] == "забрать посылку")
r = cmd("/напомни через 30 минут чай"); ck("remind", r.startswith(K.MARK + "Напомню") and "чай" in r)
r = cmd("/remind когда-нибудь"); ck("remind no time", "Не понял" in r)
tea = [i for i in a.todo.items if i["text"] == "чай"][0]; tea["at"] = time.time() - 5
n = len(me()); asyncio.run(a.owner_tick()); ck("remind fires to me", len(me()) == n + 1 and "⏰" in last() and "чай" in last() and not grp())
n = len(me()); asyncio.run(a.owner_tick()); ck("remind once", len(me()) == n)
a.todo.add("старое", time.time() - 4000); asyncio.run(a.owner_tick()); ck("late remind marked", "с опозданием" in last())
# шаблоны
r = cmd("/t адрес = ул. Ленина 1, подъезд 2"); ck("tpl save", "сохранён" in r and a.f["templates"]["адрес"] == "ул. Ленина 1, подъезд 2")
r = cmd("/t ключ = sk-proj-ABCDEFGHIJKLMNOPQRSTUVWXYZ123456"); ck("tpl no secrets", "не сохраняю" in r and "ключ" not in a.f["templates"])
n = len(dele); r = cmd("/т адрес"); ck("tpl sent to chat", grp() and grp()[-1][1] == "ул. Ленина 1, подъезд 2" and "отправлен" in r and len(dele) == n + 1)
r = cmd("/t адрес", chat=99); ck("tpl in saved shows", "ул. Ленина 1" in r)
r = cmd("/t"); ck("tpl list", "адрес" in r)
r = cmd("/t нет_такого"); ck("tpl missing", "нет" in r)
panic.trigger("тест"); k0 = len(grp()); r = cmd("/t адрес"); ck("tpl blocked by panic", len(grp()) == k0 and "не получилось" in r); panic.clear()
r = cmd("/t удали адрес"); ck("tpl delete", "удалён" in r and "адрес" not in a.f["templates"])
# отложенная отправка
a.drafts.clear(); a.pace = F.Pace(); run(a, E("как дела?", men=True)); d = list(a.drafts.values())[-1]
r = cmd(f"/send {d.id} через 30м"); ck("send later set", "уйдёт" in r and a.todo.for_draft(d.id))
k0 = len(grp()); asyncio.run(a.owner_tick()); ck("not yet", len(grp()) == k0 and d.id in a.drafts)
a.todo.for_draft(d.id)["at"] = time.time() - 1; asyncio.run(a.owner_tick()); ck("sent later", len(grp()) == k0 + 1 and d.id not in a.drafts and "отправлен" in last())
run(a, E("а ты?", men=True, sender=8)); d = list(a.drafts.values())[-1]
cmd(f"/send {d.id} 22:00"); r = cmd(f"/send {d.id} отмена"); ck("send cancel", "отменена" in r and not a.todo.for_draft(d.id))
cmd(f"/send {d.id} через 30м"); a.drafts.pop(d.id); a.todo.for_draft(d.id)["at"] = time.time() - 1; k0 = len(grp())
asyncio.run(a.owner_tick()); ck("send skipped if draft gone", len(grp()) == k0 and "уже не в очереди" in last())
run(a, E("ну что?", men=True, sender=9)); d = list(a.drafts.values())[-1]
cmd(f"/send {d.id} через 30м"); a.todo.for_draft(d.id)["at"] = time.time() - 4000; k0 = len(grp())
asyncio.run(a.owner_tick()); ck("late send not sent", len(grp()) == k0 and "не отправил" in last() and d.id in a.drafts)
ck("send unknown", "нет" in cmd("/send 999 22:00"))
# /д через 30м
a.task_model = lambda system, data, cloud, *x, **k: "ок, гляну"
hist[:] = [M("скинь лог", sender=7, mid=900)]
r_ = cmd("/д через 30м"); dd = list(a.drafts.values())[-1]
ck("/д later", dd.text == "ок, гляну" and a.todo.for_draft(dd.id) and "уйдёт" in last())
hist[:] = [M("займи 500 до завтра", sender=7, mid=901)]
cmd("/д через 30м"); dd = list(a.drafts.values())[-1]; ck("/д later not for money", not a.todo.for_draft(dd.id) and "сам позже не отправлю" in last())
# --- «Я в игре»
a2 = make(confirm_mode=False, cloud_on=False); a2.todo = O.Todo(F.APP_DIR / "todo_t2.json")
gen.clear(); a2.gaming = "javaw.exe"; a2.pace = F.Pace(); sent.clear()
a2.generate = c.Agent.generate.__get__(a2)
a2.ollama.chat = lambda *x, **k: (_ for _ in ()).throw(AssertionError("ollama in game"))
run(a2, E("как дела?", men=True)); ck("game: no local model, silent", not [x for x in sent if x[0] == -5])
a2.f["game"].update(later=True); a2.pace = F.Pace(); run(a2, E("ты тут?", men=True, sender=8))
ck("game: later text once", [x[1] for x in sent if x[0] == -5] == ["в игре, отвечу позже"])
a2.pace = F.Pace(); run(a2, E("ау", men=True, sender=9)); ck("game: later once per hour", len([x for x in sent if x[0] == -5]) == 1)
ck("game: urgent by words", c.Agent.generate(a2, "меня избили, помоги срочно", "x", None, None, False) in ("СРОЧНО", ""))
import media as MD
a2.f["media"]["device"] = "gpu"; ck("game: whisper on cpu", a2.media._voice_job()["device"] == "cpu")
a2.gaming = ""; ck("no game: gpu kept", a2.media._voice_job()["device"] == "cuda"); a2.f["media"]["device"] = "cpu"
a2.gaming = "javaw.exe"; ck("game: no vision", a2.media.vision("nofile.png") == "")
ck("game: shorten without model", a2.media.shorten("слово " * 400, "текст").endswith("…"))
a2.f["game"]["on"] = True; O_names = O.running_names
O.running_names = lambda: {"cs2.exe"}; a2.f["game"]["procs"] = "cs2.exe"; asyncio.run(a2.game_tick()); ck("game tick on", a2.gaming == "cs2.exe")
O.running_names = lambda: set(); asyncio.run(a2.game_tick()); ck("game tick off", a2.gaming == ""); O.running_names = O_names
a2.f["game"]["on"] = False; asyncio.run(a2.game_tick()); ck("game off: no scan", a2.gaming == "")
# --- реакции
a3 = make(confirm_mode=False); calls_.clear(); sent.clear()
a3.pace = F.Pace(); run(a3, E("спасибо!", men=True)); ck("react off by default", not calls_)
a3.f["react"]["on"] = True; sent.clear(); a3.pace = F.Pace(); run(a3, E("спасибо!", men=True, sender=8))
ck("react instead of text", len(calls_) == 1 and type(calls_[0]).__name__ == "SendReactionRequest" and calls_[0].reaction[0].emoticon == "❤" and not sent)
a3.pace = F.Pace(); run(a3, E("а когда?", men=True, sender=9)); ck("no react on question", len(calls_) == 1 and sent)
a3.s.confirm_mode = True; a3.pace = F.Pace(); run(a3, E("ок", men=True, sender=10)); ck("react not in ask mode", len(calls_) == 1)
a3.f["react"]["in_ask"] = True; a3.pace = F.Pace(); run(a3, E("ок", men=True, sender=11)); ck("react in ask when allowed", len(calls_) == 2)
a3.f["react"]["per_hour"] = 2; a3.pace = F.Pace(); run(a3, E("лол", men=True, sender=12)); ck("react rate", len(calls_) == 2)
a3.f["react"]["per_hour"] = 10; panic.trigger("тест"); a3.pace = F.Pace(); run(a3, E("ахах", men=True, sender=13)); ck("react panic", len(calls_) == 2); panic.clear()
# --- договорённости
a4 = make(confirm_mode=True); a4.f["control"]["saved"] = True; sent.clear()
a4.pace = F.Pace(); run(a4, E("встретимся в субботу в 18 у тц", men=False))
ck("agree off by default", not [x for x in sent if x[0] == "me" and "договорённость" in x[1]])
a4.f["agree"]["on"] = True; a4.pace = F.Pace(); run(a4, E("встретимся в субботу в 18 у тц", sender=8))
sug = [x[1] for x in sent if x[0] == "me" and "договорённость" in x[1]]
ck("agree suggests to me only", len(sug) == 1 and "/remind" in sug[0] and not [x for x in sent if x[0] == -5 and "напомин" in str(x[1])])
rem = re.search(r"/remind (.+)", sug[0])[1]; ck("suggestion parses", O.when(rem, time.time())[0] == time.mktime(time.localtime(O.when(rem, time.time())[0])))
a4.pace = F.Pace(); run(a4, E("го в субботу в 19", sender=9)); ck("agree throttled", len([x for x in sent if x[0] == "me" and "договорённость" in x[1]]) == 1)
# --- слежение боту
a5 = make(); said = []
async def say(t): said.append(t)
a5.control._say = say; a5.control.bot_on = lambda: True
a5.f["watch"].update(on=True, words="сервер"); a5.pace = F.Pace(); run(a5, E("сервер упал", sender=7)); ck("watch bot off by default", not said)
a5.f["watch"]["bot"] = True; a5._watched.clear(); a5.pace = F.Pace(); run(a5, E("сервер опять упал", sender=8, chat=-6))
ck("watch to bot", len(said) == 1 and said[0].startswith(K.MARK + "👁") and "сервер" in said[0])
# --- статистика
st = a._stats_text(); ck("stats", "За 7 дней" in st and "сэкономлено примерно" in st)
# --- совместимость: старые настройки без новых полей
old = {k: v for k, v in F.DEFAULTS.items() if k not in ("game", "react", "agree", "templates")}
m = F.merge_defaults(old, F.DEFAULTS); ck("old settings ok", m["game"]["on"] is False and m["templates"] == {} and m["watch"]["bot"] is False)
ck("todo file only mine", all(set(i) >= {"id", "kind", "text", "at"} for i in a.todo.items))
# вызов по имени без вопроса: не молчать
a6 = make(confirm_mode=False); a6.f["call"].update(agent="Kesha", aliases="Кеша, кеша"); a6.generate = lambda *x, **k: ""; sent.clear()
a6.pace = F.Pace(); run(a6, E("кеша", chat=7, sender=7)); ck("bare name answered", [x for x in sent if x[0] == 7] and sent[-1][1] in ("тут", "да?", "слушаю", "на связи, что нужно?"))
sent.clear(); a6.pace = F.Pace(); run(a6, E("как дела", chat=8, sender=8)); ck("no name still silent", not [x for x in sent if x[0] == 8])
# второй аккаунт владельца
a7 = make(confirm_mode=True); a7.f["control"]["owners"] = [555]; sent.clear(); a7._rate = R.Rate(99, 60)
run(a7, E("/status", chat=555, sender=555)); ck("second owner cmd", sent and sent[-1][0] == 555 and "Версия" in sent[-1][1])
run(a7, E("/on сам", chat=555, sender=555)); ck("second owner no auto", "не включается" in sent[-1][1])
sent.clear(); run(a7, E("/status", chat=556, sender=556)); ck("stranger cmd ignored", not [x for x in sent if "Версия" in str(x)])
sent.clear(); run(a7, E("/off", chat=555, sender=555, fwd=object())); ck("second owner forwarded ignored", not [x for x in sent if x[0] == 555 and "выключ" in str(x)])
ck("second owner trusted", a7.is_second_owner(555) and not a7.is_second_owner(556))
done()
