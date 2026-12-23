"""Gözlemlenebilirlik: OpenTelemetry ile iz (trace), olay günlüğü (log) ve ölçü (metric).

Kodun geri kalanı yalnız `span()` ve `olay()` kullanır. OTel SDK'sı `kur()` ile takılır; takılmadıysa (test, izleme
kapalı) aynı çağrılar etkisizdir. Olaylar ayrıca her zaman yerel JSONL dosyasına yazılır: Docker kapalıyken de hata
ayıklanabilir. Yığın: izleme/compose.yaml (Grafana + Loki + Tempo + Prometheus), yönetimi: izleme_servis.py.

Gizlilik: istek/yanıt metni, araç argümanı, ekrana yazılan metin ve ekran görüntüsü hiçbir sinyale girmez. Yalnız adlar,
süreler, durumlar, token sayıları ve `guvenli()` ile maskelenmiş hata metni kaydedilir."""
import contextlib, contextvars, datetime as dt, fcntl, inspect, json, logging, os, re, socket, threading, time, urllib.parse
from opentelemetry import logs, metrics, trace
from opentelemetry.trace import SpanKind, Status, StatusCode
from . import ayar

UC = os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT") or f"http://127.0.0.1:{os.environ.get('ALTEREGO_OTLP_PORT', '18318')}"
PANO = f"http://127.0.0.1:{os.environ.get('ALTEREGO_GRAFANA_PORT', '18300')}"
# Uygulamadaki "Hata izini aç" bağlantısı: görev kimliği = iz kimliği.
IZ_ADRESI = PANO + ("/explore?schemaVersion=1&panes=%7B%22a%22:%7B%22datasource%22:%22tempo%22,%22queries%22:%5B%7B%22refId%22:%22A%22,"
                    "%22datasource%22:%7B%22type%22:%22tempo%22,%22uid%22:%22tempo%22%7D,%22queryType%22:%22traceql%22,"
                    "%22query%22:%22{gorev}%22%7D%5D%7D%7D")
SAKLA_GUN = 30
GOREV = contextvars.ContextVar("alterego_gorev", default=None)
TURLER = {"ic": SpanKind.INTERNAL, "istemci": SpanKind.CLIENT, "sunucu": SpanKind.SERVER}
_saglayicilar = []
_dosya_kilidi = threading.Lock()


# ---- Sinyaller ----
def guvenli(metin, n=240):
    """Hata metnini kayda uygun hâle getirir: sır varsa tümü, yoksa e-posta, URL yolu, ev dizini ve uzun sayılar gizlenir."""
    from .hafiza import gizli_mi
    from .izin import temiz
    m = str(metin or "")
    if gizli_mi(m):
        return "[gizlendi]"
    m = re.sub(r"(?i)\bBasic\s+[A-Za-z0-9+/=]{8,}", "Basic <gizli>", m)
    m = re.sub(r"(https?://)[^/@\s\"']+@([^/\s\"']+)[^\s\"']*", r"\1<kimlik>@\2/…", m)
    m = re.sub(r"(https?://[^/\s\"']+)[^\s\"']*", r"\1/…", m)
    m = re.sub(r"[\w.+-]+@[\w-]+\.[\w.]+", "<e-posta>", m).replace(str(ayar.HOME), "~")
    return temiz(re.sub(r"\d{6,}", "<sayı>", m), n)


def _nitelik(alan):
    return {k: (v if isinstance(v, (bool, int, float, str)) else ",".join(map(str, v)) if isinstance(v, (list, tuple, set)) else str(v))
            for k, v in alan.items() if v is not None}


@contextlib.contextmanager
def span(ad, tur="ic", **alan):
    """Geçerli bağlamda bir iz adımı. İptal hata sayılmaz; istisnanın yalnız türü ve maskelenmiş metni yazılır."""
    with trace.get_tracer("alterego").start_as_current_span(
            ad, kind=TURLER[tur], attributes=_nitelik(alan), record_exception=False, set_status_on_exception=False) as s:
        try:
            yield s
        except BaseException as e:
            if type(e).__name__ in ("Iptal", "CancelledError", "KeyboardInterrupt"):
                s.set_attribute("alterego.iptal", True)
            else:
                hata(s, e)
            raise


