"""Числа на картинках: Windows OCR иногда читает «1.20.1,» как «1.20.11». Сверяем несколько чтений и берём то, за которое больше голосов.

Слова приходят с координатами. Для каждого числа в основном (русском) чтении собираем, что на этом же месте увидели другие чтения:
русский и английский движок в нескольких размерах. Английский читает цифры заметно точнее русского.
"""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from difflib import SequenceMatcher

# буквы, которые на месте цифры почти всегда она сама
_ONE, _ZERO = "лЛlI|ı", "ОOоoо"
_JUNK = re.compile(r"^[«»\"'(){}\[\],.;:!?%/\\+\-–—=~№#$€₽\d" + _ONE + _ZERO + r"]+$")
_ODD = re.compile(r"^[«(\"]*\d[\d.,]*[.,][а-яёa-z][.,;:!?»)]*$", re.I)      # «47.2.а,»: последняя цифра прочитана буквой


def parse(out: str) -> dict[str, list[tuple]]:
    """Чтения «язык@размер»: список (строка, x, y, ширина, высота, слово)."""
    res: dict[str, list[tuple]] = {}
    for name, body in re.findall(r"^%%(\S+)\n(.*?)(?=^%%|\Z)", out.replace("\r", "") + "\n", re.S | re.M):
        words = []
        for ln in body.split("\n"):
            p = ln.split("|", 5)
            if len(p) == 6:
                try:
                    words.append((int(p[0]), float(p[1]), float(p[2]), float(p[3]), float(p[4]), p[5]))
                except ValueError:
                    pass
        res[name] = words
    return res


def clean(t: str) -> str:
    """Похожие на цифры буквы внутри числа и лишние пробелы вокруг точек."""
    t = re.sub(rf"(?<=[\d.,])\s*[{_ONE}](?=\s?[\d.,»)])", "1", t)
    t = re.sub(rf"(?<=\d)\s?[{_ONE}](?=$|[\s»),;!])", "1", t) if _JUNK.match(t.replace(" ", "")) else t
    t = re.sub(rf"(?<=[\d.,])\s*[{_ZERO}](?=[\d.,]|$|[\s»),;!])", "0", t)
    t = re.sub(r"(?<=\d)\s*[0OoОо]/[0OoОо](?=$|[\s»),;!.])", "%", t)
    t = re.sub(r"(?<=\d)\s+([.,:])(?=\d)", r"\1", t)
    return re.sub(r"\s+([,.;!?:»)])", r"\1", t)


def _numeric(w: str) -> bool:
    return bool(_JUNK.match(w))


def clusters(line: list[tuple]) -> list[tuple[int, int]]:
    """Куски строки, где идут числа (вместе с одиночными буквами-двойниками между ними)."""
    out, i = [], 0
    while i < len(line):
        if not _numeric(line[i][5]) and not _ODD.match(line[i][5]):
            i += 1
            continue
        j = i
        while j < len(line) and (_numeric(line[j][5]) or _ODD.match(line[j][5])):
            j += 1
        if any(re.search(r"\d", w[5]) for w in line[i:j]):
            out.append((i, j))
        i = j
    return out


def rect(words: list[tuple]) -> tuple[float, float, float, float]:
    return (min(w[1] for w in words), min(w[2] for w in words), max(w[1] + w[3] for w in words), max(w[2] + w[4] for w in words))


def at(words: list[tuple], r: tuple) -> list[tuple]:
    """Что другое чтение увидело на этом месте. Слово на месте, если там его середина и почти вся ширина;
    число длиннее нашего (мы прочли «1» вместо «11,1») считается, если накрывает наше."""
    x0, y0, x1, y1 = r
    h, got = y1 - y0, []
    for w in words:
        a, b = w[1], w[1] + w[3]
        if not y0 - h * .6 <= w[2] + w[4] / 2 <= y1 + h * .6:
            continue
        if x0 - h * .25 <= (a + b) / 2 <= x1 + h * .25 and a >= x0 - h * .8 and b <= x1 + h * .8:
            got.append(w)
        elif _numeric(w[5]) and min(b, x1) - max(a, x0) >= (x1 - x0) * .7 and a >= x0 - h * 2.5 and b <= x1 + h * 2.5:
            got.append(w)
    return sorted(got, key=lambda w: w[1])


