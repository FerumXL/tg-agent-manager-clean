"""Автокопии, восстановление, самодиагностика."""
from fake import *
import asyncio, sqlite3, hashlib
from pathlib import Path
import vault as V, doctor as D, media, panic, calls as C, control

D_ = F.APP_DIR; B = F.BACKUP_DIR
KEY = "sk-THISisFAKEkey1234567890abcdef"; HASH = "0123456789abcdef0123456789abcdef"
a = make(cloud_key=KEY, api_hash=HASH, confirm_mode=True); a.s.save(); a.f.save()
F.save_json(D_ / "kb.json", [{"t": "Мод"}]); F.save_json(D_ / "memory.json", {"7": {"name": "Вася"}})
(D_ / "tg_agent_session.session").write_bytes(b"SECRET SESSION")
# ---- копия
b = F.make_backup("auto"); names = {p.name for p in b.iterdir()}
ck("no session in copy", "tg_agent_session.session" not in names and "settings.json" in names and F.MANIFEST in names)
ck("no plain key in copy", not any(KEY.encode() in p.read_bytes() or HASH.encode() in p.read_bytes() for p in b.iterdir()))
ck("verify ok", F.verify_backup(b) == (True, ""))
i = F.backup_info(b); ck("info", i["ok"] and i["size"] > 100 and "kb.json" in i["names"] and abs(i["time"] - time.time()) < 5)
orig = (b / "kb.json").read_bytes(); (b / "kb.json").write_bytes(orig.replace("Мод".encode(), "Код".encode())); ck("changed file seen", not F.verify_backup(b)[0] and "kb.json" in F.verify_backup(b)[1])
(b / "kb.json").write_bytes(orig[:-3]); ck("cut file seen", not F.verify_backup(b)[0])
before = {p.name: p.read_bytes() for p in D_.glob("*.json")}
try: F.restore_backup(b); ck("bad copy refused", False)
except ValueError: ck("bad copy refused", {p.name: p.read_bytes() for p in D_.glob("*.json")} == before)
(b / "kb.json").unlink(); ck("missing seen", "нет файла" in F.verify_backup(b)[1]); (b / "kb.json").write_bytes(orig); ck("whole again", F.verify_backup(b)[0])
(b / F.MANIFEST).write_text("{bad"); ck("bad manifest", not F.verify_backup(b)[0] and (b / F.MANIFEST).exists())
(b / F.MANIFEST).unlink(); ck("old copy ok", F.verify_backup(b)[0] and "старая" in F.verify_backup(b)[1])
shutil.rmtree(b)
# ---- ротация: 14 последних, чужие не трогаем
for n_ in range(20): (B / f"auto_2026-11-{n_ + 1:02d}_10-00-00").mkdir(parents=True); (B / f"auto_2026-11-{n_ + 1:02d}_10-00-00" / "settings.json").write_text("{}")
(B / "before_1.5").mkdir(); (B / "before_1.5" / "settings.json").write_text("{}")
nb = F.make_backup("auto"); left = sorted(p.name for p in B.glob("auto_*"))
ck(f"keep 14 ({len(left)})", len(left) == 14 and left[-1] == nb.name and (B / "before_1.5").exists() and left[0].startswith("auto_2026-11-08"))
ck("daily once", F.daily_backup() is None)
ck("order by name time", F.list_backups()[0].name in (nb.name, "before_1.5") and not any(p.name.startswith(".") for p in F.list_backups()))
# новая копия неполная: старые не удаляются
real = F.verify_backup; F.verify_backup = lambda p: (False, "x"); F.make_backup("auto", 3); F.verify_backup = real; ck("no rotation if bad", len(list(B.glob("auto_*"))) >= 14)
# ---- восстановление и ключи
a.s.style = "старый"; a.s.save(); b = F.make_backup("manual"); d = json.loads((b / "settings.json").read_text(encoding="utf-8"))
a.s.style = "новый"; a.s.cloud_key = "sk-NEWkeyNEWkeyNEWkey1234567"; a.s.enabled = False; a.s.save(); F.restore_backup(b)
s2 = c.Settings.load(); ck("restore brings back", s2.style == "старый" and s2.cloud_key == KEY)
d["cloud_key"] = "dpapi:" + "QUJD" * 20; d["api_hash"] = ""; (b / "settings.json").write_text(json.dumps(d), encoding="utf-8"); (b / F.MANIFEST).unlink()
F.restore_backup(b); s2 = c.Settings.load(); ck("foreign key keeps mine", s2.cloud_key == KEY and s2.api_hash == HASH and not s2.lost)
raw = (D_ / "settings.json").read_text(encoding="utf-8"); ck("still sealed", KEY not in raw and HASH not in raw)
d["cloud_key"] = "plain-old-key-1234567"; (b / "settings.json").write_text(json.dumps(d), encoding="utf-8"); F.restore_backup(b)
ck("plain from old copy gets sealed", "plain-old-key" not in (D_ / "settings.json").read_text(encoding="utf-8") and c.Settings.load().cloud_key == "plain-old-key-1234567")
d["enabled"] = True; d["confirm_mode"] = False; (b / "settings.json").write_text(json.dumps(d), encoding="utf-8"); F.restore_backup(b); s2 = c.Settings.load(); ck("copy can't switch on", not s2.enabled and s2.confirm_mode)
shutil.rmtree(b)
# ---- диагностика
ck("newer", D.newer_model("qwen2.5:7b", ["qwen2.5:7b", "qwen3.5:4b", "qwen3.5:9b", "bge-m3"]) == "qwen3.5:4b" and D.newer_model("qwen3.5:4b", ["qwen2.5:7b"]) == "" and D.newer_model("x", ["y"]) == "")
a = make(cloud_key=KEY, confirm_mode=True, model="qwen2.5:7b", cloud_model="claude-haiku-5-5"); a.s.save(); calls_ = []
a.cloud.chat = lambda *x, **k: calls_.append(x); a.ollama.chat = lambda *x, **k: calls_.append(x)
a.cloud.models = lambda: ["claude-haiku-5-5"]; a.ollama.version = lambda: "0.9"; a.ollama.models = lambda: ["qwen2.5:7b", "qwen3.5:4b", "bge-m3:latest"]; a.media.vision_model = lambda: "qwen3.5:4b"
jobs = []; media.run_worker = lambda j, t: jobs.append(j["kind"]) or {"ok": True, "whisper": True, "cuda": 0}; media.model_ready = lambda m: True
a.f["media"].update(voice=True, ocr=True)
def rows():
    return {r[0]: r for r in asyncio.run(D.run(a))}
