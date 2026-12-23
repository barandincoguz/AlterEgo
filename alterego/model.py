"""Yerel model sunucusu (oMLX): alterego model baslat | durdur | durum.

Sunucu sandbox-exec içinde çalışır: ağa yalnız 127.0.0.1 üzerinden çıkabilir, HF çevrimdışıdır,
anahtarsız istek reddedilir. Her başlatmada ayarlar yeniden yazılır (sunucu yönetici anahtarları rastgele).
"""
import contextlib, fcntl, hashlib, json, os, secrets, signal, socket, subprocess, threading, time
from pathlib import Path
from . import ayar

RT = ayar.RUNTIME
PR, ST = RT / "private", RT / "state"
CLI = ayar.OMLX_APP / "Contents/MacOS/omlx-cli"
MODELLER = RT / "llm"
PID = ST / "omlx.pid"
PORT = 18588
BAGLAM = 32768
PROFILLER = {"hizli": "low", "genel": "high", "derin": "xhigh"}
ORNEKLEME = dict(temperature=1.0, top_p=.95, top_k=20, min_p=0, presence_penalty=0, repetition_penalty=1.0)


def _yaz(p, x):
    p = Path(p)
    tmp = p.with_suffix(".new")
    tmp.write_text(json.dumps(x, ensure_ascii=False, indent=2))
    os.chmod(tmp, 0o600)
    os.replace(tmp, p)


_kilit_durum = threading.local()


@contextlib.contextmanager
def _kilit():
    derinlik = getattr(_kilit_durum, "derinlik", 0)
    if derinlik:
        _kilit_durum.derinlik = derinlik + 1
        try:
            yield
        finally:
            _kilit_durum.derinlik = derinlik
        return
    ST.mkdir(parents=True, exist_ok=True, mode=0o700)
    with open(ST / "model.lck", "a+") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        _kilit_durum.derinlik = 1
        try:
            yield
        finally:
            _kilit_durum.derinlik = 0
            fcntl.flock(f, fcntl.LOCK_UN)


def sandbox_profili():
    return "\n".join([
        "(version 1)", "(allow default)", "(deny network*)",
        '(allow network-bind (local ip "localhost:*"))',
        '(allow network-inbound (local ip "localhost:*"))',
        '(allow network-outbound (remote ip "localhost:*"))',
        "(allow network* (local unix-socket) (remote unix-socket))",
        f'(deny file-write* (subpath "{PR / "omlx/cache/vision_features"}"))', ""])


def ortam():
    ev = PR / "home"
    ev.mkdir(parents=True, exist_ok=True, mode=0o700)
    return dict(HOME=str(ev), PATH="/usr/bin:/bin:/usr/sbin:/sbin", LANG="en_US.UTF-8",
                TMPDIR=os.environ.get("TMPDIR", "/tmp"), PYTHONDONTWRITEBYTECODE="1", PYTHONNOUSERSITE="1",
                HF_HOME=str(ev / "hf"), HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1",
                OMLX_BASE_PATH=str(PR / "omlx"), NO_PROXY="127.0.0.1,localhost", DO_NOT_TRACK="1")


def denetle():
    """Model klasörü bildirimle aynı mı (boyutlar, uzak kod özetleri); bağlantı (symlink) kabul edilmez."""
    klasor = MODELLER / ayar.MODEL
    bildirim = json.loads((RT / "model-bildirimi.json").read_text())
    for ad, boyut in bildirim["boyutlar"].items():
        p = klasor / ad
        if p.is_symlink() or not p.is_file() or p.stat().st_size != boyut:
            raise SystemExit(f"Model dosyası beklenenden farklı: {ad}")
    for ad, ozet in bildirim["py"].items():
        if hashlib.sha256((klasor / ad).read_bytes()).hexdigest() != ozet:
            raise SystemExit(f"Model kodu beklenenden farklı: {ad}")
    if {p.name for p in klasor.glob("*.py")} != set(bildirim["py"]):
        raise SystemExit("Model klasöründe beklenmeyen kod dosyası var")