def hata(s, e):
    s.set_attribute("error.type", type(e).__name__ if isinstance(e, BaseException) else "hata")
    s.set_status(Status(StatusCode.ERROR, guvenli(e)))


def iz_kimligi():
    """Etkin izin kimliği (32 onaltılık hane) ya da None. Görev kimliği olarak da kullanılır: arayüz → iz bağlantısı."""
    c = trace.get_current_span().get_span_context()
    return format(c.trace_id, "032x") if c.is_valid else None


def _kirp(v, n=400):
    if isinstance(v, str):
        return v[:n]
    if isinstance(v, dict):
        return {k: _kirp(x, n) for k, x in list(v.items())[:50]}
    if isinstance(v, (list, tuple)):
        return [_kirp(x, n) for x in v[:50]]
    return v


def olay(ad, seviye="info", /, **alan):
    """Yapılandırılmış olay: yerel JSONL dosyası + (SDK takılıysa) Loki. Etkin ize ve göreve kendiliğinden bağlanır."""
    alan = {k: v for k, v in alan.items() if v is not None}
    alan.setdefault("gorev", GOREV.get())
    try:
        d = ayar.EV / "iz"
        d.mkdir(exist_ok=True, mode=0o700)
        kayit = {"t": round(time.time(), 2), "olay": _kirp(str(ad), 120),
                 **({"seviye": seviye} if seviye != "info" else {}),
                 **{k: _kirp(v) for k, v in alan.items()}}
        satir = json.dumps(kayit, ensure_ascii=False, default=str)
        with _dosya_kilidi, open(d / f"{dt.date.today()}.jsonl", "a", encoding="utf-8") as f:
            fcntl.flock(f.fileno(), fcntl.LOCK_EX)
            try:
                f.write(satir + "\n")
                f.flush()
            finally:
                fcntl.flock(f.fileno(), fcntl.LOCK_UN)
    except OSError:
        pass
    n = _nitelik(alan)
    logs.get_logger("alterego").emit(
        timestamp=time.time_ns(), severity_text=seviye.upper(),
        severity_number=getattr(logs.SeverityNumber, {"info": "INFO", "uyari": "WARN", "hata": "ERROR"}.get(seviye, "INFO")),
        body=ad + "".join(f" {k}={v}" for k, v in n.items() if k != "gorev"), attributes={"olay": ad, **n})


# ---- Kurulum ----
def acik_mi():
    return os.environ.get("ALTEREGO_IZLEME") != "0" and ayar.ayarlar().get("izleme", True) is not False


def ulasilabilir(uc=UC):
    try:
        u = urllib.parse.urlsplit(uc)
        if u.scheme not in ("http", "https") or not u.hostname:
            return False
        port = u.port or (443 if u.scheme == "https" else 80)
        with socket.create_connection((u.hostname, port), 0.2):
            return True
    except (OSError, TypeError, ValueError):
        return False


def kur(surec):
    """SDK'yı takar. surec: arayuz (sürekli çalışır) | komut | zamanli. Kısa ömürlü süreçte yığın kapalıysa takılmaz."""
    if _saglayicilar or not acik_mi() or (surec != "arayuz" and not ulasilabilir()):
        return False
    from opentelemetry.exporter.otlp.proto.http.log_exporter import OTLPLogExporter
    from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    from opentelemetry.sdk.logs import LoggerProvider
    from opentelemetry.sdk.logs.export import BatchLogRecordProcessor
    from opentelemetry.sdk.metrics import MeterProvider
    from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
    from opentelemetry.sdk.resources import Resource
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor
    logging.getLogger("opentelemetry").setLevel(logging.CRITICAL)  # yığın kapalıyken her denemede uyarı basmasın
    kaynak = Resource.create({"service.name": "alterego", "alterego.surec": surec,
                              "deployment.environment.name": "test" if "Test" in str(ayar.EV) else "gercek"})
    iz = TracerProvider(resource=kaynak, shutdown_on_exit=False)
    iz.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(f"{UC}/v1/traces", timeout=3), schedule_delay_millis=2000))
    gunluk = LoggerProvider(resource=kaynak, shutdown_on_exit=False)
    gunluk.add_log_record_processor(BatchLogRecordProcessor(OTLPLogExporter(f"{UC}/v1/logs", timeout=3), schedule_delay_millis=2000))
    olcu = MeterProvider(resource=kaynak, shutdown_on_exit=False, metric_readers=[
        PeriodicExportingMetricReader(OTLPMetricExporter(f"{UC}/v1/metrics", timeout=3), export_interval_millis=15000)])
    trace.set_tracer_provider(iz)
    logs.set_logger_provider(gunluk)
    metrics.set_meter_provider(olcu)
    _saglayicilar.extend([iz, gunluk, olcu])
    if surec == "arayuz":
        _model_olculeri()
        threading.Thread(target=_eskileri_sil, daemon=True).start()
    import atexit
    atexit.register(kapat)
    return True


