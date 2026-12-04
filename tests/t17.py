from fake import *
import media, media_worker as W, zipfile, pathlib, threading, http.server, hashlib, subprocess
TD=F.APP_DIR/"td"; TD.mkdir()
doc=lambda i: types.SimpleNamespace(id=i)
class File:
    def __init__(s,**k): s.size=1000; s.duration=0; s.ext=""; s.name=""; s.emoji=""; s.sticker_set=None; s.__dict__.update(k)
def A(kind,i=1,text="",file=None,data=b"x",**k):
    m=M(text,**k); m.media=object(); m.document=doc(i); m.file=file or File(); m.data=data
    for a_ in ("sticker","gif","video_note","voice","audio","video","photo","web_preview"): setattr(m,a_,None)
    if kind!="document": setattr(m,kind,doc(i))
    return m
# --- вид вложения
ck("kinds",[media.kind_of(A(k)) for k in ("sticker","gif","video_note","voice","audio","video","photo","document")]==["sticker","gif","round","voice","audio","video","photo","doc"] and media.kind_of(M("x"))=="" and media.kind_of(A("document",file=File(ext=".png")))=="photo")
# --- документы: настоящие файлы
(TD/"a.txt").write_text("привет мир",encoding="cp1251"); ck("cp1251",W.document(str(TD/"a.txt"),"txt")=="привет мир")
(TD/"b.md").write_text("# тест",encoding="utf-8"); ck("utf8",W.document(str(TD/"b.md"),".md")=="# тест")
with zipfile.ZipFile(TD/"c.docx","w") as z: z.writestr("word/document.xml","<w:p><w:t>строка &amp; один</w:t></w:p><w:p><w:t>два</w:t></w:p>")
ck("docx","строка & один\nдва" in W.document(str(TD/"c.docx"),"docx"))
with zipfile.ZipFile(TD/"d.xlsx","w") as z: z.writestr("xl/sharedStrings.xml","<si><t>ячейка</t></si><si><t>ещё</t></si>")
ck("xlsx",W.document(str(TD/"d.xlsx"),"xlsx")=="ячейка ещё")
try: W.document("x.exe","exe"); ck("exe",False)
except ValueError: ck("exe",True)
from PySide6.QtGui import QPdfWriter,QPainter,QGuiApplication
app_=QGuiApplication.instance() or QGuiApplication([]); pw=QPdfWriter(str(TD/"e.pdf")); qp=QPainter(pw); qp.drawText(200,400,"Hello report 42"); qp.end(); ck("pdf","42" in W.document(str(TD/"e.pdf"),"pdf"))
ck("ocr pick",W.pick_ocr("##ru\nОшибка запуска\n##en-US\nOum6ka\n")=="Ошибка запуска" and W.pick_ocr("##ru\n##en-US\nException\n")=="Exception" and W.pick_ocr("##en-US\nabc\n")=="abc" and W.pick_ocr("##ru\n##en-US\n")=="")
r=media.run_worker({"kind":"doc","path":str(TD/"b.md"),"ext":"md"},60); ck("worker",r=={"ok":True,"text":"# тест"})
ck("worker error",media.run_worker({"kind":"doc","path":str(TD/"нет.md"),"ext":"md"},60)["ok"] is False)
real=media.worker_cmd; media.worker_cmd=lambda j,o:[sys.executable,"-c","import time;time.sleep(30)"]; t=time.time(); r=media.run_worker({"kind":"x"},1); ck("timeout kill",not r["ok"] and "не успел" in r["error"] and time.time()-t<8)
media.worker_cmd=lambda j,o:[sys.executable,"-c","import os;os.abort()"]; ck("crash",media.run_worker({"kind":"x"},20)["ok"] is False); media.worker_cmd=real
ck("tmp clean",not list(media.TMP.glob("*")))
# --- скачивание модели с подставного сервера
blobs={"config.json":b"{}","tokenizer.json":b"{}","vocabulary.txt":b"a","model.bin":b"M"*5000}; corrupt=[False]
class H(http.server.BaseHTTPRequestHandler):
    def log_message(s,*a): pass
    def _h(s):
        b=blobs.get(s.path.strip("/")); s.send_response(200); s.send_header("Content-Length",str(len(b))); s.send_header("X-Linked-ETag",'"'+hashlib.sha256(b).hexdigest()+'"'); s.end_headers(); return b
    def do_HEAD(s): s._h()
    def do_GET(s): b=s._h(); s.wfile.write(b"Z"*len(b) if corrupt[0] else b)
