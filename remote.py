"""Команды владельца из Telegram: разбор, русские названия, время, частота, коды подтверждения. Без Qt, Telegram и сети.

Команды принимаются только из моего аккаунта: это проверяет вызывающий код (исходящее сообщение или бот с моим id).
"""
from __future__ import annotations

import re
import secrets
import time

ALIASES: dict[str, tuple[str, ...]] = {
    "on": ("on", "вкл", "включи", "включить"),
    "off": ("off", "выкл", "выключи", "выключить", "стоп"),
    "chat": ("chat", "чат"),
    "mute": ("mute", "мут", "тишина", "заглуши"),
    "unmute": ("unmute", "размут", "анмут"),
    "who": ("who", "где", "кто"),
    "pause": ("pause", "пауза"),
    "resume": ("resume", "продолжить", "обычно"),
    "away": ("away", "отошел", "отошёл"),
    "sleep": ("sleep", "сплю", "спать"),
    "wake": ("wake", "проснулся", "встал"),
    "status": ("status", "статус"),
    "cost": ("cost", "расход"),
    "stats": ("stats", "стат", "статистика"),
    "queue": ("queue", "очередь", "drafts", "черновики"),
    "ver": ("ver", "version", "версия"),
    "help": ("help", "помощь", "команды"),
    "ok": ("ok", "ок", "отправь", "отправить"),
    "no": ("no", "нет", "отклони", "отклонить"),
    "edit": ("edit", "правка", "исправь"),
    "redo": ("redo", "more", "ещё", "еще", "заново", "другой"),
    "name": ("name", "имя"),
    "style": ("style", "стиль"),
    "tone": ("tone", "тон"),
    "rude": ("rude", "грубость"),
    "panic": ("panic", "паника"),
    "mode": ("mode", "режим"),
    "memory": ("memory", "память"),
    "missed": ("missed", "пропущенное"),
    "unanswered": ("unanswered", "неотвеченное"),
    "doctor": ("doctor", "доктор"),
    "d": ("д", "agent", "агент"),
    "todo": ("todo", "задача", "задачи", "дела", "туду"),
    "remind": ("remind", "напомни", "напомнить", "напоминание"),
    "t": ("t", "т", "шаблон", "шаблоны"),
    "send": ("send", "позже", "отложи", "отложить"),
    "ping": ("ping", "пинг"),
    "nocloud": ("nocloud", "безоблака", "без_облака"),
    "good": ("good", "хорошо", "норм"),
    "bad": ("bad", "плохо"),
    "fix": ("fix", "надо", "поправь"),
    "rule": ("rule", "правило"),
}
_BY = {a.replace("ё", "е"): k for k, v in ALIASES.items() for a in v}
DANGER = {"on"}                                  # только с кодом подтверждения
NEED_CHAT = {"chat", "tone", "rude"}             # смысл есть только в обычном чате, не в «Избранном»
_CMD = re.compile(r"^\s*([/.])\s*([\wё-]{1,24})(?:@(\w+))?(?:[ \t]+|\n|$)(.*)$", re.S | re.I)


def norm(t: str) -> str:
    return " ".join((t or "").lower().replace("ё", "е").split())


def parse(text: str, username: str = "") -> tuple[str, str] | None:
    """(команда, хвост) или None. Регистр и лишние пробелы не важны. С точкой только вызов Агента: «.д»."""
    m = _CMD.match(text or "")
    if not m:
        return None
    if m[3] and norm(m[3]) != norm(username):         # «/status@другой_бот» не нам
        return None
    cmd = _BY.get(norm(m[2]))
    if not cmd or (m[1] == "." and cmd != "d"):
        return None
    return cmd, m[4].strip()


# ---------------------------------------------------------------- команды обычным языком (только от меня и второго аккаунта)

_PLEASE = r"(?:\s+(?:пожалуйста|плиз|пж|пжл|please))?"
_NAT: list[tuple[str, str]] = [
    (r"стоп|stop|хватит", "stop"),
    (r"(?:в\s+)?(?:этом|эт[оа]т)\s+чате\s+(?:молчи|не\s+отвечай|помолчи|заткнись)|(?:молчи|не\s+отвечай)\s+(?:в\s+)?(?:этом|тут|здесь)\s*(?:чате)?", "chat_off"),
    (r"(?:в\s+)?(?:этом|эт[оа]т)\s+чате\s+(?:отвечай|говори|можно)|(?:отвечай|говори)\s+(?:в\s+)?(?:этом|тут|здесь)\s*(?:чате)?", "chat_on"),
    (r"(?:помолчи|замолчи|молчи|тихо|не\s+отвечай)\s+(?:на\s+)?(\d{1,4})\s*(м|мин\w*|минут\w*|ч|час\w*)", "pause"),
    (r"выключись|отключись|замолчи|помолчи|молчи|заткнись|не\s+отвечай(?:\s+никому)?|спи", "mute"),
    (r"включись|проснись|отвечай(?:\s+снова)?|говори|можешь\s+отвечать|вернись", "unmute"),
    (r"статус|ты\s+(?:тут|жив)\??|пинг|ping", "ping"),
]
_NAT_RX = [(re.compile(rf"^\s*(?:{rx}){_PLEASE}\s*[.!?]*\s*$", re.I), what) for rx, what in _NAT]


