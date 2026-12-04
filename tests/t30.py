import re, tempfile, pathlib
from fake import *
import twin as T, rehearse, remote as R
cp = json.load(open(os.path.join(sys.argv[1], "tests", "twin_sample.json"), encoding="utf-8"))
mine = [x["me"] for x in cp]
tmp = pathlib.Path(tempfile.mkdtemp())
c = T.Corpus(tmp / "t.json")
ck("add", c.add([{"me": x["me"], "ctx": x["q"]} for x in cp], "test") == 60 and c.add([{"me": mine[0]}, {"me": "/status"}, {"me": ".д ок"}, {"me": " "}], "x") == 0)
p = T.profile(c.texts(), c.items)
ck("profile", p["n"] == 60 and p["lower"] > 0.9 and p["end_dot"] < 0.05 and p["emoji"] == 0 and p["len_med"] < 30 and "го" in p["yes"])
ck("describe", "С маленькой буквы: 100%" in T.describe(p) and "Любимые слова" in T.describe(p) and T.describe({"n": 0}).startswith("Профиль пуст"))
ck("prompt hint", T.prompt_hint(p).startswith("Манера Владельца") and "без точки" in T.prompt_hint(p) and T.prompt_hint({"n": 0}) == "")
ck("scrub", T.scrub("Привет, Миша, кинь на +7 999 123-45-67 или @vasya_pupkin https://t.me/x mail@x.ru 1234567") ==
   "Привет, [имя], кинь на [номер] или @ник [ссылка] [почта] [номер]")
ck("similar relevant", "скинь лог, гляну" in c.similar("мод опять крашится", 4) and len(c.similar("абв", 4)) == 4)
ck("examples scrubbed", all(x.startswith("- ") for x in c.examples("сервер лагает", 3).splitlines()))
# постобработка
P = lambda t, s=60: T.post(t, p, s)   # noqa: E731
ck("stamps", P("Конечно! Скинь лог, я посмотрю.") == "скинь лог, я посмотрю" and P("Рад помочь! Ставь sodium.") == "ставь sodium")
ck("filler", P("Хороший вопрос! Ставь sodium.") == "ставь sodium")
ck("markdown", P("## Совет\n- поставь sodium\n- выключи шейдеры") == "совет, поставь sodium, выключи шейдеры")
ck("emoji", P("Да, буду 😊") == "да, буду")
long = "Это довольно сложный вопрос. Во-первых, нужно понять, какая версия Java установлена. Во-вторых, проверь конфиг. В-третьих, посмотри логи и пришли их мне, тогда разберёмся подробнее."
ck("long keeps content", P(long).startswith("во-первых, нужно понять") and "конфиг" in P(long) and len(P(long)) < len(long))
ck("strength 0", P("Конечно! Да, буду.", 0) == "Да, буду." and P("ЗАГЛУШКА текст.") .startswith("ЗАГЛУШКА"))
ck("empty profile", T.post("Конечно! Да.", {"n": 0}) == "Да.")
# метрика
train, held = T.split(c.items, 0.2)
pt = T.profile([i["me"] for i in train])
ai = ["Конечно! Я с радостью помогу тебе с этим вопросом.", "Да, я обязательно приду на день рождения, спасибо за приглашение!",
      "Отличный вопрос! Рекомендую установить мод Sodium."]
s_real, s_ai, s_post = T.similarity([i["me"] for i in held], pt), T.similarity(ai, pt), T.similarity([T.post(x, pt, 80) for x in ai], pt)
ck("metric real > ai", s_real > 80 and s_ai < 60 and s_post > s_ai)
print("метрика: отложенные мои", s_real, "ответы в стиле ИИ", s_ai, "те же после подгонки", s_post)
ck("diff hint", "длиннее" in T.diff_hint(mine[:10], ai) and T.diff_hint(mine[:10], mine[10:20]) == "заметных отличий нет")
b = T.Blind(c, seed=1); x, y = b.pair("q", "мой", "кеша"); ok = b.answer(x == "мой"); ck("blind", ok and c.blind == {"right": 1, "total": 1} and "1 из 1" in b.score())
# экспорт: только мои сообщения
exp = {"personal_information": {"user_id": 99}, "chats": {"list": [{"id": 5, "type": "private_group", "name": "Г", "messages": [
    {"type": "message", "id": 1, "date": "2026-12-01T10:00:00", "from_id": "user7", "from": "Вася", "text": "ЧУЖОЙ СЕКРЕТ 777 пароль"},
    {"type": "message", "id": 2, "date": "2026-12-01T10:02:00", "from_id": "user99", "from": "Я", "text": "го, щас"},
    {"type": "message", "id": 3, "date": "2026-12-01T10:03:00", "from_id": "user99", "from": "Я", "text": ["см ", {"type": "link", "text": "тут"}]},
    {"type": "message", "id": 4, "date": "2026-12-01T10:04:00", "from_id": "user99", "from": "Я", "forwarded_from": "X", "text": "пересланное чужое"}]}]}}