def kapat():
    """Bekleyen sinyalleri gönderir. Yığın kapalıysa çıkışı bekletmez."""
    canli = ulasilabilir()
    while _saglayicilar:
        p = _saglayicilar.pop()
        with contextlib.suppress(Exception):
            if canli:
                p.force_flush(2000)
            if "timeout_millis" in inspect.signature(p.shutdown).parameters:
                p.shutdown(timeout_millis=1000 if canli else 0)
            else:
                p.shutdown()


def _eskileri_sil():
    sinir = (dt.date.today() - dt.timedelta(days=SAKLA_GUN)).isoformat()
    for p in (ayar.EV / "iz").glob("20??-??-??.jsonl"):
        if p.stem < sinir:
            with contextlib.suppress(OSError):
                p.unlink()


def _model_olculeri():
    """oMLX'in kendi sayaçları: bellek, kuyruk, toplam token. Her ihraçta bir kez okunur."""
    import httpx
    from opentelemetry.metrics import Observation
    son = {"t": 0.0, "v": {}}

    def durum():
        if time.monotonic() - son["t"] > 5:
            son["t"] = time.monotonic()
            try:
                r = httpx.get(ayar.OMLX.removesuffix("/v1") + "/api/status", timeout=1.5, trust_env=False,
                              headers={"Authorization": "Bearer " + ayar.anahtar()})
                son["v"] = r.json() if r.status_code == 200 else {}
            except Exception:
                son["v"] = {}
        return son["v"]

    def oku(alan, **etiket):
        def geri(_):
            v = durum().get(alan)
            return [Observation(v, etiket)] if isinstance(v, (int, float)) else []
        return geri
    m = metrics.get_meter("alterego")
    m.create_observable_gauge("alterego.model.ayakta", [lambda _: [Observation(int(bool(durum())))]], description="oMLX yanıt veriyor mu")
    m.create_observable_gauge("alterego.model.bellek", [oku("model_memory_used")], unit="By")
    m.create_observable_gauge("alterego.model.bellek_siniri", [oku("model_memory_max")], unit="By")
    m.create_observable_gauge("alterego.model.istek", [oku("active_requests", durum="calisan"), oku("waiting_requests", durum="bekleyen")])
    m.create_observable_counter("alterego.model.token", [
        oku("total_prompt_tokens", tur="girdi"), oku("total_completion_tokens", tur="cikti"), oku("total_cached_tokens", tur="onbellek")])


# ---- Freefall ----
def _freefall_kimlik(sag):
    """(sağlayıcı, model, profil). Yalnız oMLX'te ":" sonrası profildir; bulutta modelin adına dahildir (a/b:tee)."""
    if str(getattr(sag, "base_url", ayar.OMLX)).rstrip("/") == ayar.OMLX.rstrip("/"):
        model, _, profil = str(sag.model).rpartition(":")
        return "yerel", model or ayar.MODEL, profil
    return str(getattr(sag, "vendor", "?")), str(sag.model), "ekran"


def model_alani(saglayici, model, kullanim):
    """Yanıtı gerçekte üreten model ve sağlayıcının bildirdiği dolar maliyeti (bildirmiyorsa alan yazılmaz)."""
    m = (kullanim or {}).get("cost")
    return {"saglayici": saglayici, "model": model, "maliyet": m if isinstance(m, (int, float)) else None}


