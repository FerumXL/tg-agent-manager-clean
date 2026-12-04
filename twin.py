"""«Двойник» (этап C, 2.9.0): Агент пишет похоже на Владельца. Без Qt, Telegram и сети.

Корпус хранит ТОЛЬКО мои сообщения. Чужие тексты при чтении экспорта отбрасываются сразу: от них остаётся только
время до моего ответа (число) и вид чата. Образцы в облако уходят обезличенными и только там, где облако разрешено.
"""
from __future__ import annotations

import hashlib
import json
import math
import random
import re
import statistics
import time
from pathlib import Path

import features as F

FILE = F.APP_DIR / "twin.json"
MAX_ITEMS = 4000
_EMOJI = re.compile("[\U0001F300-\U0001FAFF☀-➿\U0001F000-\U0001F2FF]")
_WORD = re.compile(r"[a-zа-яё0-9]+", re.I)
STOP = set("и в во не на я ты он она мы вы они что как это то а но да же ли бы у к с со по за из от до для о об при так вот уже ещё еще "
           "там тут где когда кто мне меня тебя тебе его её ее их нас вас был была было будет есть нет или если".split())
SLANG = ("хз", "го", "кста", "норм", "щас", "чел", "имба", "кринж", "рил", "лол", "ахах", "пж", "спс", "ок", "оке", "збс", "изи", "жиза", "ваще", "чё", "че")
MAT = ("бля", "хуй", "хуе", "хуё", "пизд", "ебат", "ебан", "ёб", "сука", "нахуй", "похуй", "заеб", "пздц")
HELLO = ("привет", "здарова", "здаров", "ку", "хай", "прив", "здравствуй", "добрый", "салам", "йо", "hi", "hello")
BYE = ("пока", "давай", "бб", "до встречи", "спокойной", "увидимся", "bye")
YES = ("да", "ок", "оке", "го", "давай", "ага", "норм", "конечно", "угу", "+")
NO = ("нет", "не", "неа", "не могу", "пас", "не получится", "не выйдет")
STAMPS = (r"конечно[!,.]?\s*", r"разумеется[!,.]?\s*", r"(?:я )?с радостью помогу[!.]?\s*", r"рад(?:а)? помочь[!.]?\s*", r"с удовольствием[!,.]?\s*", r"отличный вопрос[!.]?\s*",
          r"обращайтесь[!.]?\s*", r"надеюсь,? (?:это|я) помо\w+[!.]?\s*", r"если (?:у тебя |у вас )?(?:будут|остались|возникнут) вопросы[^.!]*[.!]?\s*",
          r"хорошего (?:дня|вечера)[!.]?\s*", r"как (?:ии|искусственный интеллект|языковая модель)[^.!]*[.!]?\s*")


FILLER = re.compile(r"(?i)^(?:это )?(?:довольно |очень )?(?:хороший|интересный|сложный|отличный|непростой) вопрос[.!]?$|^давай(?:те)? разбер[её]мся[.!]?$|"
                    r"^вот что (?:я думаю|можно сделать)[.:!]?$")


def words(t: str) -> list[str]:
    return [w.lower().replace("ё", "е") for w in _WORD.findall(t or "")]


def stem(w: str) -> str:
    return w[:5]


def keys(text: str) -> list[str]:
    """Отпечатки корней чужого сообщения: по ним ищем похожие ситуации, а сам текст не хранится и не восстанавливается."""
    return sorted({hashlib.sha1(("tw:" + stem(w)).encode()).hexdigest()[:8] for w in words(text) if w not in STOP and len(w) > 2})[:40]