snap = lambda: {str(p): hashlib.md5(p.read_bytes()).hexdigest() for p in D_.rglob("*") if p.is_file() and "media_tmp" not in str(p)}
sp = D_ / "tg_agent_session.session"; sp.unlink(); q = sqlite3.connect(sp); q.execute("create table sessions(auth_key blob)"); q.execute("insert into sessions values(?)", (b"x" * 256,)); q.commit(); q.close()
sent.clear(); s0 = snap(); r = rows()
ck("nothing changed", snap() == s0 and not sent and not calls_)
ck("all fine: " + str([x for x in r.values() if x[1] != "ok"]), {x[0] for x in r.values() if x[1] != "ok"} == {"Модель новее"})
ck("model button", r["Модель новее"][4] == "model:qwen3.5:4b" and a.s.model == "qwen2.5:7b" and "более новая" in r["Модель новее"][2])
need = {"Облако", "Ollama", "Запасная модель", "Голосовые", "Текст с картинок", "Вход в Telegram", "Связь с Telegram", "Место на диске", "Папка данных", "Секреты", "Резервные копии", "Файлы настроек", "Зрение", "Режим"}
ck(f"all checks {need - set(r)}", need <= set(r)); ck("worker kinds", set(jobs) == {"probe", "ocr"})
t = D.text(list(r.values())); ck("text", "Обратить внимание: 1" in t and KEY not in t and "⚠ Модель новее" in t.split("\n")[1])
def one(name, st, part=""):
    x = rows().get(name); ck(f"{name} {st}: {x}", bool(x) and x[1] == st and part in x[2] + x[3] and (st == "ok" or x[3]))