ep = tmp / "result.json"; ep.write_text(json.dumps(exp, ensure_ascii=False), encoding="utf-8")
chats = rehearse.load(str(ep)); me_id = T.export_me(str(ep)); items = T.from_export(chats, me_id)
ck("export me id", me_id == 99 and [p_[0] for p_ in T.export_people(chats)][:1] in ([7], [99]))
ck("export only mine", [i["me"] for i in items] == ["го, щас", "см тут"] and items[0]["dt"] == 120 and items[1]["dt"] is None)
c2 = T.Corpus(tmp / "t2.json"); c2.add(items, "export"); raw = (tmp / "t2.json").read_text(encoding="utf-8")
ck("no foreign text stored", "ЧУЖОЙ" not in raw and "777" not in raw and "пересланное" not in raw and "Вася" not in raw)
ck("from learn", [x["me"] for x in T.from_learn([{"kind": "edit", "now": "мой", "was": "его", "chat": -5}, {"kind": "accept", "was": "ок", "chat": 7},
                                                {"kind": "reject", "was": "нет"}])] == ["мой", "ок"])
c.reset("manual"); c.manual["len_p90"] = 10; ck("manual merge", T.merged(T.profile(c.texts()), c.manual)["len_p90"] == 10)
c.reset("all"); ck("reset", not c.items and not c.manual)
# агент
a = make(confirm_mode=False)
a.twin = T.Corpus(tmp / "agent.json"); a.twin.add([{"me": x["me"], "ctx": x["q"]} for x in cp], "test")
ctx_seen = []
def fake(last, user, avoid=None, seen=None, chat=False, ctx=None):
    ctx_seen.append(dict(ctx or {})); return "Конечно! Да, буду в субботу."
a.generate = fake
a.pace = F.Pace(); run(a, E("ты будешь в субботу?", men=True)); ck("twin off: no change", "twin" not in ctx_seen[-1] and [x for x in sent if x[0] == -5][-1][1] == "Конечно! Да, буду в субботу.")
pp0 = F.prompt_parts(a.f, {"tone": ""})
a.f["twin"].update(on=True); a.pace = F.Pace(); run(a, E("ты придёшь завтра?", men=True, sender=8))
ck("twin on: hint", "Манера Владельца" in ctx_seen[-1].get("twin", "") and "похожим" not in ctx_seen[-1]["twin"])
ck("twin post applied", [x for x in sent if x[0] == -5][-1][1] == "да, буду в субботу")
a.f["twin"]["examples"] = True; a.pace = F.Pace(); run(a, E("мод крашится, что делать", men=True, sender=9))
ck("examples in", "скинь лог, гляну" in ctx_seen[-1]["twin"])
a.f["twin"]["chats"]["-5"] = False; a.pace = F.Pace(); run(a, E("сервер лагает", men=True, sender=10))
ck("examples off per chat", "похожим" not in ctx_seen[-1]["twin"] and "Манера" in ctx_seen[-1]["twin"]); a.f["twin"]["chats"].clear()
pp = F.prompt_parts(a.f, {"twin": "Манера Владельца: коротко."}); ck("prompt parts", "Стиль:\nМанера Владельца" in pp["extra"] and pp["guard"])
ck("neutral prompt unchanged", F.prompt_parts(a.f, {"tone": ""}) == pp0)
a.f["twin"]["post"] = False; a.pace = F.Pace(); run(a, E("а ты?", men=True, sender=11)); ck("post off", [x for x in sent if x[0] == -5][-1][1] == "Конечно! Да, буду в субботу.")
a.f["twin"].update(on=False, post=True, examples=False)
ck("urgent untouched", a.twin_post("СРОЧНО", -5) == "СРОЧНО")
# /д с двойником
calls = []
a.task_model = lambda system, data, cloud, *x, **k: calls.append(system) or "Конечно! Го в субботу."
async def delm(self, chat, ids, revoke=False): pass
Cl.delete_messages = delm
hist[:] = [M("го в субботу?", sender=7, mid=900)]
e = E("/д", chat=-5, sender=99); e.message.out = True; e.message.via_bot_id = None; e.message.reply_to_msg_id = None
a.f["twin"].update(on=True, examples=True); a._rate = R.Rate(99, 60); run(a, e, out=True)
ck("/д uses twin", "Манера Владельца" in calls[-1] and list(a.drafts.values())[-1].text == "го в субботу")
# последние сообщения: только мои, без ответов агента и команд
class D: pass
def MM(t, mid, fwd=None, ts=None):
    m = M(t, out=True, mid=mid); m.fwd_from = fwd; m.date = types.SimpleNamespace(timestamp=lambda: ts or time.time()); return m
seen_kw = []
def it(cid, **k):
    seen_kw.append(k)
    async def g():
        for m in [MM("мой текст", 1), MM("/status", 2), MM("ответ агента", 3), MM("пересл", 4, fwd=object()), MM("старое", 5, ts=time.time() - 40 * 86400)]: yield m
    return g()
a.client.iter_messages = it; a._sent_ids[(-5, 3)] = None
async def conn(): return True
a.connect = conn
got = asyncio.run(a.twin_recent([-5], 30))
ck("recent only mine", [x["me"] for x in got] == ["мой текст"] and seen_kw[-1].get("from_user") == "me")
# защита видит текст модели до подгонки стиля
a.f["twin"].update(on=True, post=True); old_post = T.post; T.post = lambda text, p, s: "безобидный текст"
fake_key = "sk-proj-" + "ABCDEFGHIJKLMNOPQRSTUVWXYZ123456"
out = a.twin_post("держи ключ " + fake_key, -5)
ck("guard sees raw", out == "безобидный текст" and a.guard_check(out, {}, "дай", 7, -5) != "" and a.guard_check("другой безобидный", {}, "дай", 7, -5) == "")
T.post = old_post; a.f["twin"].update(on=False)
done()
