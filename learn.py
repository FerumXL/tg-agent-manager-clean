"""Обучение на правках: что агент предложил, что я отправил или почему отклонил. Хранится только на этом компьютере."""
from __future__ import annotations

import re
import time
from pathlib import Path

import features as F

REASONS = ["не по делу", "грубо", "слишком длинно", "выдумал", "не мой стиль", "отвечу сам"]
KINDS = {"accept": "без правок", "edit": "правлено", "reject": "отклонено", "more": "другой вариант",
         "deleted": "удалён вами", "after": "вы написали сами после агента"}


def _set(t: str) -> set[str]:
    return {w.lower()[:6] for w in re.findall(r"[a-zа-яё0-9]{3,}", t or "", re.I)}


_PRIVATE = re.compile(r"@\w|https?://|www\.|\w@\w|\d{4,}|\b(парол|карт[аеуы]\b|адрес|телефон|номер|паспорт|снилс|почт)", re.I)


def safe_example(q: str, a: str, names: list[str]) -> tuple[str, str] | None:
    """Короткий образец без личных данных или None. Имена знакомых заменяются на «друг»."""
    q, a = " ".join(q.split()), " ".join(a.split())
    if not (2 <= len(a) <= 160 and 2 <= len(q) <= 160) or _PRIVATE.search(q) or _PRIVATE.search(a) or "[" in q:
        return None
    for n in names:
        if len(n) >= 3:
            rx = rf"(?<!\w){re.escape(n)}\w{{0,2}}(?!\w)"
            q, a = re.sub(rx, "друг", q, flags=re.I), re.sub(rx, "друг", a, flags=re.I)
    return q, a


class Learn:
    def __init__(self, path: Path | None = None):
        self.path = path or F.APP_DIR / "edits.json"
        self.items: list[dict] = F.load_json(self.path, [])

    def save(self):
        cut = time.time() - 90 * 86400
        self.items = [i for i in self.items if i["ts"] > cut][-1000:]
        try:
            F.save_json(self.path, self.items)
        except OSError:
            pass

    def add(self, kind: str, chat: int, q: str, was: str, now: str = "", why: str = ""):
        self.items.append({"ts": time.time(), "kind": kind, "chat": chat, "q": q[:300], "was": was[:500], "now": now[:500], "why": why[:80]})
        self.save()

    def drop(self, item: dict):
        self.items = [i for i in self.items if i is not item]
        self.save()

    def clear(self):
        self.items = []
        self.save()

    def examples(self, text: str, chats: set[int], names: list[str], k: int, skip=lambda q, a: False) -> list[tuple[str, str]]:
        """Сначала похожие по словам, потом последние мои правки. Только из чатов, где облако разрешено."""
        q0, out, seen = _set(text), [], set()
        pool = [i for i in reversed(self.items) if i["kind"] in ("edit", "accept") and i["chat"] in chats]
        order = sorted((i for i in pool if q0 & _set(i["q"])), key=lambda i: (-len(q0 & _set(i["q"])), i["kind"] != "edit"))
        order += [i for i in pool if i["kind"] == "edit"][:k]
        for i in order:
            p = safe_example(i["q"], i["now"] or i["was"], names)
            if p and p[1].lower() not in seen and not skip(*p):
                seen.add(p[1].lower())
                out.append(p)
            if len(out) >= k:
                break
        return out

    def rejected(self, text: str, k: int = 10) -> list[str]:
        """Отклонённые или исправленные мной ответы на похожее: так больше не отвечать."""
        q0 = _set(text)
        return [i["was"] for i in reversed(self.items) if i["kind"] in ("reject", "edit", "more", "deleted") and q0 & _set(i["q"])
                and i["was"] != i["now"] and i["why"] != "отвечу сам"][:k]

    def stats(self, days: int = 7, now: float | None = None) -> dict:
        now = now or time.time()
        rows = [i for i in self.items if i["ts"] > now - days * 86400]
        n = lambda r: {k: sum(x["kind"] == k for x in r) for k in KINDS}   # noqa: E731
        why: dict[str, int] = {}
        for i in rows:
            if i["kind"] == "reject" and i["why"]:
                why[i["why"]] = why.get(i["why"], 0) + 1
        return {"all": n(rows), "chats": {c: n([x for x in rows if x["chat"] == c]) for c in {x["chat"] for x in rows}},
                "why": sorted(why.items(), key=lambda x: -x[1])}


def advice(st: dict) -> str:
    """Что поправить в промпте: простые правила по цифрам."""
    a = st["all"]
    total = a["accept"] + a["edit"] + a["reject"]
    if total < 5:
        return "Пока мало решений: выводы появятся после пяти."
    tips = {"грубо": "смягчите тон в «Стиле общения» или выберите личность спокойнее", "слишком длинно": "в «Личности» поставьте длину «Очень коротко»",
            "выдумал": "добавьте факты в «Базу знаний» и запрет выдумывать", "не по делу": "включите «Молчать, если нет вопроса»",
            "не мой стиль": "добавьте пару своих примеров в «Стиль общения»", "отвечу сам": "добавьте такие темы в «О чём всегда зовёт меня»"}
    out = [f"Без правок принято {round(100 * a['accept'] / total)}% ({a['accept']} из {total})."]
    if st["why"] and st["why"][0][0] in tips:
        out.append(f"Чаще всего отклоняете «{st['why'][0][0]}»: {tips[st['why'][0][0]]}.")
    elif a["edit"] > a["accept"]:
        out.append("Правите чаще, чем принимаете: посмотрите список правок ниже, что в них общего, и допишите это в «Стиль общения».")
    return " ".join(out)