sp.write_bytes(b"garbage" * 100); one("Вход в Telegram", "bad", "поврежд"); sp.unlink(); one("Вход в Telegram", "bad", "нет")
sp.with_name(sp.name + ".dpapi").write_bytes(b"1"); one("Вход в Telegram", "ok", "зашифрован"); sp.with_name(sp.name + ".dpapi").unlink()
q = sqlite3.connect(sp); q.execute("create table sessions(auth_key blob)"); q.commit(); one("Вход в Telegram", "bad", "не выполнен")
q.execute("begin exclusive"); one("Вход в Telegram", "ok", "занят"); q.rollback(); q.close()
a.cloud.models = lambda: ["other"]; one("Облако", "warn", "в списке нет")
def boom(): raise RuntimeError("неверный ключ")
a.cloud.models = boom; one("Облако", "bad", "неверный ключ"); a.s.cloud_key = ""; one("Облако", "bad", "нет ключа"); a.s.cloud_key = KEY; a.s.cloud_on = False; one("Облако", "ok", "выключено"); a.s.cloud_on = True
a.cloud.models = lambda: ["claude-haiku-5-5"]; a.cloud.usage = lambda: (600, 1); one("Облако", "warn", "исчерпан"); a.cloud.usage = lambda: (1, 1)
a.ollama.version = lambda: None; one("Ollama", "bad", "не запущена"); a.ollama.version = lambda: "1"
a.ollama.models = lambda: ["qwen3.5:4b"]; one("Запасная модель", "bad", "не скачана"); one("Память стиля", "warn")
a.media.vision_model = lambda: ""; one("Зрение", "warn")
media.model_ready = lambda m: False; one("Голосовые", "bad", "не скачана"); media.model_ready = lambda m: True
media.run_worker = lambda j, t: {"ok": False, "error": "x"}; one("Голосовые", "bad", "не загрузилась"); one("Текст с картинок", "bad", "OCR")
media.run_worker = lambda j, t: {"ok": True, "whisper": True, "cuda": 0}; a.f["media"]["device"] = "gpu"; one("Видеокарта", "warn"); a.f["media"]["device"] = "cpu"
(D_ / "kb.json").write_text("{bad"); one("Файлы настроек", "bad", "kb.json"); ck("didn't fix", (D_ / "kb.json").read_text() == "{bad"); F.save_json(D_ / "kb.json", [])
ru = shutil.disk_usage; shutil.disk_usage = lambda p: types.SimpleNamespace(free=10 ** 8); one("Место на диске", "bad", "0.1"); shutil.disk_usage = ru
a.s.lost = {"cloud_key": "dpapi:x"}; one("Секреты", "bad", "cloud_key"); a.s.lost = {}
x = json.loads((D_ / "settings.json").read_text(encoding="utf-8")); x["cloud_key"] = KEY; (D_ / "settings.json").write_text(json.dumps(x), encoding="utf-8"); one("Секреты", "warn", "открытым"); a.s.save()
x = B / "before_1.5" / "settings.json"; x.write_text(json.dumps({"cloud_key": KEY})); one("Секреты", "warn", "копиях: 1"); ck("protect", V.protect_copies(B) == 1 and KEY not in x.read_text() and V.unseal(json.loads(x.read_text())["cloud_key"]) == KEY); one("Секреты", "ok")
real = V.available; V.available = lambda: False; one("Секреты", "bad", "недоступна"); V.available = real
a.s.confirm_mode = False; one("Режим", "warn", "отвечать сам"); a.s.confirm_mode = True
a.client.is_connected = lambda: False; one("Связь с Telegram", "bad"); a.running = False; one("Связь с Telegram", "ok", "выключен"); a.running = True; a.client = Cl()
shutil.rmtree(B); one("Резервные копии", "warn", "копий нет")
def die(*x): raise ValueError("странное")
a.media.vision_model = die; ck("one crash does not kill all", len(rows()) > 8 and rows()["Ollama"][2].startswith("проверка не удалась")); a.media.vision_model = lambda: "q"
# ---- команда: владельцу ответ, чужому тишина
ck("parsed", C.by_command("/doctor", a.f["call"]) == ("doctor", "") and "/doctor" in C.HELP)
sent.clear(); run(a, E("/doctor", sender=7)); ck("stranger silent", not sent and not a.drafts)
txt = asyncio.run(a.control_cmd("doctor")); ck("owner gets", "✅" in txt and KEY not in txt)
done()