def model_olayi(kaynak, profil, kullanim, saglayici="yerel", model=ayar.MODEL, **ek):
    """Tek biçimli model çağrısı kaydı; panodaki token ve hız tabloları bunu toplar."""
    k = kullanim or {}
    olay("model", kaynak=kaynak, profil=profil, **model_alani(saglayici, model, k), prompt_tokens=k.get("prompt_tokens"), completion_tokens=k.get("completion_tokens"),
         onbellek=(k.get("prompt_tokens_details") or {}).get("cached_tokens"), decode=k.get("generation_tokens_per_second"),
         ttft=k.get("time_to_first_token"), **ek)


def model_niteligi(s, kullanim, bitis=None):
    """OpenTelemetry GenAI anlamsal adları."""
    k = kullanim or {}
    for ad, v in {"gen_ai.usage.input_tokens": k.get("prompt_tokens"), "gen_ai.usage.output_tokens": k.get("completion_tokens"),
                  "gen_ai.usage.cache_read.input_tokens": (k.get("prompt_tokens_details") or {}).get("cached_tokens"),
                  "gen_ai.response.time_to_first_chunk": k.get("time_to_first_token"),
                  "alterego.token_saniye": k.get("generation_tokens_per_second"), "gen_ai.response.finish_reasons": bitis}.items():
        if v is not None:
            s.set_attribute(ad, v)


def chat_alani(profil, secim=None):
    ad, model = (secim.saglayici, secim.model) if secim else ("yerel", ayar.MODEL)
    return {"gen_ai.operation.name": "chat", "gen_ai.provider.name": "omlx" if ad == "yerel" else ad, "gen_ai.request.model": model,
            "alterego.profil": profil}


def freefall_izle(Beyin, Saglayici):
    """Freefall'ın tur, karar ve model çağrılarını iz adımına çevirir. Komutların yalnız fiili yazılır, metni değil."""
    if getattr(Saglayici.stream, "_alterego_izli", False):
        return
    ilk = Saglayici.stream

    async def stream(sag, messages, *, images=(), **kw):
        # Üreteç içinde bağlam takılmaz (yield sınırında kopar): span elle başlatılıp bitirilir.
        (saglayici, model, profil), t0 = _freefall_kimlik(sag), time.monotonic()
        s = trace.get_tracer("alterego").start_span(f"chat {profil}", kind=SpanKind.CLIENT, attributes=_nitelik(
            {**chat_alani(profil), "gen_ai.provider.name": "omlx" if saglayici == "yerel" else saglayici, "gen_ai.request.model": model,
             "alterego.kaynak": "freefall", "alterego.goruntu": len(images)}))
        sag.kullanim = None
        hata_oldu = False
        try:
            async for p in ilk(sag, messages, images=images, **kw):
                yield p
        except BaseException as e:
            hata_oldu = True
            if type(e).__name__ in ("Iptal", "CancelledError", "KeyboardInterrupt"):
                s.set_attribute("alterego.iptal", True)
            else:
                hata(s, e)
            raise
        finally:
            model_niteligi(s, sag.kullanim)
            s.end()
            if not hata_oldu:
                model_olayi("freefall", profil, sag.kullanim, saglayici, model, sure=round(time.monotonic() - t0, 2), goruntu=len(images))
    stream._alterego_izli = True
    Saglayici.stream = stream

    def sar(yontem, ad, ozellik=lambda *a: {}, sonuc=lambda r: {}):
        ilk = getattr(Beyin, yontem)

        async def yeni(self, *a, **k):
            with span(ad, **ozellik(*a)) as s:
                r = await ilk(self, *a, **k)
                for x, v in sonuc(r).items():
                    s.set_attribute(x, v)
                return r
        setattr(Beyin, yontem, yeni)
    sar("_turn", "freefall.tur", lambda n, *_: {"freefall.tur": n}, lambda r: {"freefall.komut_sayisi": r[0]})
    sar("_decide", "freefall.karar", lambda q, *_: {"freefall.soru": [x.name for x in q]})
    sar("_settle", "freefall.ekran_bekleme", sonuc=lambda r: {"freefall.degisim_yok": bool(r)})
    sar("_early_done", "freefall.erken_bitis")
    sar("_verify_done", "freefall.bitis_dogrulama", sonuc=lambda r: {"freefall.olasilik": r} if isinstance(r, float) else {})
    sar("_wait_frames", "freefall.kare_bekleme")
    sar("_dispatch", "freefall.eylem", lambda cmd, *_: {"freefall.fiil": str(getattr(cmd, "verb", "?"))})