def yapilandir(mtp=True):
    # vision_features sandbox'ta yazmaya kapalı: klasör önceden var olmalı, yoksa model yüklenemez.
    for d in (PR, PR / "omlx", PR / "omlx/cache/vision_features", ST):
        d.mkdir(parents=True, exist_ok=True, mode=0o700)
    istemci = PR / "client"
    if not istemci.exists():
        istemci.write_text(secrets.token_urlsafe(32))
        os.chmod(istemci, 0o600)
    auth = dict(api_key=secrets.token_urlsafe(42), secret_key=secrets.token_urlsafe(42),
                sub_keys=[dict(key=istemci.read_text().strip(), name="AlterEgo", created_at="2026-12-21T00:00:00Z")],
                skip_api_key_verification=False, allow_unauthenticated_inference=False)
    conf = dict(version="1.0",
                server=dict(host="127.0.0.1", port=PORT, log_level="info", cors_origins=[f"http://127.0.0.1:{PORT}"],
                            gpu_keep_warm_interval=0, auto_start_on_launch=False),
                model=dict(model_dirs=[str(MODELLER)], model_fallback=False, single_model_mode=True),
                scheduler=dict(max_concurrent_requests=1),
                cache=dict(enabled=True, hot_cache_only=True, hot_cache_max_size="1GB", hot_cache_write_through=False),
                # "balanced" 48 GB'lık Mac'te modelden sonra istek başına birkaç yüz MB bırakıyor ve Chrome büyüyünce
                # istekleri reddediyordu. "aggressive" işletim sistemine ~1,5 GB ayırır; Metal sınırı aynen geçerli.
                memory=dict(prefill_memory_guard=True, memory_guard_tier="aggressive"),
                auth=auth, logging=dict(save_to_disk=False), usage=dict(usage_history=False), mcp=dict(expose_tools=False),
                sampling=dict(max_context_window=BAGLAM, max_tokens=4096),
                integrations=dict(transformers_engine_enabled=False, markitdown_enabled=False))
    _yaz(PR / "omlx/settings.json", conf)
    m = dict(**ORNEKLEME, max_context_window=BAGLAM, max_tokens=4096, force_sampling=False, cache_reasoning_output=False,
             preserve_thinking=False, trust_remote_code=False, skip_vision_encoder=False, qwen4_ple_ssd_offload=True,
             moe_expert_offload_enabled=False, mtp_enabled=mtp, vlm_mtp_enabled=False, dflash_enabled=False,
             specprefill_enabled=False, turboquant_kv_enabled=False, a8_prefill_enabled=False,
             activation_fp16_enabled=False, is_default=True, is_pinned=False)
    _yaz(PR / "omlx/model_settings.json", dict(version=4, models={ayar.MODEL: m}))
    an = "2026-12-21T00:00:00+00:00"
    profiller = {k: dict(name=k, api_name=k, display_name=etiket, created_at=an, updated_at=an, expose_as_model=True,
                         settings=dict(**ORNEKLEME, chat_template_kwargs=dict(reasoning_effort=PROFILLER[k])))
                 for k, etiket in zip(PROFILLER, ["Hızlı", "Genel", "Derin"])}
    _yaz(PR / "omlx/model_profiles.json", dict(version=3, profiles={ayar.MODEL: profiller}))
    (ST / "local.sb").write_text(sandbox_profili())


def _baslangic(pid):
    r = subprocess.run(["ps", "-p", str(pid), "-o", "lstart="], capture_output=True, text=True, timeout=3)
    return r.stdout.strip()


def _komut(pid):
    r = subprocess.run(["ps", "-p", str(pid), "-o", "comm="], capture_output=True, text=True, timeout=3)
    return r.stdout.strip()


def calisiyor():
    """Bu kurulumun başlattığı sunucu çalışıyorsa PID'i (PID yeniden kullanımına karşı başlangıç zamanıyla)."""
    try:
        x = json.loads(PID.read_text())
        return x["pid"] if x["baslangic"] and _baslangic(x["pid"]) == x["baslangic"] else None
    except Exception:
        return None


def _port_dolu():
    with socket.socket() as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind(("127.0.0.1", PORT))
            return False
        except OSError:
            return True


def _hazir_mi(h, surec):
    import httpx
    try:
        r = h.get(ayar.OMLX + "/models", timeout=2)
    except httpx.HTTPError:
        return False
    if r.status_code not in (401, 403):
        surec.terminate()
        raise SystemExit("Anahtarsız erişim reddedilmedi; sunucu durduruldu")
    try:
        r = h.get(ayar.OMLX + "/models", headers={"Authorization": "Bearer " + ayar.anahtar()}, timeout=4)
        r.raise_for_status()
    except httpx.HTTPError:
        return False
    kimlikler = [x["id"] for x in r.json()["data"]]
    return ayar.MODEL in kimlikler and all(f"{ayar.MODEL}:{p}" in kimlikler for p in PROFILLER)