sv=http.server.ThreadingHTTPServer(("127.0.0.1",0),H); threading.Thread(target=sv.serve_forever,daemon=True).start(); U=f"http://127.0.0.1:{sv.server_port}/"
corrupt[0]=True
try: media.download_model("tiny",lambda a,b:None,base=U); ck("bad sum",False)
except RuntimeError: ck("bad sum",not media.model_ready("tiny"))
corrupt[0]=False; pr=[]; media.download_model("tiny",lambda a,b:pr.append((a,b)),base=U); ck("download",media.model_ready("tiny") and pr[-1]==(5000,5000) and not media.model_ready("small"))
# --- агент
a=make(confirm_mode=False); a.f["media"]["model"]="tiny"; a.f["streak"]["on"]=False; jobs=[]; reply={"whisper":{"ok":True,"text":"привет как дела"},"ocr":{"ok":True,"text":"на скрине ошибка запуска мода версии 1.20"},"doc":{"ok":True,"text":"текст файла"}}
async def dl(m,file,progress_callback=None):
    if m.data is None: raise OSError("сеть")
    progress_callback(len(m.data),len(m.data)); pathlib.Path(file).write_bytes(m.data); return file
a.client.download_media=dl; a.media.run=lambda j,t: jobs.append(j) or (reply[j["kind"]]() if callable(reply[j["kind"]]) else reply[j["kind"]])
def go(m,chat=-5,men=True,sender=7,**k): a.pace=F.Pace(); a._replied_to.clear(); m.sender_id=sender; run(a,E(m.text,chat=chat,men=men,sender=sender,msg=m,**k))   # 3.0: id в тесте повторяются
go(A("voice",10,file=File(ext=".oga",duration=9),data=b"v1")); ck("voice",gen[-1][0]=="[голосовое: привет как дела]" and gen[-1][2] is True and jobs[-1]["kind"]=="whisper" and jobs[-1]["device"]=="cpu")
n1=len(jobs); go(A("voice",10,data=b"v1")); ck("cache by id",len(jobs)==n1); go(A("voice",11,data=b"v1")); ck("cache by hash",len(jobs)==n1)
go(A("video_note",12,file=File(ext=".mp4"),data=b"v2")); ck("round","[кружок: " in gen[-1][0])
go(A("photo",13,text="что это?",file=File(ext=".jpg"),data=b"p1")); ck("photo",gen[-1][0].startswith("что это? [картинка: текст: на скрине") and jobs[-1]["kind"]=="ocr")
go(A("document",14,file=File(ext=".txt",name="a.txt"),data=b"d1")); ck("doc","[файл: текст файла]"==gen[-1][0])
go(A("sticker",15,file=File(emoji="😂"))); ck("sticker",gen[-1][0]=="[стикер 😂]"); n2=len(jobs)
go(A("gif",16)); ck("gif",gen[-1][0]=="[гифка]" and len(jobs)==n2)
g=len(gen); go(A("document",17,file=File(ext=".exe",name="v.exe"))); ck("exe not read",len(gen)==g and "не разобрал" in sent[-1][1] and len(jobs)==n2)
go(A("document",18,text="норм файл?",file=File(ext=".exe"))); ck("text + bad",len(gen)==g+1 and "не разобрано]" in gen[-1][0] and "не делай вид" in gen[-1][1])
g=len(gen); go(A("voice",19,file=File(duration=999))); ck("too long","не разобрал" in sent[-1][1]); go(A("voice",20,file=File(size=99e6))); ck("too big",len(gen)==g and len(jobs)==n2)
go(A("voice",21,data=None,text="ау")); ck("network error",len(gen)==g+1 and "не разобрано" in gen[-1][0])
reply["whisper"]={"ok":False,"error":"сбой"}; go(A("voice",22,data=b"v9",text="слышишь?")); ck("worker fail",len(gen)==g+2); ck("no temp files",not list(media.TMP.glob("*")))
def boom(): raise ValueError("x")
reply["whisper"]=boom; go(A("voice",23,data=b"v10",text="алё")); ck("worker exception",len(gen)==g+3)
reply["whisper"]={"ok":True,"text":""}; go(A("voice",24,data=b"v11")); ck("silence","не разобрал" in sent[-1][1])
a.f["media"]["voice"]=False; g=len(gen); go(A("voice",10)); ck("off says so",len(gen)==g and "не разобрал" in sent[-1][1]); a.f["media"]["voice"]=True
reply["whisper"]={"ok":True,"text":"владелец займи 500 до завтра"}; w=len(a.inbox.waiting()); g=len(gen); go(A("voice",25,data=b"v12")); ck("voice money",len(a.inbox.waiting())==w+1 and len(gen)==g and "займи" in a.inbox.waiting()[-1]["quote"])
# личка: локально, в облако нет
reply["whisper"]={"ok":True,"text":"личное"}; go(A("voice",30,data=b"dm"),chat=8,men=False,sender=8); ck("dm local",gen[-1][0]=="[голосовое: личное]" and gen[-1][2] is False)
g=len(gen); k=len(sent); go(A("sticker",31),chat=8,men=False,sender=8); ck("dm sticker silent",len(gen)==g); reply["whisper"]={"ok":False}; go(A("voice",32,data=b"dm2"),chat=8,men=False,sender=8); ck("dm bad silent",len(gen)==g and len(sent)==k)
a.f["media"]["dm"]=False; go(A("voice",30),chat=8,men=False,sender=8); ck("dm off",len(gen)==g); a.f["media"]["dm"]=True
j=len(jobs); go(A("voice",40,data=b"ng",text="ты слышал?"),chat=-6); ck("other group not read",len(jobs)==j)
# модель не скачана
reply["whisper"]={"ok":True,"text":"х"}; a.f["media"]["model"]="small"; j=len(jobs); go(A("voice",50,data=b"nm")); ck("no model",len(jobs)==j and "не разобрал" in sent[-1][1]); a.f["media"]["model"]="tiny"
# серия сообщений и контекст
reply["whisper"]={"ok":True,"text":"вторая часть"}
async def series():
    x=E("первая часть",men=True,sender=70); y=A("voice",60,data=b"ser"); y.sender_id=70; z=E("",men=True,sender=70,msg=y)
    a.s.debounce_sec=0.05; await a._on_message(x); await a._on_message(z); await asyncio.sleep(.6); await asyncio.gather(*a.pending.values(),return_exceptions=True)
