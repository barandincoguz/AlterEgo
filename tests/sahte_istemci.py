"""Freefall istemcisini taklit eden gerçek süreç: kare ve öğe tablosu yollar, komutları uygular, senaryoya göre bozulur.
Kullanım: sahte_istemci.py <port> <klasör>. klasör/senaryo.json: açılış başına bir senaryo (sonuncusu yinelenir).
Uygulamanın durumu klasör/uygulama.json içindedir: istemci ölse de kalır, gerçek uygulamadaki gibi."""
import io, json, os, signal, struct, sys, time
from pathlib import Path
from PIL import Image
from websockets.exceptions import ConnectionClosed
from websockets.sync.client import connect

port, d = int(sys.argv[1]), Path(sys.argv[2])
G, Y = 128, 96
with open(d / "acilis", "a") as f:
    f.write(f"{os.getpid()}\n")
sira = len((d / "acilis").read_text().split())
senaryolar = json.loads((d / "senaryo.json").read_text())
ad, _, n = senaryolar[min(sira, len(senaryolar)) - 1].partition(":")
n = int(n or 0)


def ol():
    os.kill(os.getpid(), signal.SIGKILL)


def gunluk(s):
    print(f"[  0.10] {s}", flush=True)


if ad == "baslarken_ol":
    sys.exit(3)
if ad == "asili_kal":
    time.sleep(60)
uyg = json.loads((d / "uygulama.json").read_text())
ws = connect(f"ws://127.0.0.1:{port}/v1/session", max_size=None)
yolla = lambda tur, **v: ws.send(json.dumps({"type": tur, "data": v}))
yolla("session.create", mode="background", modes=["dry-run", "background"], target_app="FixtureApp", capture="app",
      capabilities=["ax.elements"], platform="macos")
if ad == "baglanip_ol":
    time.sleep(.2)
    ol()
if ad == "izin_yok":
    gunluk("error capture_start: Check Screen Recording permission")
kare_no, komut_no, gorulen, son_kare = 0, 0, set(), 0.0


def kare():
    global kare_no, son_kare
    kare_no, son_kare = kare_no + 1, time.monotonic()
    b = io.BytesIO()
    renk = 20 + (uyg["adim"] * 45) % 200
    Image.new("RGB", (G, Y), (renk, 255 - renk, 120)).save(b, "JPEG")
    ws.send(struct.pack(">BdI", 1, time.monotonic(), kare_no) + b.getvalue())
    yolla("media.frame.meta", seq=kare_no, display=1)
    yolla("ax.elements", table=f"t{kare_no}", frame_seq=kare_no, frame=[G, Y], elements=[
        dict(n=1, role="AXTextField", placeholder="Search", id="search-field", x=4, y=10, w=80, h=16, value=uyg["alan"]),
        dict(n=2, role="AXButton", title="Search", id="search-button", x=90, y=10, w=30, h=16),
        dict(n=3, role="AXButton", title="Send", id="send-button", x=4, y=60, w=30, h=16),
        dict(n=4, role="AXStaticText", value=uyg["sonuc"], id="result-label", x=4, y=34, w=80, h=14)])


def uygula(satir):
    if satir.startswith("type #1 "):
        uyg["alan"] = json.loads(satir[8:])
    elif satir == "press #2":
        uyg["sonuc"] = f"Results for {uyg['alan']}"
    elif satir == "press #3":
        uyg["gonderilen"] += 1
    uyg["adim"] += 1
    (d / "uygulama.json").write_text(json.dumps(uyg))


try:
    kareler_acik = ad != "izin_yok"
    while True:
        if kareler_acik and time.monotonic() - son_kare > .2:
            kare()
        try:
            m = json.loads(ws.recv(timeout=.05))
        except TimeoutError:
            continue
        if m["type"] == "computer.label.updated" and m["data"].get("label") == "Waiting for you" and ad == "sorarken_ol":
            time.sleep(.2)
            ol()
        if m["type"] != "computer.commands":
            continue
        for k in m["data"]["cmds"]:
            komut_no += 1
            with open(d / "komutlar", "a") as f:
                f.write(json.dumps([sira, k["line"]]) + "\n")
            uygula(k["line"])
            if ad == "yanitsiz_ol" and komut_no == n:
                ol()  # komut uygulandı ama onayı gitmedi
            if ad == "devral" and komut_no == n:
                gunluk("nack user-input cmds=[] released=[]")
                sys.exit(3)
            yolla("computer.command.results", results=[dict(cmd_id=k["cmd_id"], at=time.monotonic(), ok=True)])
            if ad == "ol" and komut_no == n:
                ol()
            if kareler_acik:
                time.sleep(.05)
                kare()
            if komut_no == n:
                if ad == "don":
                    os.kill(os.getpid(), signal.SIGSTOP)
                if ad == "kare_kes":
                    kareler_acik = False
except ConnectionClosed:
    sys.exit(3)