def baslat():
    import httpx
    with _kilit():
        if calisiyor():
            return "Model zaten çalışıyor."
        if _port_dolu():
            raise SystemExit(f"127.0.0.1:{PORT} başka bir süreçte (eski bir sürüm mü açık?). Önce onu kapatın.")
        if not CLI.exists():
            raise SystemExit(f"oMLX bulunamadı: {CLI}")
        denetle()
        yapilandir()
        surec = subprocess.Popen(["/usr/bin/sandbox-exec", "-f", str(ST / "local.sb"), str(CLI), "serve",
                                  "--base-path", str(PR / "omlx")], env=ortam(), cwd=RT, stdin=subprocess.DEVNULL,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        _yaz(PID, dict(pid=surec.pid, baslangic=_baslangic(surec.pid)))
        with httpx.Client(trust_env=False) as h:
            for _ in range(240):
                time.sleep(.5)
                if surec.poll() is not None:
                    PID.unlink(missing_ok=True)
                    raise SystemExit("oMLX açılamadı")
                if _hazir_mi(h, surec):
                    return "Model hazır."
        surec.terminate()
        PID.unlink(missing_ok=True)
        raise SystemExit("Model 2 dakikada hazır olmadı")


def durdur():
    with _kilit():
        pid = calisiyor()
        if pid:
            os.kill(pid, signal.SIGTERM)
            for _ in range(90):
                time.sleep(.5)
                if not calisiyor():
                    break
            else:
                raise SystemExit("Model 45 sn içinde durmadı")
        PID.unlink(missing_ok=True)
        return "Model durduruldu." if pid else "Model zaten kapalı."


def durum():
    pid = calisiyor()
    return f"Model çalışıyor (PID {pid}, {_komut(pid)})." if pid else "Model kapalı."


# ---------- bulut modeli seçiliyken: gerektiğinde aç, boşta kapat (yaklaşık 22 GB) ----------
def _yedek():
    """Bu dosya varsa model yalnız yedek olarak açıktır; değişiklik zamanı son kullanımdır."""
    return ST / "yedek"


def ayakta():
    import httpx
    try:
        return httpx.get(ayar.OMLX + "/models", headers={"Authorization": "Bearer " + ayar.anahtar()}, timeout=2, trust_env=False).status_code == 200
    except (httpx.HTTPError, OSError):
        return False


def bosta_birak():
    ST.mkdir(parents=True, exist_ok=True, mode=0o700)
    _yedek().touch()


def kullanildi():
    with contextlib.suppress(FileNotFoundError):
        os.utime(_yedek())


def hazirla(olay=None, bildir=None, sure=130):
    """Model yanıt verene kadar bekler, kapalıysa başlatır. `olay` kurulursa hemen döner. Açılamazsa RuntimeError."""
    if ayakta():
        return kullanildi()
    if bildir:
        bildir()
    bosta_birak()
    sonuc = []

    def ac():
        try:
            baslat()
        except BaseException as e:  # baslat() nedeni SystemExit ile bildirir
            sonuc.append(str(e) or type(e).__name__)
    threading.Thread(target=ac, daemon=True).start()
    son = time.monotonic() + sure
    while time.monotonic() < son and not (olay and olay.is_set()):
        if sonuc:
            raise RuntimeError(sonuc[0])
        if ayakta():
            return kullanildi()
        time.sleep(.2)
    if not (olay and olay.is_set()):
        raise RuntimeError("Model zamanında hazır olmadı")


def bosta_kapat(sure=600):
    """Yalnız yedek için açık kalmış modeli kapatır; kullanıcının kendi seçtiği Qwen4'e dokunmaz."""
    from . import saglayici
    if not _yedek().exists():
        return False
    with _kilit():
        try:
            son = _yedek().stat().st_mtime
        except FileNotFoundError:
            return False
        if not saglayici.secim().bulut:
            _yedek().unlink(missing_ok=True)
            return False
        if time.time() - son < sure:
            return False
        durdur()
        _yedek().unlink(missing_ok=True)
        return True


def acilista():
    from . import saglayici
    s = saglayici.secim()
    return f"{s.baslik} seçili; Qwen4 gerekince açılır." if s.bulut else baslat()