def scrub(t: str) -> str:
    """Обезличивание образца: ссылки, ники, почта, номера, имена с большой буквы не в начале фразы."""
    t = re.sub(r"https?://\S+|t\.me/\S+|www\.\S+", "[ссылка]", t or "")
    t = re.sub(r"\S+@\S+\.\w+", "[почта]", t)
    t = re.sub(r"@\w{3,}", "@ник", t)
    t = re.sub(r"\+?\d[\d\s()-]{6,}\d", "[номер]", t)
    t = re.sub(r"\b\d{5,}\b", "[номер]", t)
    t = re.sub(r"(?<=[^.!?\s]\s)[A-ZА-ЯЁ][a-zа-яё]{2,}", "[имя]", t)
    return " ".join(t.split())


# ---------------------------------------------------------------- корпус

class Corpus:
    def __init__(self, path: Path | None = None):
        self.path = path or FILE
        d = F.load_json(self.path, {})
        self.items: list[dict] = d.get("items", [])
        self.manual: dict = d.get("manual", {})          # мои правки профиля
        self.blind: dict = d.get("blind", {"right": 0, "total": 0})
        self.updated: float = d.get("updated", 0.0)
        self._idx = None

    def save(self):
        self.items = self.items[-MAX_ITEMS:]
        F.save_json(self.path, {"items": self.items, "manual": self.manual, "blind": self.blind, "updated": self.updated})
        self._idx = None

    def add(self, texts: list[dict], src: str) -> int:
        """texts: [{me, kind?, dt?, ts?, lang?}]. Повторы и пустое пропускаем."""
        have = {i["me"] for i in self.items}
        n = 0
        for x in texts:
            t = " ".join(str(x.get("me", "")).split())[:600]
            if len(t) < 2 or t in have or t.startswith(("/", ".д")):
                continue
            have.add(t)
            self.items.append({"me": t, "src": src, "kind": x.get("kind", ""), "dt": x.get("dt"), "ts": x.get("ts") or time.time(),
                               "k": x.get("k") or (keys(x["ctx"]) if x.get("ctx") else [])})
            n += 1
        if n:
            self.updated = time.time()
            self.save()
        return n

    def reset(self, what: str = "all"):
        if what in ("all", "items"):
            self.items = []
        if what in ("all", "manual"):
            self.manual = {}
        self.blind = {"right": 0, "total": 0}
        self.updated = time.time()
        self.save()

    def texts(self) -> list[str]:
        return [i["me"] for i in self.items]

    # ---------- подбор образцов (TF-IDF по моим ответам)
    def _index(self):
        if self._idx is None:
            docs = [[stem(w) for w in words(i["me"]) if w not in STOP] + ["#" + k for k in i.get("k", [])] * 2 for i in self.items]
            df: dict[str, int] = {}
            for d in docs:
                for w in set(d):
                    df[w] = df.get(w, 0) + 1
            n = len(docs) or 1
            idf = {w: math.log((n + 1) / (c + 0.5)) for w, c in df.items()}
            vecs = []
            for d in docs:
                v: dict[str, float] = {}
                for w in d:
                    v[w] = v.get(w, 0) + idf.get(w, 0)
                norm = math.sqrt(sum(x * x for x in v.values())) or 1
                vecs.append({w: x / norm for w, x in v.items()})
            self._idx = (idf, vecs)
        return self._idx

    def similar(self, text: str, k: int = 4, kind: str = "") -> list[str]:
        """k моих ответов, похожих по словам на ситуацию; не хватило похожих: добавляем короткие типичные."""
        if not self.items:
            return []
        idf, vecs = self._index()
        q: dict[str, float] = {}
        for w in [stem(w) for w in words(text) if w not in STOP] + ["#" + k for k in keys(text)]:
            q[w] = q.get(w, 0) + idf.get(w, 0)
        nq = math.sqrt(sum(x * x for x in q.values())) or 1
        sc = []
        for i, v in enumerate(vecs):
            s = sum(q[w] * v.get(w, 0) for w in q) / nq
            if kind and self.items[i].get("kind") == kind:
                s += 0.05
            sc.append((s, i))
        sc.sort(reverse=True)
        out = [self.items[i]["me"] for s, i in sc if s > 0.05][:k]
        if len(out) < k:
            rnd = random.Random(len(self.items))
            pool = [i["me"] for i in self.items if len(i["me"]) <= 80 and i["me"] not in out]
            rnd.shuffle(pool)
            out += pool[:k - len(out)]
        return out[:k]

    def examples(self, text: str, k: int = 4, kind: str = "", max_chars: int = 140) -> str:
        return "\n".join(f"- {scrub(x)[:max_chars]}" for x in self.similar(text, k, kind))