def natural(text: str, names: list[str]) -> tuple[str, str] | None:
    """«Агент, замолчи» → ("mute", ""). Только целая фраза по правилам, без модели. Неоднозначное: None.

    Начинаться должно с имени агента; после имени ровно одна из известных фраз (и «пожалуйста»)."""
    low = " ".join((text or "").lower().replace("ё", "е").split())
    for n in sorted(names, key=len, reverse=True):
        m = re.match(rf"^\W*(?:эй\s+)?{re.escape(n)}(?!\w)[\s,!:.—-]*", low)
        if not m:
            continue
        rest = low[m.end():]
        for rx, what in _NAT_RX:
            mm = rx.match(rest)
            if mm:
                if what == "pause":
                    unit = "ч" if mm[2].startswith("ч") else "м"
                    return "pause", f"{mm[1]}{unit}"
                return what, ""
        return None
    return None


# ---------------------------------------------------------------- время

_UNIT = {"ч": 60, "час": 60, "часа": 60, "часов": 60, "h": 60, "м": 1, "мин": 1, "минут": 1, "минуты": 1, "m": 1,
         "д": 1440, "дн": 1440, "дня": 1440, "дней": 1440, "d": 1440}


def duration(text: str, now: float, default_min: int = 0) -> tuple[float, str]:
    """(до какого времени, остаток текста). «2ч», «30м», «1ч30м», «90», «18:00», «до 18». 0: время не указано."""
    t = (text or "").strip()
    low = t.lower()
    m = re.match(r"(?:до\s+)?(\d{1,2})(?::(\d{2}))?(?=\s|$)", low) if re.match(r"до\s|\d{1,2}:\d{2}", low) else None
    if m and int(m[1]) < 24 and int(m[2] or 0) < 60:
        lt = time.localtime(now)
        at = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, int(m[1]), int(m[2] or 0), 0, 0, 0, -1))
        if at <= now:
            at += 86400
        return at, t[m.end():].strip()
    total, end = 0, 0
    for mm in re.finditer(r"\s*(\d{1,4})\s*([a-zа-я]*)", low):
        if mm.start() != end:
            break
        unit = mm[2]
        if unit and unit not in _UNIT:
            break
        total += int(mm[1]) * _UNIT.get(unit, 1)
        end = mm.end()
        if not unit:
            break
    if total:
        return now + min(total, 7 * 1440) * 60, t[end:].strip()
    return (now + default_min * 60 if default_min else 0.0), t


def hm(ts: float, now: float | None = None) -> str:
    now = time.time() if now is None else now
    return time.strftime("%H:%M" if ts - now < 20 * 3600 else "%d.%m %H:%M", time.localtime(ts))


# ---------------------------------------------------------------- защита

class Rate:
    """Не больше n команд за минуту. Сверх лимита команды молча не выполняются."""

    def __init__(self, n: int = 12, per: float = 60):
        self.n, self.per, self.t = n, per, []

    def ok(self, now: float) -> bool:
        self.t = [x for x in self.t if now - x < self.per]
        if len(self.t) >= self.n:
            return False
        self.t.append(now)
        return True


class Codes:
    """Одноразовые коды для опасных команд: живут 2 минуты, три ошибки сжигают код."""

    def __init__(self, ttl: float = 120):
        self.ttl, self.d = ttl, {}

    def issue(self, action: str, now: float) -> str:
        code = f"{secrets.randbelow(9000) + 1000}"
        self.d[action] = {"code": code, "until": now + self.ttl, "tries": 0}
        return code

    def check(self, action: str, code: str, now: float) -> bool:
        x = self.d.get(action)
        if not x or now > x["until"]:
            self.d.pop(action, None)
            return False
        if (code or "").strip() == x["code"]:
            self.d.pop(action, None)
            return True
        x["tries"] += 1
        if x["tries"] >= 3:
            self.d.pop(action, None)
        return False


# ---------------------------------------------------------------- черновики и тон

REDO = {"короче": "Сделай короче, одна фраза.", "длиннее": "Сделай чуть подробнее, но без воды.",
        "грубее": "Сделай грубее и прямее, но без оскорблений.", "мягче": "Сделай мягче и дружелюбнее.",
        "серьезнее": "Серьёзно, без шуток."}
