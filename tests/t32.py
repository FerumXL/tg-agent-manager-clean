"""3.0, этапы 1, 2, 4, 5: обратная связь на команды, команды обычным языком, /ping, второй аккаунт, чужие команды,
защита для владельца, /nocloud, ночь, серия подряд, двойные ответы, /good /bad /fix, сигналы. Всё на подставных данных."""
import re
from fake import *
import remote as R, panic, control as K, guard, learn
dele, calls_ = [], []
async def delm(self, chat, ids, revoke=False): dele.append((chat, tuple(ids)))
async def call_(self, req): calls_.append(req); return None
Cl.delete_messages = delm
Cl.__call__ = call_
N = ["kesha", "кеша"]
# --- разбор фраз: только целая фраза после имени
ck("nat stop", R.natural("Кеша стоп", N) == ("stop", ""))
ck("nat mute", R.natural("кеша, замолчи", N) == ("mute", "") and R.natural("Кеша! выключись!", N) == ("mute", ""))
ck("nat pause", R.natural("кеша помолчи 10 минут", N) == ("pause", "10м") and R.natural("кеша помолчи на 2 часа пж", N) == ("pause", "2ч"))
ck("nat on", R.natural("Кеша включись", N) == ("unmute", ""))
ck("nat status", R.natural("кеша статус", N) == ("ping", "") and R.natural("кеша ты тут?", N) == ("ping", ""))
ck("nat chat", R.natural("кеша, в этом чате молчи", N) == ("chat_off", "") and R.natural("кеша в этом чате отвечай", N) == ("chat_on", ""))
ck("nat ambiguous", all(R.natural(t, N) is None for t in ("кеша замолчи и скажи всем", "кеша стоп это", "кеша как дела",
                                                          "привет кеша стоп", "кешастоп", "замолчи", "кеша спишь?", "кеша выключи режим")))
ck("new aliases", [R.parse(x) for x in ("/ping", "/пинг", "/good", "/bad грубо", "/fix так", "/nocloud", "/rule ok 1")] ==
   [("ping", ""), ("ping", ""), ("good", ""), ("bad", "грубо"), ("fix", "так"), ("nocloud", ""), ("rule", "ok 1")])
ck("defaults safe", F.DEFAULTS["control"]["feedback"] == "here" and F.DEFAULTS["control"]["second_d"] == "chat" and not F.DEFAULTS["night"]["on"]
   and F.DEFAULTS["nocloud"] == [] and F.DEFAULTS["fb"]["rules"] == [] and not F.DEFAULTS["cloud_dm"])

a = make(confirm_mode=False); a.f["call"].update(agent="Kesha", aliases="Кеша, кеша"); a.f["control"]["feedback_sec"] = 3
a.f["control"]["owners"] = [555]
def OUT(t, chat=-5, fwd=None, reply=None):
    e = E(t, chat=chat, sender=99, fwd=fwd, reply=reply); e.message.out = True; e.message.via_bot_id = None
    e.message.reply_to_msg_id = getattr(reply, "id", None); return e
