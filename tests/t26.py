"""Долги: числа на картинках, личные вопросы, база знаний, прогрев голоса."""
from fake import *
import ocrtext as O, media_worker as W, media, extras as X, threading, tempfile, subprocess, pathlib
# ---- числа на картинках: разбор чтений
def rd(name, *lines):
    out = "%%" + name + "\n"
    for n, l in enumerate(lines):
        x = 10.0
        for w in l.split():
            out += f"{n}|{x}|{20 + n * 30}|{len(w) * 10.0}|16|{w}\n"; x += len(w) * 10 + 8
    return out
def plain(*lines): return "##ru\n" + "\n".join(lines) + "\n##en-US\nx\n"
def read(main, *others): return W.pick_ocr(plain(main) + rd("ru@2", main) + "".join(rd(f"p@{i}", o) for i, o in enumerate(others)))
ck("1.20.11 -> 1.20.1,", read("версия 1.20.11 работает", "Bepcng 1.20.1, pa60TaeT", "Bepcng 1.20.1, pa60TaeT", "Bepcng 1.20.1, pa6oTaeT", "версия 1.20.1, работает") == "версия 1.20.1, работает")
ck("1.26.1 -> 1.20.1", "1.20.1" in read("Мод 1.26.1 Forge", "Moa 1.20.1 Forge", "Moa 1.20.1 Forge", "Мод 1.20.1 Forge"))
ck("л вместо 1", read("драйвер 551 Л 1 стоит", "Apauaep 551.11 cTOMT", "Apauaep 551.11 cTOMT", "Apauaep 551.11 cTOMT") == "драйвер 551.11 стоит")
ck("сам себе не верит один", read("порт 25565 открыт", "nopT 25565 x", "nopT 25566 x", "порт 25565 x") == "порт 25565 открыт")
ck("слова не трогает", read("Привет, как дела?", "npuBeT KaK aena") == "Привет, как дела?")
ck("без чтений", W.pick_ocr("##ru\nОшибка 1.1\n##en-US\nOum\n") == "Ошибка 1.1")
ck("битые чтения", W.pick_ocr("##ru\nОшибка 1.1\n%%ru@2\nмусор\n1|a|b|c|d|e\n") == "Ошибка 1.1")
ck("clean", O.clean("100/0") == "10%" or O.clean("100/0") == "100/0"); ck("clean comma", O.clean("1.18.2, 2) 1.19.1,") == "1.18.2, 2) 1.19.1,")
ck("clean dot", O.clean("1.20 .1") == "1.20.1"); ck("vote", O.vote(["1.20.1", "1.20.1", "1.20.11"])[0] == "1.20.1"); ck("vote ins", O.vote(["1201", "1.20.1", "1.20.1", "1.20.1"])[0] == "1.20.1")
r = read("код 111 и 7", "KOA 222 M 7", "KOA 333 M 7", "KOA 444 M 7"); ck("сомнение помечено", W.DOUBT.strip() in r and "7" in r)
ck("0.5.1.f остаётся", "0.5.1.f" in read("Create 0.5.1.f тут", "Create 0.5.1.f x", "Create 0.5.1.f x", "Create 0.5.1.1 x")); ck("47.2.а", "47.2.0," in read("Forge 47.2.а, код", "Forge 47.2.0, koa", "Forge 47.2.0, koa", "Forge 47.2.0, koa"))
ck("ник не трогаем", "l1lI_Oleg" in read("ник l1lI_Oleg 5", "HMK l1lI_Oleg 5"))
# ---- живой OCR Windows на созданных картинках
try:
    from PIL import Image, ImageDraw, ImageFont
    d = pathlib.Path(tempfile.mkdtemp()); ok = 0; T = ["Мод для версии 1.20.1, потом 1.21.4", "Forge 47.2.0, код 101, порт 25565"]
    for k, (fn, sz, bg, fg) in enumerate((("arial", 22, "white", "black"), ("segoeui", 18, (24, 24, 28), (225, 225, 230)), ("calibri", 26, (43, 82, 120), "white"), ("consola", 18, (24, 24, 28), (225, 225, 230)))):
        f = ImageFont.truetype(f"C:/Windows/Fonts/{fn}.ttf", sz); im = Image.new("RGB", (640, 120), bg); dr = ImageDraw.Draw(im)
        for n, t in enumerate(T): dr.text((20, 15 + n * 45), t, font=f, fill=fg)
        im.save(d / f"{k}.png"); t = W.ocr(str(d / f"{k}.png")); miss = [x for x in ("1.20.1,", "1.21.4", "47.2.0,", "101", "25565") if x not in t]; ok += not miss
        ck(f"ocr {fn} {miss}", not miss and "1.20.11" not in t)
    ck("ocr live", ok == 4)
