"""Отдельный процесс для тяжёлого: распознавание речи, текст с картинки, текст из документа.

Запуск: media_worker.py задание.json ответ.json (в сборке: программа с ключом --media-worker).
Отдельный процесс нужен, чтобы зависание или сбой распознавания не задели агента: его можно просто завершить.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
import zipfile
from pathlib import Path

import ocrtext

MAX_TEXT = 20000

# текст с картинки средствами Windows: ничего скачивать не нужно, русский есть, если он установлен в системе
OCR_PS = r"""
$ErrorActionPreference='Stop'
[Console]::OutputEncoding=[Text.Encoding]::UTF8
Add-Type -AssemblyName System.Runtime.WindowsRuntime
[void][Windows.Media.Ocr.OcrEngine,Windows.Foundation,ContentType=WindowsRuntime]
[void][Windows.Graphics.Imaging.BitmapDecoder,Windows.Foundation,ContentType=WindowsRuntime]
[void][Windows.Storage.StorageFile,Windows.Foundation,ContentType=WindowsRuntime]
[void][Windows.Globalization.Language,Windows.Foundation,ContentType=WindowsRuntime]
$m=([System.WindowsRuntimeSystemExtensions].GetMethods()|?{$_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'})[0]
function Wait-Op($o,$t){$k=$m.MakeGenericMethod($t).Invoke($null,@($o));[void]$k.Wait(60000);$k.Result}
$f=Wait-Op ([Windows.Storage.StorageFile]::GetFileFromPathAsync($env:OCR_FILE)) ([Windows.Storage.StorageFile])
$s=Wait-Op ($f.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
$d=Wait-Op ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($s)) ([Windows.Graphics.Imaging.BitmapDecoder])
$x=1.0; $big=[Math]::Max($d.PixelWidth,$d.PixelHeight)
if($big -lt 1300){$x=2.0}; if($big -gt 3000){$x=3000.0/$big}
function Get-Bmp($x){
$tr=New-Object Windows.Graphics.Imaging.BitmapTransform
$tr.ScaledWidth=[uint32]($d.PixelWidth*$x); $tr.ScaledHeight=[uint32]($d.PixelHeight*$x); $tr.InterpolationMode=[Windows.Graphics.Imaging.BitmapInterpolationMode]::Cubic
Wait-Op ($d.GetSoftwareBitmapAsync([Windows.Graphics.Imaging.BitmapPixelFormat]::Bgra8,[Windows.Graphics.Imaging.BitmapAlphaMode]::Premultiplied,$tr,[Windows.Graphics.Imaging.ExifOrientationMode]::RespectExifOrientation,[Windows.Graphics.Imaging.ColorManagementMode]::DoNotColorManage)) ([Windows.Graphics.Imaging.SoftwareBitmap])
}
$ic=[Globalization.CultureInfo]::InvariantCulture
$w=New-Object System.Collections.ArrayList
function Read-Pass($e,$l,$k,$show){
 $r=Wait-Op ($e.RecognizeAsync((Get-Bmp $k))) ([Windows.Media.Ocr.OcrResult])
 if($show){"##$l"; $r.Lines|%{$_.Text}}
 [void]$w.Add("%%$l@$k"); $n=0
 foreach($q in $r.Lines){foreach($z in $q.Words){$t=$z.BoundingRect
  [void]$w.Add([string]::Format($ic,'{0}|{1:0.0}|{2:0.0}|{3:0.0}|{4:0.0}|{5}',$n,($t.X/$k),($t.Y/$k),($t.Width/$k),($t.Height/$k),$z.Text))};$n++}
}
$es=@{}
foreach($l in 'ru','en-US'){
 $lg=New-Object Windows.Globalization.Language $l
 if([Windows.Media.Ocr.OcrEngine]::IsLanguageSupported($lg)){
  $es[$l]=[Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($lg)
  Read-Pass $es[$l] $l $x $true
 }
}
if($w|?{($_ -split '\|',6)[5] -match '\d'}){
 foreach($k in SCALES){foreach($l in 'en-US','ru'){if($es[$l]){Read-Pass $es[$l] $l ($x*$k) $false}}}
}
$w
"""


OCR_PS = OCR_PS.replace("SCALES", "0.75,1.25")
DOUBT = "\n(числа прочитаны неуверенно: "


def pick_ocr(out: str) -> str:
    """Русский движок Windows читает и латиницу, поэтому он главный; английский запасной."""
    head, _, tail = (out.replace("\r", "") + "\n").partition("\n%%")
    parts = dict(re.findall(r"^##(ru|en-US)\s*\n(.*?)(?=^##|\Z)", head + "\n", re.S | re.M))
    plain = parts.get("ru", "").strip() or parts.get("en-US", "").strip()
    if tail and plain:
        try:                                                 # сверка чисел по нескольким чтениям; сбой: остаётся обычное чтение
            text, doubt = ocrtext.refine("%%" + tail)
            if text.strip():
                return text.strip() + (DOUBT + ", ".join(dict.fromkeys(doubt[:5])) + ")" if doubt else "")
        except Exception:
            pass
    return plain


def ocr(path: str) -> str:
    env = {**os.environ, "OCR_FILE": os.path.abspath(path)}
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command",
                        "& ([scriptblock]::Create([Console]::In.ReadToEnd()))"], input=OCR_PS.encode("ascii"),
                       capture_output=True, env=env, timeout=90, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    out = r.stdout.decode("utf-8", "replace")
    if "##" not in out:
        raise RuntimeError("Windows OCR: " + (r.stderr.decode("utf-8", "replace").strip()[:200] or "нет ответа"))
    return pick_ocr(out)


def load_audio(path: str):
    """Звук в 16 кГц, моно. Свой декодер: встроенный в faster-whisper не работает с новой библиотекой av."""
    import av
    import numpy as np
    out = []
    with av.open(path, mode="r") as c:
        if not c.streams.audio:
            raise ValueError("в файле нет звука")
        rs = av.AudioResampler(format="s16", layout="mono", rate=16000)
        for f in c.decode(audio=0):
            f.pts = None
            out += [g.to_ndarray() for g in rs.resample(f)]
        if out:
            out += [g.to_ndarray() for g in rs.resample(None)]
    if not out:
        raise ValueError("в файле нет звука")
    return np.concatenate(out, axis=1).reshape(-1).astype("float32") / 32768.0


_MODEL: dict = {}                                        # модель в памяти прогретого процесса


def whisper_model(job: dict):
    """(модель, устройство). В прогретом процессе вторая и следующие загрузки бесплатны."""
    key = (job["model_dir"], job.get("device", "cpu"))
    if _MODEL.get("key") == key:
        return _MODEL["m"], _MODEL["dev"]
    if job.get("dll_dir") and os.path.isdir(job["dll_dir"]):
        os.add_dll_directory(job["dll_dir"])
        os.environ["PATH"] = job["dll_dir"] + os.pathsep + os.environ["PATH"]
    from faster_whisper import WhisperModel
    dev = job.get("device", "cpu")
    try:
        m = WhisperModel(job["model_dir"], device=dev, compute_type="int8", cpu_threads=job.get("threads", 0), local_files_only=True)
    except Exception:
        if dev == "cpu":
            raise
        dev = "cpu"
        m = WhisperModel(job["model_dir"], device="cpu", compute_type="int8", local_files_only=True)
    _MODEL.update(key=key, m=m, dev=dev)
    return m, dev


def whisper(job: dict) -> dict:
    """Речь в текст. Кружок и видео: берём звуковую дорожку."""
    sound = load_audio(job["path"])
    t0 = time.time()
    m, dev = whisper_model(job)
    t1 = time.time()
    lang = job.get("lang") or None
    segs, info = m.transcribe(sound, language=lang, vad_filter=True, beam_size=job.get("beam", 2),
                              condition_on_previous_text=False)
    text = " ".join(s.text.strip() for s in segs)[:MAX_TEXT].strip()
    return {"text": text, "seconds": info.duration, "device": dev, "load": round(t1 - t0, 2), "work": round(time.time() - t1, 2)}


TEXT_EXT = {"txt", "md", "csv", "tsv", "json", "log", "ini", "cfg", "toml", "yml", "yaml", "xml", "html", "htm", "py", "java", "kt", "js", "ts",
            "c", "cpp", "h", "cs", "go", "rs", "lua", "sh", "bat", "ps1", "sql", "srt", "properties", "mcmeta", "gradle"}


def _zip_text(path: str, pattern: str, tag: str) -> str:
    out, total = [], 0
    with zipfile.ZipFile(path) as z:
        for i in sorted(z.infolist(), key=lambda x: x.filename):
            if re.match(pattern, i.filename):
                total += i.file_size
                if total > 30_000_000:                       # защита от архива-бомбы
                    break
                x = z.read(i).decode("utf-8", "replace")
                if tag == "w:t":
                    x = re.sub(r"</w:p>|<w:br/>", "\n", x)
                    out.append(re.sub(r"<[^>]+>", "", re.sub(r"<w:instrText.*?</w:instrText>", "", x)))
                else:
                    out.append(" ".join(re.findall(rf"<{tag}[^>]*>([^<]*)</{tag}>", x)))
                if sum(map(len, out)) > MAX_TEXT:
                    break
    import html
    return html.unescape("\n".join(out))


def document(path: str, ext: str) -> str:
    ext = ext.lower().lstrip(".")
    if ext in TEXT_EXT:
        raw = Path(path).read_bytes()[:MAX_TEXT * 4]
        for enc in ("utf-8-sig", "cp1251"):
            try:
                t = raw.decode(enc, "strict")
                break
            except UnicodeDecodeError:
                t = raw.decode("utf-8", "replace")
        return re.sub(r"<[^>]+>", " ", t) if ext in ("html", "htm", "xml") else t
    if ext == "pdf":
        from pypdf import PdfReader
        r, out = PdfReader(path), ""
        for p in r.pages[:30]:
            out += (p.extract_text() or "") + "\n"
            if len(out) > MAX_TEXT:
                break
        return out
    if ext == "docx":
        return _zip_text(path, r"word/document\.xml$", "w:t")
    if ext == "xlsx":
        return _zip_text(path, r"xl/sharedStrings\.xml$", "t")
    if ext == "pptx":
        return _zip_text(path, r"ppt/slides/slide\d+\.xml$", "a:t")
    raise ValueError("такой файл читать не умею")


def probe() -> dict:
    """Что умеет компьютер: видна ли видеокарта для распознавания."""
    out = {"whisper": False, "cuda": 0}
    try:
        import ctranslate2
        import faster_whisper  # noqa: F401
        out["whisper"], out["cuda"] = True, ctranslate2.get_cuda_device_count()
    except Exception as e:
        out["error"] = f"{type(e).__name__}: {e}"[:200]
    return out


def run(job: dict) -> dict:
    k = job["kind"]
    if k == "whisper":
        return whisper(job)
    if k == "ocr":
        return {"text": ocr(job["path"])[:MAX_TEXT]}
    if k == "doc":
        t = document(job["path"], job.get("ext", ""))
        return {"text": re.sub(r"\n{3,}", "\n\n", re.sub(r"[ \t]+", " ", t)).strip()[:MAX_TEXT]}
    if k == "probe":
        return probe()
    raise ValueError(k)


def _alive(pid: int) -> bool:
    if os.name != "nt":
        return True
    import ctypes
    k = ctypes.windll.kernel32
    h = k.OpenProcess(0x00100000, False, pid)                # SYNCHRONIZE
    if not h:
        return False
    try:
        return k.WaitForSingleObject(h, 0) == 0x102          # ещё работает
    finally:
        k.CloseHandle(h)


def serve(folder: Path, pid: int, first: dict) -> int:
    """Прогретый процесс: держит модель речи в памяти и ждёт заданий в своей папке. Программа закрылась: выходит сам."""
    def put(name: str, out: dict):
        tmp = folder / (name + ".tmp")
        tmp.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
        tmp.replace(folder / name)
    try:
        t = time.time()
        whisper_model(first)
        put("ready", {"ok": True, "load": round(time.time() - t, 2)})
    except BaseException as e:
        put("ready", {"ok": False, "error": f"{type(e).__name__}: {e}"[:300]})
        return 1
    last = 0.0
    while folder.exists() and not (folder / "stop").exists():
        for j in sorted(folder.glob("*.job")):
            try:
                job = json.loads(j.read_text(encoding="utf-8"))
                j.unlink(missing_ok=True)
                out = {"ok": True, **run(job)}
            except BaseException as e:
                j.unlink(missing_ok=True)
                out = {"ok": False, "error": f"{type(e).__name__}: {e}"[:300]}
            put(j.stem + ".out", out)
        if time.time() - last > 2:
            last = time.time()
            if not _alive(pid):
                break
        time.sleep(0.05)
    return 0


def main(argv: list[str]) -> int:
    job_f, out_f = argv[:2]
    try:                                                     # не мешаем играм и остальным программам
        import ctypes
        ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(), 0x4000)
    except Exception:
        pass
    if job_f == "serve":
        d = Path(out_f)
        return serve(d, int(argv[2]), json.loads((d / "first.json").read_text(encoding="utf-8")))
    try:
        out = {"ok": True, **run(json.loads(Path(job_f).read_text(encoding="utf-8")))}
    except BaseException as e:
        out = {"ok": False, "error": f"{type(e).__name__}: {e}"[:300]}
    Path(out_f).write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