def cmd(t, chat=-5, **k): a._rate = R.Rate(99, 60); run(a, OUT(t, chat, **k), out=True)
me = lambda: [x for x in sent if x[0] == "me"]                   # noqa: E731
grp = lambda c=-5: [x for x in sent if x[0] == c]                # noqa: E731
# --- моя команда в группе: коротко в чат, само удаляется, строка команды удалена
sent.clear(); dele.clear(); cmd("/status")
flash = grp()
ck("feedback in chat", len(flash) == 1 and flash[0][1].startswith(K.MARK) and "(подробно в «Избранном»)" in flash[0][1])
ck("details to saved", me() and "Версия" in me()[-1][1])
ck("cmd line deleted", any(d[0] == -5 for d in dele))
ck("flash auto-deleted", len([d for d in dele if d[0] == -5]) == 2)
ck("own deletions not bad signal", not [i for i in a.learn.items if i["kind"] == "deleted"])
sent.clear(); cmd("/ver"); ck("short answer: only chat", len(grp()) == 1 and "3.0" in grp()[0][1] and not me())
a.f["control"]["feedback"] = "saved"; sent.clear(); cmd("/ver"); ck("feedback saved", not grp() and me()); a.f["control"]["feedback"] = "here"
sent.clear(); cmd("/ver", chat=99); ck("from saved: answer in saved", me() and not grp())
a.f["control"]["delete_cmd"] = False; calls_.clear(); sent.clear(); cmd("/ver")
ck("reaction when line kept", calls_ and type(calls_[-1]).__name__ == "SendReactionRequest"); a.f["control"]["delete_cmd"] = True
sent.clear(); cmd("/ok 777"); ck("error marked", grp() and "❌" in grp()[0][1])
# --- /ping работает всегда, даже когда молчу
a.f["schedule"]["mute_until"] = time.time() + 3600; sent.clear(); cmd("/ping")
ck("ping", grp() and "жив" in grp()[0][1] and c.__version__ in grp()[0][1] and "молчу везде" in grp()[0][1] and "задержка" in grp()[0][1])
a.f["schedule"]["mute_until"] = 0
# --- пауза «вы сами пишете» не мешает командам
cmd("просто моё сообщение"); sent.clear(); cmd("/ping"); ck("cmd after my own message", grp())
# --- обычным языком от меня
calls_.clear(); cmd("Кеша, замолчи"); ck("me: mute", a.f["schedule"]["mute_until"] > time.time() + 86400 and calls_)
cmd("кеша включись"); ck("me: unmute", a.f["schedule"]["mute_until"] == 0)
cmd("кеша помолчи 10 минут"); m_ = a.f["schedule"]["mute_until"] - time.time(); ck("me: pause 10m", 500 < m_ < 700); cmd("кеша включись")
cmd("кеша, в этом чате молчи"); ck("me: chat off", a.f["schedule"]["chat_mute"].get("-5", 0) > time.time() + 86400)
cmd("кеша в этом чате отвечай"); ck("me: chat on", "-5" not in a.f["schedule"]["chat_mute"])
ck("modes untouched", a.s.confirm_mode is False and a.running)
cmd("кеша замолчи", fwd=object()); ck("forwarded phrase ignored", a.f["schedule"]["mute_until"] == 0)
# «Кеша стоп» отменяет уже начатый ответ в этом чате
async def stop_case():
    real = asyncio.sleep
    started = asyncio.Event()
    async def slow(): started.set(); await real(5)
    t = asyncio.ensure_future(slow()); a.pending[(-5, 7)] = t
    await started.wait()
    a._rate = R.Rate(99, 60); await a._on_outgoing(OUT("кеша стоп"))
    await real(0.01)
    return t.cancelled()
ck("stop cancels pending", asyncio.run(stop_case()) and a.f["schedule"]["chat_mute"].get("-5", 0) > time.time())
cmd("кеша в этом чате отвечай")
# --- обычным языком: второй аккаунт и чужие
sent.clear(); run(a, E("кеша, замолчи", chat=-5, sender=555)); ck("magnum: mute", a.f["schedule"]["mute_until"] > time.time())
run(a, E("кеша включись", chat=555, sender=555)); ck("magnum: unmute in dm", a.f["schedule"]["mute_until"] == 0)
gen.clear(); sent.clear(); a.pace = F.Pace(); run(a, E("кеша, замолчи", chat=-5, sender=8, men=True))
ck("stranger phrase not executed", a.f["schedule"]["mute_until"] == 0 and gen)
# чужой /д и чужие команды: ни выполнения, ни ответа, ни вызова по имени
for t in ("/д", "/off", "/д шутка", "/ping", "/good"):
    gen.clear(); sent.clear(); a.pace = F.Pace(); run(a, E(t, chat=8, sender=8)); ck(f"stranger {t} silent", not gen and not sent)
