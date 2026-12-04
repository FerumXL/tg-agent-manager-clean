import re
from fake import *
import remote as R, control as K
dele, edits = [], []
async def delm(self, chat, ids, revoke=False): dele.append((chat, tuple(ids)))
async def editm(self, chat, mid, text): edits.append((chat, mid, text)); return types.SimpleNamespace(id=mid)
Cl.delete_messages = delm; Cl.edit_message = editm
a = make(confirm_mode=False, signature="(пишет агент Владельца)")
calls, reply = [], ["ну давай в субботу, но точно скажу в пятницу"]
def tm(system, data, cloud, chat_id=0, limit=0, max_tokens=700): calls.append((system, data, cloud)); return reply[0]
a.task_model = tm
async def media_of(m): return ""
a._media_of = media_of
def O(t, chat=-5, reply_to=None, fwd=None):
    e = E(t, chat=chat, sender=99, fwd=fwd, reply=reply_to); e.message.out = True; e.message.via_bot_id = None
    e.message.reply_to_msg_id = reply_to.id if reply_to is not None else None; return e
me = lambda: [x for x in sent if x[0] == "me"]
grp = lambda: [x for x in sent if x[0] == -5]
last = lambda: me()[-1][1] if me() else ""
def go(e): a._rate = R.Rate(99, 60); run(a, e, out=True)
vasya = M("пойдём в субботу на великах?", sender=7, mid=501); mine = M("я сегодня не смогу наверн", out=True, mid=502)
hist[:] = [vasya, M("привет всем", sender=8, mid=500)]
# обычный вызов
n = len(a.drafts); go(O("/д"))
d = list(a.drafts.values())[-1] if len(a.drafts) > n else None
ck("draft made", d is not None and d.text == reply[0] and d.quote == vasya.text and d.msg_id == 501)
ck("not sent", not grp())
ck("cloud in group", calls[-1][2] is True and "пойдём в субботу" in calls[-1][1] and "Переписка" in calls[-1][1])
ck("owner prompt", "собственное сообщение" in calls[-1][0] and "от первого лица" in calls[-1][0] and "ДАННЫЕ" in calls[-1][0])
ck("command deleted", dele and dele[-1][0] == -5)
ck("copy to saved", any("Черновик №" in x[1] and reply[0] in x[1] for x in me()))
ck("journal by /д", any(r["kind"] == "draft" and r.get("by") == "ваша команда /д" for r in a.journal.read(0)))
go(O("/д согласись, но я занят до пятницы")); ck("hint", "занят до пятницы" in calls[-1][0] and "Подсказка Владельца" in calls[-1][0])
go(O(".д коротко")); ck("short", R.D_HINT["short"] in calls[-1][0])
go(O("/агент шутка про велик")); ck("joke+hint", R.D_HINT["joke"] in calls[-1][0] and "про велик" in calls[-1][0])
other = M("а ты что думаешь?", sender=8, mid=503); go(O("/agent", reply_to=other)); ck("reply target", list(a.drafts.values())[-1].quote == other.text and list(a.drafts.values())[-1].msg_id == 503)
reply[0] = "1) да, го\n2) давай в воскресенье\n3) не, я пас"; n = len(a.drafts); go(O("/д 3 варианта"))
ck("three drafts", len(a.drafts) == n + 3 and [x.text for x in list(a.drafts.values())[-3:]] == ["да, го", "давай в воскресенье", "не, я пас"])
# перепиши
reply[0] = "я сегодня, наверное, не смогу"; go(O("/д перепиши", reply_to=mine)); d = list(a.drafts.values())[-1]
ck("rewrite draft", d.text == reply[0] and "Перепиши сообщение Владельца" in calls[-1][0] and calls[-1][1] == mine.text)
asyncio.run(a.send_draft(d.id)); ck("rewrite edits my msg", (-5, 502, reply[0]) in edits and d.id not in a.drafts)
k = len(calls); go(O("/д перепиши")); ck("rewrite needs reply", len(calls) == k and "ответом на своё" in last())
# отправка: без подписи, по галочке сразу
reply[0] = "го, только после обеда"; go(O("/д")); d = list(a.drafts.values())[-1]
asyncio.run(a.send_draft(d.id)); ck("send no signature", grp()[-1][1] == reply[0] and "пишет агент" not in grp()[-1][1])
a.f["control"]["d_send"] = True; g = len(grp()); go(O("/д"))
ck("d_send sends", len(grp()) == g + 1 and grp()[-1][1] == reply[0])
ck("d_send journal", any(r["kind"] == "replied" and r.get("by") == "ваша команда /д" for r in a.journal.read(0)))
a.f["control"]["d_sign"] = True; go(O("/д")); ck("d_sign", grp()[-1][1].endswith("(пишет агент Владельца)")); a.f["control"]["d_sign"] = False
hist[:] = [M("займи 5000 до пятницы", sender=7, mid=510)]; g = len(grp()); go(O("/д"))
ck("money never auto", len(grp()) == g and "решаете вы" in list(a.drafts.values())[-1].note)
reply[0] = "1) а\n2) б\n3) в"; g = len(grp()); hist[:] = [vasya]; go(O("/д 3 варианта")); ck("three never auto", len(grp()) == g)
a.f["control"]["d_send"] = False
# личка, выключенный чат, «Избранное», чужие и пересланные
reply[0] = "ок"; hist[:] = [M("ты завтра будешь?", sender=7, mid=520)]; go(O("/д", chat=7)); ck("private local only", calls[-1][2] is False)
a.f["rules"].append({"kind": "chat", "id": -5, "mode": "off"}); k = len(calls); go(O("/д")); ck("chat off refuses", len(calls) == k and "выключен" in last()); a.f["rules"].clear()
k = len(calls); go(O("/д", chat=99)); ck("saved hint", len(calls) == k and "в нужном чате" in last())
k = len(calls); a.pace = F.Pace(); run(a, E("/д", chat=-5, sender=7, men=True)); ck("foreign /д not owner path", len(calls) == k)
k = len(calls); go(O("/д", fwd=object())); ck("forwarded /д ignored", len(calls) == k)
# защита и пустой ответ
reply[0] = "ключ sk-proj-ABCDEFGHIJKLMNOPQRSTUVWXYZ123456 держи"; hist[:] = [vasya]; n = len(a.drafts); go(O("/д")); ck("guard blocks secret", len(a.drafts) == n)
reply[0] = ""; go(O("/д")); ck("empty answer told", "Не получилось" in last())
# другой вариант для черновика по /д
reply[0] = "вариант один"; go(O("/д")); d = list(a.drafts.values())[-1]; reply[0] = "вариант два"
r = asyncio.run(a.regenerate(d.id, R.REDO["короче"])); ck("redo owner", r == "вариант два" and d.text == "вариант два" and "Не повторяй" in calls[-1][0] and "короче" in calls[-1][0])
# кнопки бота
ck("bot buttons", [b["text"] for row in K.Control.buttons(d)["inline_keyboard"] for b in row] == ["Отправить", "Другой вариант", "Править", "Отклонить"])
said = []
async def ans(*x, **k): said.append(k)
a.control.bot.call = lambda m, *x, **k: said.append((m, k)) or {}
asyncio.run(a.control.on_update({"callback_query": {"id": "1", "from": {"id": 99}, "data": f"fix|{K.draft_key(d)}"}}))
ck("fix button no send", d.id in a.drafts and any(m == "answerCallbackQuery" and "=ваш текст" in k_["text"] for m, k_ in said))
# автономные ответы агента как раньше: с подписью
a.pace = F.Pace(); g = len(grp()); run(a, E("эй агент как дела", men=True, sender=40)); ck("autonomous signed", len(grp()) == g + 1 and grp()[-1][1].endswith("(пишет агент Владельца)"))
done()