TONES = {"дружелюбный": "friendly", "спокойный": "calm", "ехидный": "sarcastic", "грубоватый": "rough",
         "обычный": "", "сброс": "", "как обычно": ""}


def redo_hint(word: str) -> str:
    return REDO.get(norm(word), "")


def num_rest(rest: str) -> tuple[int, str]:
    """«5 текст» → (5, «текст»). Номер 0: номера нет."""
    m = re.match(r"\s*№?\s*(\d{1,5})\b\s*(.*)$", rest or "", re.S)
    return (int(m[1]), m[2].strip()) if m else (0, (rest or "").strip())


def onoff(word: str) -> bool | None:
    w = norm(word)
    if w in ("вкл", "on", "да", "включи", "включить"):
        return True
    if w in ("выкл", "off", "нет", "выключи", "выключить"):
        return False
    return None


# ---------------------------------------------------------------- вызов Агента мной (этап B)

D_KINDS = (("rewrite", r"перепиши(?:\s+мой\s+текст)?"), ("three", r"(?:3|три)\s+вариант\w*"), ("short", r"коротко"),
           ("joke", r"шутк\w*|пошути"), ("refuse", r"(?:вежливо\s+)?откаж\w*|(?:вежливо\s+)?отказать"))
D_HINT = {"short": "Ответь коротко, одна фраза.", "joke": "Ответь с юмором: одна смешная фраза по теме, без злобы. Обычный серьёзный ответ не подходит.",
          "refuse": "Вежливо откажи: «нет» должно быть понятно, не соглашайся и не тяни «посмотрю». Без оправданий на полстраницы.",
          "three": "", "rewrite": ""}


def d_kind(rest: str) -> tuple[str, str]:
    """(вид, подсказка Владельца). Вид пустой: обычный ответ по подсказке."""
    src = (rest or "").strip()
    for kind, rx in D_KINDS:
        m = re.match(rf"(?:{rx})(?=\W|$)[\s,:.!-]*", src.replace("ё", "е"), re.I)
        if m:
            return kind, src[m.end():].strip()
    return "", src


HELP = """Команды Агента (только из вашего аккаунта; регистр и пробелы не важны, ответ приходит сюда):
Вкл и выкл
/off (/выкл) — выключить
/on (/вкл) — включить в режиме «Спрашивать меня», с кодом. «Отвечать сам» из Telegram не включается
/panic (/паника) — аварийно выключить
Чаты (пишите в нужном чате)
/chat off, /chat on, /chat status — агент в этом чате
/mute 2ч — молчать везде; /mute чат 30м — только в этом чате; /unmute — снять
/who — где агент разрешён и где отвечает
Пауза и расписание
/pause 1ч, /resume — молчать и вернуться
/away 2ч на тренировке — отошёл, агент отвечает вместо вас
/sleep, /wake — сплю до утра и проснулся
Состояние
/status, /cost, /stats, /queue, /ver, /help, /doctor, /missed, /unanswered
Черновики
/ok 5, /no 5, /edit 5 свой текст, /redo 5, /redo 5 короче (длиннее, грубее, мягче, серьёзнее)
Настройки на лету
/name Агент, /style вкл|выкл|сила 70, /tone ехидный (для этого чата), /rude вкл|выкл
Вызов в чате
/д — ответ по контексту чата черновиком вам; /д согласись, но я занят до пятницы
/д коротко, /д 3 варианта, /д шутка, /д вежливо отказать, /д перепиши мой текст (ответом на своё сообщение)
.д, /agent, /агент — то же самое
/д через 30м ... — черновик уйдёт сам через 30 минут, если не отмените (/no N)
Задачи и шаблоны
/todo купить хлеб, /todo — список, /todo готово 3, /todo удали 3
/remind завтра в 18 позвонить маме (или /напомни через 30 минут чай) — напомнит вам сюда
/t адрес — вставить шаблон в чат; /t адрес = ул. Ленина 1 — сохранить; /t — список; /t удали адрес — удалить
/send 5 22:00 или /send 5 через 30м — отправить черновик позже; /send 5 отмена
Быстро и обычным языком
/ping — жив ли агент: версия, режим, очередь, задержка (работает и на паузе)
«Агент стоп» — сразу замолчать в этом чате; «Агент, в этом чате молчи / отвечай»
«Агент замолчи», «Агент помолчи 10 минут», «Агент включись», «Агент статус»
/nocloud — этот чат никогда не уходит в облако (ещё раз: вернуть); в «Избранном»: список
Оценка ответа агента (ответом на его сообщение)
/good, /bad причина, /fix как надо было; /rule — предложенные правила, /rule ok N — принять"""