gen.clear(); a.pace = F.Pace(); run(a, E("/Kesha как дела", chat=-5, sender=8)); ck("public /Kesha still works", gen)
# --- /д от меня: без «владелец», одна запись в журнале, подпись
a.f["control"]["d_send"] = True; a.f["control"]["d_sign"] = True; a.s.signature = "(пишет агент Владельца)"
a.task_model = lambda system, data, cloud, *x, **k: "ну давай, владелец, ты же сам предлагал сыграть вечером."
hist[:] = [M("все замёрзли", sender=7, mid=901)]; sent.clear(); n0 = len(a.journal.read())
cmd("/д")
out = [x for x in grp()]
ck("/д sent at once", out and "владелец" not in out[-1][1].replace("(пишет агент Владельца)", "").lower() and out[-1][1].startswith("ну давай, ты же сам"))
ck("/д signed", out and out[-1][1].endswith("(пишет агент Владельца)"))
ck("/д one journal record", sum(1 for r in a.journal.read()[n0:] if r["kind"] == "replied") == 1)
a.task_model = lambda system, data, cloud, *x, **k: "скажи владельцу, что я буду"
sent.clear(); hist[:] = [M("передай", sender=7, mid=902)]; cmd("/д"); ck("/д keeps «владельцу»", grp() and "владельцу" in grp()[-1][1])
# /д со второго аккаунта: куда
a.task_model = lambda system, data, cloud, *x, **k: "го в 8"
for dest, check in (("chat", lambda: grp() and not grp(555)), ("dm", lambda: not grp() and grp(555) and "го в 8" in grp(555)[-1][1]),
                    ("saved", lambda: not grp() and not grp(555))):
    a.f["control"]["second_d"] = dest; sent.clear(); a._rate = R.Rate(99, 60); hist[:] = [M("когда?", sender=7, mid=903)]
    run(a, E("/д", chat=-5, sender=555)); ck(f"magnum /д -> {dest}", check())
a.f["control"]["second_d"] = "chat"
# --- защита: владельцу «это Владелец пишет» можно, «я Владелец» и «я человек» нельзя; посторонним нельзя ничего
ck("guard owner ok", a.guard_check("это владелец со второго акка, всё норм", {}, "кто это?", 555, 555) == "")
ck("guard owner still blocks lies", a.guard_check("я владелец", {}, "кто ты?", 555, 555) and a.guard_check("я живой человек", {}, "ты бот?", 555, 555))
ck("guard stranger blocks", a.guard_check("это владелец со второго акка", {}, "кто это?", 8, 8))
# --- двойной ответ на одно сообщение не уходит
sent.clear(); a.pace = F.Pace(); a._last_said.clear()
e1 = E("ты где?", chat=-5, sender=8, men=True); run(a, e1); a.pace = F.Pace(); a._last_said.clear(); run(a, e1)
ck("no double reply", len(grp()) == 1)
# --- /nocloud
cmd("/nocloud"); ck("nocloud on", a.nocloud(-5))
gen.clear(); a.pace = F.Pace(); run(a, E("как дела?", chat=-5, sender=9, men=True)); ck("nocloud: not to cloud", gen and gen[-1][2] is False)
sent.clear(); cmd("/nocloud", chat=99); ck("nocloud list in saved", me() and "Никогда в облако" in me()[-1][1])
cmd("/nocloud"); ck("nocloud off", not a.nocloud(-5))
gen.clear(); a.pace = F.Pace(); run(a, E("а сейчас?", chat=-5, sender=10, men=True)); ck("cloud back", gen and gen[-1][2] is True)
rows = a.journal.read(); ck("journal marks cloud, no text of cloud", any(r.get("cloud") for r in rows if r["kind"] == "replied"))
ck("journal has latency", any(isinstance(r.get("lat"), (int, float)) for r in rows if r["kind"] == "replied") and not any("t0" in r for r in rows))
# --- ночь: посторонним черновик
a.f["night"].update(on=True, **{"from": "00:00", "to": "23:59"}); a.drafts.clear(); sent.clear(); a.pace = F.Pace()
run(a, E("ты спишь?", chat=-5, sender=11, men=True)); ck("night: draft", a.drafts and not grp())
sent.clear(); a.pace = F.Pace(); run(a, E("ты тут?", chat=555, sender=555)); ck("night: owner still answered", grp(555))
a.f["night"]["on"] = False; a.f["night"]["chats"] = ["-7"]; a.f["night"]["on"] = True; a.drafts.clear(); sent.clear(); a.pace = F.Pace()
a.f["night"].update(**{"from": "03:00", "to": "03:01"})
run(a, E("эй", chat=-7, sender=12, men=True)); ck("quiet chat: draft", a.drafts and not grp(-7)); a.f["night"]["on"] = False
# --- серия подряд в одном чате: автопауза и уведомление мне
a.f["streak"].update(n=4, min=3, pause_min=15); sent.clear()
for i in range(5):
    a.pace = F.Pace(); a._last_said.clear(); run(a, E(f"бот {i}", chat=-9, sender=20 + i, men=True))