def vote(variants: list[str]) -> tuple[str, float]:
    """Посимвольное голосование. Возвращает строку без пробелов и долю голосов за самый спорный знак."""
    v = [x.replace(" ", "") for x in variants]
    base = max(v, key=lambda s: (sum(SequenceMatcher(None, s, o, autojunk=False).ratio() for o in v), v.count(s)))
    same, ins = [Counter() for _ in base], defaultdict(Counter)
    for o in v:
        for op, a0, a1, b0, b1 in SequenceMatcher(None, base, o, autojunk=False).get_opcodes():
            for k in range(a0, a1):
                q = b0 + k - a0
                same[k][o[q] if op != "delete" and q < b1 else ""] += 1
            if b1 - b0 > a1 - a0:
                ins[a1][o[b0 + a1 - a0:b1]] += 1
    out, low = "", 1.0
    for k in range(len(base) + 1):
        if ins[k]:
            s, n = ins[k].most_common(1)[0]
            if n * 2 > len(v):
                out += s
        if k < len(base):
            ch, n = max(same[k].items(), key=lambda x: (x[1], x[0] == base[k]))
            out += ch
            low = min(low, n / len(v))
    return out, low


def refine(out: str) -> tuple[str, list[str]]:
    """Текст с исправленными числами и список чисел, в которых остались сомнения."""
    runs = parse(out)
    main = next((n for n in runs if n.startswith("ru@") and runs[n]), "") or next((n for n in runs if runs[n]), "")
    if not main:
        return "", []
    lines: dict[int, list[tuple]] = defaultdict(list)
    for w in runs[main]:
        lines[w[0]].append(w)
    text, doubt = [], []
    for k in sorted(lines):
        ln = lines[k]
        words = [w[5] for w in ln]
        for i, j in reversed(clusters(ln)):
            own = " ".join(words[i:j])
            fixed = clean(own)
            r = rect(ln[i:j])
            found = [at(ws, r) for n, ws in runs.items() if n != main]
            seen = [clean(" ".join(w[5] for w in f)) for f in found]
            good = [s for s in seen if s and re.search(r"\d", s) and _numeric(s.replace(" ", "")) and not re.search(f"[{_ONE}{_ZERO}]", s)]
            odd = any(_ODD.match(w) for w in words[i:j])     # бывает и настоящее «0.5.1.f»: меняем, только если английские чтения все видят цифру
            if odd:
                en = [s for s, n in zip(seen, (n for n in runs if n != main)) if not n.startswith("ru")]
                if len(en) < 2 or any(s not in good for s in en):
                    good = []
            if good:
                if not odd and not re.search(f"[{_ONE}{_ZERO}]", fixed):
                    good.append(fixed)
                best, low = vote(good)
                same = Counter(s for s in good if s.replace(" ", "") == best)
                if best != fixed.replace(" ", "") or re.search(r"\d\s+[.,:]\d|\d[.:]\s+\d", fixed):
                    fixed = same.most_common(1)[0][0] if same else best
                ends = sorted(f[-1][1] + f[-1][3] for f in found if f)
                end, k2 = ends[len(ends) // 2] if ends else 0, j
                while k2 < len(ln) and len(ln[k2][5].strip(".,;:!?)»")) <= 2 and ln[k2][1] + ln[k2][3] * .6 < end:
                    k2 += 1                                  # хвост числа, который мы прочли отдельной буквой
                j = k2
                if low <= .5 and len(good) > 2:
                    doubt.append(fixed)
            elif re.search(f"[{_ONE}{_ZERO}]", own):
                doubt.append(fixed)
            words[i:j] = [fixed]
        text.append(re.sub(r"(?<=\w)\s+([,;!?])(?=\s|$)", r"\1", " ".join(words)))
    return "\n".join(text), doubt