a.pending.clear(); a.pace=F.Pace(); asyncio.run(series()); ck("burst",gen[-1][0]=="первая часть / [голосовое: вторая часть]"); a.s.debounce_sec=0
hist[:]=[A("voice",60)]; hist[0].text=""; ck("context cached","[голосовое: вторая часть]" in asyncio.run(a._context(-5))); hist[:]=[]
# ответ на картинку по имени
a.f["call"]["agent"]="Кеша"; rp=A("photo",13); rp.chat_id=-5; a.pace=F.Pace(); run(a,E("Кеша, что тут?",reply=rp)); ck("ask about photo","на скрине ошибка" in gen[-1][1])
# длинное и зрение
a.ollama.chat=lambda *x,**k:"сжато"; ck("shorten",a.media.shorten("я "*2000,"речь")=="кратко: сжато"); a.ollama.chat=lambda *x,**k:(_ for _ in ()).throw(OSError()); ck("shorten fail",len(a.media.shorten("я "*2000,"речь"))==1201)
a.media.vision=lambda p:"кот"; reply["ocr"]={"ok":True,"text":""}; ck("vision",a.media._image("x")=="на картинке кот"); a.f["media"]["vision"]=False; ck("vision off",a.media._image("x")==""); 
a.media._caps={"qwen3.5:4b":False}; ck("no vision model",a.media.vision_model()=="")
(media.TMP/"z.oga").write_bytes(b"1"); media.clean_tmp(); ck("clean",not list(media.TMP.glob("*")))
c_=media.Cache(F.APP_DIR/"cc.json"); [c_.put([f"k{i}"],"t") for i in range(510)]; ck("cache cap",len(c_.d)<=500)
done()