ck("streak pause", a.f["schedule"]["chat_mute"].get("-9", 0) > time.time() and len(grp(-9)) == 4)
ck("streak told me", any("похоже на петлю" in x[1] for x in me()))
# --- оценки и сигналы
sent.clear(); a.pace = F.Pace(); a._last_said.clear(); run(a, E("как погода?", chat=-11, sender=30, men=True))
mid = [k for k in a._agent_msgs if k[0] == -11][-1][1]
target = M("ок ответ", out=True, mid=mid)
a.learn = learn.Learn(F.APP_DIR / "edits_t.json")
cmd("/good", chat=-11, reply=target); ck("/good", a.learn.items and a.learn.items[-1]["kind"] == "accept")
cmd("/fix солнечно, +5", chat=-11, reply=target); ck("/fix", a.learn.items[-1]["kind"] == "edit" and a.learn.items[-1]["now"] == "солнечно, +5")
for i in range(3):
    cmd("/bad слишком официально", chat=-11, reply=target)
ck("/bad", sum(1 for x in a.learn.items if x["kind"] == "reject") == 3)
ck("rule suggested once", a.f["fb"]["pending"] == ["слишком официально"])
sent.clear(); cmd("/rule", chat=99); ck("rule list", "слишком официально" in me()[-1][1])
cmd("/rule ok 1", chat=99); ck("rule accepted into prompt", "Не делай так: слишком официально." in a.f["prompt"]["extra"] and not a.f["fb"]["pending"])
sent.clear(); cmd("/good", chat=-11); ck("/good needs reply", "ответом" in (grp(-11) + me())[-1][1])
stranger_msg = M("чужое", sender=8, mid=4242); sent.clear(); cmd("/good", chat=-11, reply=stranger_msg)
ck("/good only for agent", "только для ответов агента" in (grp(-11) + me())[-1][1])
asyncio.run(a.on_deleted(types.SimpleNamespace(deleted_ids=[mid], chat_id=None)))
ck("deleted signal", a.learn.items[-1]["kind"] == "deleted")
sent.clear(); a.pace = F.Pace(); a._last_said.clear(); run(a, E("а завтра?", chat=-12, sender=31, men=True))
cmd("не, завтра дождь", chat=-12); ck("owner after signal", a.learn.items[-1]["kind"] == "after" and a.learn.items[-1]["now"] == "не, завтра дождь")
ck("bad answers avoided next time", "ок ответ" in a.learn.rejected("как погода сегодня?"))
# --- недельный отчёт: только числа
rep = a.week_report(); ck("week report", "Неделя агента" in rep and "как погода" not in rep and "солнечно" not in rep)
a.f["report"].update(weekly=True, day=time.localtime().tm_wday, time="00:00", last=""); sent.clear()
asyncio.run(a.report_tick()); asyncio.run(a.report_tick()); ck("weekly once", len([x for x in me() if "Неделя агента" in x[1]]) == 1)
# --- паника сильнее всего
panic.trigger("тест"); sent.clear(); a.pace = F.Pace(); run(a, E("ау", chat=-13, sender=40, men=True)); ck("panic: nothing sent", not grp(-13)); panic.clear()
done()