# ---------------------------------------------------------------- профиль

def profile(texts: list[str], items: list[dict] | None = None) -> dict:
    """Сводка манеры по моим сообщениям. Пустой корпус: пустой профиль."""
    t = [x for x in texts if x.strip()]
    if not t:
        return {"n": 0}
    lens = sorted(len(x) for x in t)
    ws = [words(x) for x in t]
    letters = [x for x in t if re.search(r"[a-zа-яё]", x, re.I)]
    first = [re.search(r"[a-zа-яё]", x, re.I)[0] for x in letters]
    allw = [w for x in ws for w in x]
    freq: dict[str, int] = {}
    for w in allw:
        if w not in STOP and len(w) > 2:
            freq[w] = freq.get(w, 0) + 1
    emo: dict[str, int] = {}
    for x in t:
        for e in _EMOJI.findall(x):
            emo[e] = emo.get(e, 0) + 1
    share = lambda f: round(sum(1 for x in t if f(x)) / len(t), 3)   # noqa: E731
    lw = lambda x: x.lower().replace("ё", "е")                       # noqa: E731
    starts = lambda x, ws_: any(re.match(rf"\W*{re.escape(w)}\b", lw(x)) for w in ws_)   # noqa: E731
    pick = lambda ws_: sorted({w: sum(1 for x in t if starts(x, (w,))) for w in ws_}.items(), key=lambda z: -z[1])   # noqa: E731
    p = {"n": len(t), "len_avg": round(sum(lens) / len(t), 1), "len_med": lens[len(lens) // 2],
         "len_p90": lens[min(len(lens) - 1, int(len(lens) * 0.9))], "words_avg": round(len(allw) / len(t), 1),
         "lower": round(sum(1 for c in first if c.islower()) / max(len(first), 1), 3),
         "end_dot": share(lambda x: x.rstrip().endswith(".") and not x.rstrip().endswith("..")),
         "end_excl": share(lambda x: x.rstrip().endswith("!")), "question": share(lambda x: "?" in x),
         "commas": round(sum(x.count(",") for x in t) / max(len(allw), 1), 3),
         "emoji": share(lambda x: bool(_EMOJI.search(x))), "emoji_top": [e for e, _ in sorted(emo.items(), key=lambda z: -z[1])[:5]],
         "slang": share(lambda x: any(w in SLANG for w in words(x))), "mat": share(lambda x: any(m in lw(x) for m in MAT)),
         "caps": share(lambda x: bool(re.search(r"\b[A-ZА-ЯЁ]{4,}\b", x))),
         "top_words": [w for w, _ in sorted(freq.items(), key=lambda z: -z[1])[:20]],
         "hello": [w for w, c in pick(HELLO) if c][:3], "bye": [w for w, c in pick(BYE) if c][:3],
         "yes": [w for w, c in pick(YES) if c][:3], "no": [w for w, c in pick(NO) if c][:3],
         "lang_en": share(lambda x: len(re.findall(r"[a-z]", x, re.I)) > len(re.findall(r"[а-яё]", x, re.I)))}
    dts = [i.get("dt") for i in (items or []) if isinstance(i.get("dt"), (int, float)) and 0 <= i["dt"] < 86400]
    if dts:
        p["reply_sec_med"] = int(statistics.median(dts))
    kinds: dict[str, list[int]] = {}
    for i in items or []:
        if i.get("kind"):
            kinds.setdefault(i["kind"], []).append(len(i["me"]))
    p["by_kind"] = {k: round(sum(v) / len(v), 1) for k, v in kinds.items() if len(v) >= 5}
    return p


def merged(p: dict, manual: dict) -> dict:
    """Профиль с моими ручными правками сверху."""
    return {**p, **{k: v for k, v in (manual or {}).items() if v not in (None, "")}}


def describe(p: dict) -> str:
    """Профиль словами: для окна и для промпта."""
    if not p.get("n"):
        return "Профиль пуст: добавьте свои сообщения (оценки, экспорт или последние сообщения)"
    pc = lambda x: f"{round(100 * x)}%"   # noqa: E731
    out = [f"Сообщений изучено: {p['n']}",
           f"Длина: обычно {p['len_med']} знаков, редко больше {p['len_p90']}",
           f"С маленькой буквы: {pc(p['lower'])}; точка в конце: {pc(p['end_dot'])}; «!»: {pc(p['end_excl'])}; запятых на слово: {p['commas']}",
           f"Эмодзи: {pc(p['emoji'])}" + (f" ({' '.join(p['emoji_top'])})" if p.get("emoji_top") else ""),
           f"Сленг: {pc(p['slang'])}; мат: {pc(p['mat'])}; капс: {pc(p['caps'])}"]
    for k, name in (("hello", "Здоровается"), ("bye", "Прощается"), ("yes", "Соглашается"), ("no", "Отказывает")):
        if p.get(k):
            out.append(f"{name}: {', '.join(p[k])}")
    if p.get("top_words"):
        out.append("Любимые слова: " + ", ".join(p["top_words"][:12]))
    if p.get("reply_sec_med") is not None:
        out.append(f"Отвечает обычно через {p['reply_sec_med'] // 60} мин")
    if p.get("by_kind"):
        out.append("Длина по чатам: " + ", ".join(f"{k} {v}" for k, v in p["by_kind"].items()))
    if p.get("lang_en"):
        out.append(f"По-английски: {pc(p['lang_en'])}")
    return "\n".join(out)


def prompt_hint(p: dict) -> str:
    """Короткая сводка для модели. Без слов-маркеров о чужих людях."""
    if not p.get("n"):
        return ""
    bits = [f"обычно до {p['len_p90']} знаков"]
    if p["lower"] >= 0.7:
        bits.append("с маленькой буквы")
    if p["end_dot"] <= 0.2:
        bits.append("без точки в конце")
    bits.append("с эмодзи иногда" if p["emoji"] >= 0.15 else "без эмодзи")
    if p["slang"] >= 0.2:
        bits.append("сленг можно")
    if p["mat"] < 0.05:
        bits.append("без мата")
    if p.get("yes"):
        bits.append("соглашается словами: " + ", ".join(p["yes"]))
    return "Манера Владельца: " + ", ".join(bits) + "."


# ---------------------------------------------------------------- постобработка

def post(text: str, p: dict, strength: int = 60) -> str:
    """Подгонка готового ответа под профиль. 0: только убрать ИИ-штампы и разметку."""
    t = (text or "").strip()
    if not t:
        return t
    t = re.sub(r"(?m)^\s*#{1,6}\s*", "", t)
    t = re.sub(r"\*\*(.+?)\*\*|__(.+?)__", lambda m: m[1] or m[2], t)
    if re.search(r"(?m)^\s*(?:[-*•]|\d+[.)])\s+", t):
        t = ", ".join(x.strip() for x in re.split(r"(?m)^\s*(?:[-*•]|\d+[.)])\s+", t) if x.strip())
    for rx in STAMPS:
        t2 = re.sub(rf"(?i)^(?:{rx})", "", t).strip()
        t2 = re.sub(rf"(?i)\s*(?:{rx})$", "", t2).strip()
        t = t2 or t
    t = " ".join(t.replace("\n", " ").split()) if "\n" in t and len(t) < 300 else t
    if not p.get("n") or strength <= 0:
        return t
    s = strength / 100
    lim = max(60, int(p["len_p90"] * (2.2 - 0.8 * s)))
    sents = [x.strip() for x in re.split(r"(?<=[.!?…])\s+", t) if x.strip()]
    keep = [x for x in sents if not FILLER.match(x)] or sents        # «Хороший вопрос.», «Давай разберёмся.»
    if len(" ".join(keep)) > lim * 2 and len(keep) > 2:              # сильно длиннее моего: первые содержательные фразы
        out = []
        for x in keep:
            out.append(x)
            if len(out) >= 2 and len(" ".join(out)) >= lim:
                break
        keep = out
    t = " ".join(keep)
    if p["emoji"] < 0.05 * (1 + s):
        t = " ".join(_EMOJI.sub("", t).split())
    if p["lower"] >= 1 - 0.3 * s and t[:1].isupper() and not re.match(r"[A-ZА-ЯЁ]{2,}", t):
        t = t[0].lower() + t[1:]
    if p["end_dot"] <= 0.3 * s and t.endswith(".") and not t.endswith(".."):
        t = t[:-1].rstrip()
    return t


# ---------------------------------------------------------------- оценка

def similarity(texts: list[str], p: dict) -> float:
    """0–100: насколько тексты похожи на профиль по длине, лексике и пунктуации. Без нейросети."""
    if not texts or not p.get("n"):
        return 0.0
    q = profile(texts)
    rel = lambda a, b: max(0.0, 1 - abs(a - b) / max(a, b, 1e-9))   # noqa: E731
    parts = [rel(q["len_med"], p["len_med"]), 1 - abs(q["lower"] - p["lower"]), 1 - abs(q["end_dot"] - p["end_dot"]),
             1 - min(1, abs(q["commas"] - p["commas"]) * 5), 1 - abs(q["emoji"] - p["emoji"]), 1 - abs(q["slang"] - p["slang"])]
    tw, tq = set(p.get("top_words", [])), set(w for x in texts for w in words(x))
    parts.append(len(tw & tq) / max(len(tw), 1) if tw else 0.5)
    stamps = sum(1 for x in texts if any(re.search(rf"(?i)^{rx}|{rx}$", x.strip()) for rx in STAMPS[:6])) / len(texts)
    parts.append(1 - stamps)
    return round(100 * sum(parts) / len(parts), 1)


def split(items: list, share: float = 0.2, seed: int = 7) -> tuple[list, list]:
    """Отложенная часть корпуса для честной оценки."""
    xs = list(items)
    random.Random(seed).shuffle(xs)
    k = max(1, int(len(xs) * share))
    return xs[k:], xs[:k]


def diff_hint(mine: list[str], agent_ans: list[str]) -> str:
    """Что поправить, чтобы Агент писал похоже: по разнице двух профилей."""
    a, b = profile(mine), profile(agent_ans)
    if not a.get("n") or not b.get("n"):
        return ""
    tips = []
    if b["len_med"] > a["len_med"] * 1.4:
        tips.append("Агент пишет длиннее вас: уменьшите длину или поднимите силу стиля")
    if b["len_med"] < a["len_med"] * 0.6:
        tips.append("Агент пишет короче вас")
    if b["end_dot"] - a["end_dot"] > 0.2:
        tips.append("Агент ставит точки в конце, вы нет")
    if a["lower"] - b["lower"] > 0.2:
        tips.append("вы чаще пишете с маленькой буквы")
    if b["emoji"] - a["emoji"] > 0.15:
        tips.append("Агент ставит больше эмодзи")
    if a["slang"] - b["slang"] > 0.2:
        tips.append("у вас больше сленга: добавьте любимые слова в профиль")
    if b["commas"] - a["commas"] > 0.05:
        tips.append("у Агента больше запятых и длинных фраз")
    return "; ".join(tips) or "заметных отличий нет"


class Blind:
    """Слепой тест: пара «мой ответ / ответ Агента» в случайном порядке, я угадываю свой."""

    def __init__(self, corpus: Corpus, seed: int | None = None):
        self.c, self.rnd, self.cur = corpus, random.Random(seed), None
        self.mine: list[str] = []
        self.agent_ans: list[str] = []

    def pair(self, situation: str, mine: str, agent_ans: str) -> tuple[str, str]:
        order = self.rnd.random() < 0.5
        self.cur = {"mine_first": order, "mine": mine, "agent_ans": agent_ans, "q": situation}
        return (mine, agent_ans) if order else (agent_ans, mine)

    def answer(self, picked_first: bool) -> bool:
        if not self.cur:
            return False
        ok = picked_first == self.cur["mine_first"]
        b = self.c.blind
        b["total"], b["right"] = b.get("total", 0) + 1, b.get("right", 0) + int(ok)
        self.mine.append(self.cur["mine"])
        self.agent_ans.append(self.cur["agent_ans"])
        self.c.save()
        self.cur = None
        return ok

    def score(self) -> str:
        b = self.c.blind
        if not b.get("total"):
            return "Ещё не играли"
        r = round(100 * b["right"] / b["total"])
        verdict = "Агента легко отличить" if r >= 80 else "иногда путаете" if r >= 60 else "почти не отличить"
        return f"Угадано {b['right']} из {b['total']} ({r}%): {verdict}"

    def hint(self) -> str:
        return diff_hint(self.mine, self.agent_ans) if len(self.mine) >= 3 else ""


# ---------------------------------------------------------------- источники

def from_learn(items: list[dict]) -> list[dict]:
    """Мои одобренные и исправленные ответы из оценок: только мой текст."""
    out = []
    for i in items:
        if i.get("kind") == "edit" and i.get("now"):
            out.append({"me": i["now"], "ts": i.get("ts"), "kind": "group" if int(i.get("chat") or 0) < 0 else "private", "k": keys(i.get("q", ""))})
        elif i.get("kind") == "accept" and i.get("was"):
            out.append({"me": i["was"], "ts": i.get("ts"), "kind": "group" if int(i.get("chat") or 0) < 0 else "private", "k": keys(i.get("q", ""))})
    return out


def export_people(chats: list[dict]) -> list[tuple[int, str, int]]:
    """Кто писал в экспорте: чтобы я выбрал себя, если файл не знает моего номера."""
    import rehearse
    n: dict[int, list] = {}
    for c in chats:
        for pid, name, k in rehearse.people(c):
            r = n.setdefault(pid, [name, 0])
            r[1] += k
    return sorted(((k, v[0], v[1]) for k, v in n.items()), key=lambda x: -x[2])


def export_me(path: str) -> int:
    """Мой id из полного экспорта аккаунта (personal_information), иначе 0."""
    try:
        d = json.loads(Path(path).read_text(encoding="utf-8-sig"))
        return int((d.get("personal_information") or {}).get("user_id") or 0)
    except Exception:
        return 0


def from_export(chats: list[dict], me_id: int) -> list[dict]:
    """Только мои сообщения. От чужих остаётся время до моего ответа, сам текст не сохраняется."""
    import rehearse
    out = []
    for c in chats:
        last_other, last_keys = None, []
        for m in c["messages"]:
            if not isinstance(m, dict) or m.get("type") != "message":
                continue
            ts = rehearse._ts(m.get("date"))
            if rehearse._pid(m.get("from_id")) != me_id:
                last_other = ts                         # от чужого только время и отпечатки корней, текст не берём
                last_keys = keys(rehearse.flat(m.get("text")))
                continue
            if m.get("forwarded_from"):
                continue
            t = rehearse.flat(m.get("text"))
            if t.strip():
                near = last_other and ts >= last_other and ts - last_other < 3600
                out.append({"me": t, "ts": ts, "kind": c["type"] if c["type"] == "private" else "group",
                            "dt": (ts - last_other) if last_other and ts >= last_other else None, "k": last_keys if near else []})
            last_other, last_keys = None, []
    return out