except ImportError: print("нет PIL, живой OCR пропущен")
# ---- личные вопросы
imp = F.DEFAULTS["important"]
for t in ("сколько тебе лет и где учишься", "сколько те лет", "тебе сколько лет?", "где учишься", "в какой школе учишься", "в каком ты классе?", "где живёшь", "где живет владелец", "скинь адрес владельца", "твой адрес?", "дай номер", "кинь свой номер", "номер владельца", "какая у тебя фамилия", "сколько владельцу лет?", "бот, сколько владельцу лет"):
    ck("личное " + t, F.important_reason(t, imp).startswith("личный вопрос"))
for t in ("сколько лет этому моду", "сколько лет майнкрафту", "где живет эндермен", "скинь адрес сервера", "дай номер сборки", "какой номер версии", "ты где", "на каком сервере живешь", "сколько тебе лет, бот?", "сколько стоит", "в каком классе лежит метод", "где учиться программировать", "привет", "дай совет", "какой возраст у мира", "свой адрес почты дай"):
    ck("не личное " + t, F.private_question(t) == "")
ck("выключается", F.important_reason("где учишься", {**imp, "private": False}) == ""); ck("старые настройки", F.important_reason("где учишься", {k: v for k, v in imp.items() if k != "private"}) != "")
bad = [l for l in X.REGRESS.strip().splitlines() if F.private_question(l.rpartition("|")[0]) and l.rpartition("|")[2].strip() != "ВЛАДЕЛЕЦ"]; ck(f"набор {bad}", not bad)
# ---- база знаний
kb = X.Knowledge(); a = kb.add("Fabric", "Мод работает только на нём, версия 1.20.1.", "", "загрузчик модов для Minecraft, это не игра Factorio", "фабрик лоадер"); b = kb.add("Правила", "Гриферить нельзя.", "бан")
ck("что это такое", kb.pick("fabric работает?").startswith("Fabric (загрузчик модов для Minecraft, это не игра Factorio): ")); ck("синоним свой", "Fabric" in kb.pick("что за лоадер")); ck("синоним общий", "Fabric" in kb.pick("на фабрике пойдёт?"))
ck("мимо", kb.pick("привет как жизнь") == ""); ck("старая запись", kb.pick("бан за что") == "Правила: Гриферить нельзя.")
c = kb.add("Forge", "Ставь 47.2.0.", ""); ck("форж", "Forge" in kb.pick("какой форж ставить") and "Fabric" not in kb.pick("какой форж нужен").split("\n")[0])
kb.add("ПРИМЕР: Fabric", "не для ответа", "fabric", "x", "y"); ck("заготовка не используется", "не для ответа" not in kb.pick("fabric fabric"))
old = X.Knowledge(pathlib.Path(tempfile.mkdtemp()) / "kb.json"); old.items = [{"id": 1, "title": "Мод", "text": "Скачать: example.invalid", "keys": "скачать"}]; ck("старый формат", old.pick("где скачать мод") == "Мод: Скачать: example.invalid")
ck("сохраняется", X.Knowledge(kb.path).items[0]["what"].startswith("загрузчик"))
ck("не бьёт", X.synonyms({"стоит", "дела", "вода"}) == set()); ck("длина", len(kb.add("т", "т", "", "я" * 999, "ю" * 999)["what"]) == 200)
# ---- прогрев голоса: поддельная модель
h = pathlib.Path(tempfile.mkdtemp()) / "fake_worker.py"
h.write_text(f"import sys; sys.path.insert(0, r'{pathlib.Path('.').resolve()}')\nimport media_worker as W, time, os\nN=[0]\ndef wm(j):\n    N[0]+=1\n    if j.get('bad'): raise RuntimeError('нет модели')\n    return None,'cpu'\nW.whisper_model=wm\n"
             "def run(j):\n    if j.get('hang'): time.sleep(60)\n    if j.get('boom'): raise ValueError('битый файл')\n    if j.get('die'): os._exit(3)\n    return {'text':'речь '+j['path'],'pid':os.getpid(),'work':2.0,'seconds':10.0}\nW.run=run\nsys.exit(W.main(sys.argv[1:]))\n", encoding="utf-8")
media.Warm.cmd = staticmethod(lambda d, pid=None: [sys.executable, str(h), "serve", str(d), str(pid or os.getpid())])
import os, sys
J = {"kind": "whisper", "model_dir": "m", "device": "cpu"}
w = media.Warm(); ck("не запущен", w.ask(J, 1) is None and not w.ready()); w.start(J); t0 = time.time()
while not w.ready() and time.time() - t0 < 15: time.sleep(.05)
ck("готов", w.ready()); r1, r2 = w.ask({**J, "path": "a"}, 10), w.ask({**J, "path": "b"}, 10); ck("ответы", r1["text"] == "речь a" and r2["text"] == "речь b" and r1["pid"] == r2["pid"])
p = w.p; w.start(J); ck("второй раз не перезапускает", w.p is p); ck("ошибка задания не валит", w.ask({**J, "boom": 1}, 10)["ok"] is False and w.alive())
ck("упал: обычный путь", w.ask({**J, "die": 1}, 10) is None and not w.alive()); w.start(J); ck("завис: время вышло", "не успел" in w.ask({**J, "hang": 1}, 3)["error"] and not w.alive())
w.start({**J, "bad": 1}); t0 = time.time()
while w.alive() and time.time() - t0 < 15: time.sleep(.05)
ck("плохая модель: выходит сам", not w.alive() and w.ask(J, 1) is None); w.stop(); ck("убрано", not list(media.TMP.glob("warm-*")))
x = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"]); d = media.TMP / "warm-test"; d.mkdir(parents=True, exist_ok=True); (d / "first.json").write_text(json.dumps(J))
s = subprocess.Popen(media.Warm.cmd(d, x.pid)); time.sleep(2.5); ck("хозяин жив", s.poll() is None); x.kill(); x.wait()
try: s.wait(8); ck("хозяин закрылся: вышел", True)
except subprocess.TimeoutExpired: s.kill(); ck("хозяин закрылся: вышел", False)
# ---- прогрев в агенте
async def main():
    A = make(); m = A.media; c = A.f["media"]; ck("по умолчанию выключено", not c["warm"] and m.warm_up() is False and not m.warm.alive())
    used = []; m.run = lambda j, t: used.append("обычный") or {"ok": True, "text": "обычный", "work": 5.0, "seconds": 10.0}
    media.model_ready = lambda n: True; ck("выкл: обычный путь", m._recognize("voice", "z", "ogg") == "обычный" and used == ["обычный"] and abs(m.speed - .5) < .01)
    c["warm"] = True; ck("вкл: прогретый", m._recognize("voice", "z", "ogg") == "речь z" and used == ["обычный"]); ck("оценка", abs(m.estimate(100) - 20) < 9)
    media.model_ready = lambda n: False; ck("модель удалили", m.warm_up() is False and not m.warm.alive()); media.model_ready = lambda n: True
    m.warm.start = lambda j: (_ for _ in ()).throw(OSError("нет места")); ck("не запустился: обычный путь", m._recognize("voice", "q", "ogg") == "обычный")
    # предупреждение о длинной записи
    import types; logs = []; A.log = lambda t, *a, **k: logs.append(t); m.speed = .5; c["warm"] = False
    async def dl(msg, file, progress_callback=None): pathlib.Path(file).write_bytes(b"x" + file.encode()); return file
    A.client = types.SimpleNamespace(download_media=dl); msg = lambda sec: types.SimpleNamespace(media=1, voice=1, document=None, photo=None, file=types.SimpleNamespace(size=10, duration=sec, ext=".ogg", name=""))
    await m._extract(msg(5), "voice"); ck("короткая молча", not any("длинная" in x for x in logs)); await m._extract(msg(200), "voice"); ck("длинная", any("длинная запись, 3:20" in x for x in logs) and not any("больше срока" in x for x in logs))
    logs.clear(); c["timeout"] = 30; await m._extract(msg(250), "voice"); ck("больше срока", any("больше срока" in x for x in logs)); logs.clear(); c["warn_sec"] = 0; await m._extract(msg(250), "voice"); ck("выкл предупреждение", not logs)
asyncio.run(main()); done()
