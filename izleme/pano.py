"""Grafana panosunu üretir: python3 izleme/pano.py → izleme/grafana/alterego.json
Sayımlar ve token toplamları Loki'deki olaylardan gelir (düşük hacimde birebir doğru); bellek ve kuyruk Prometheus'tan,
adım süreleri Tempo izlerinden. Değişiklikten sonra: docker compose -f izleme/compose.yaml restart"""
import json
from pathlib import Path

LOKI, PROM, TEMPO = ({"type": t, "uid": t} for t in ("loki", "prometheus", "tempo"))
S = '{service_name="alterego"} | deployment_environment_name=~"$ortam"'
paneller, y = [], 0
YESIL, SARI, KIRMIZI, MAVI, MOR = "green", "orange", "red", "blue", "purple"


def olay(ad, ek=""):
    return f'{S} | olay="{ad}"{ek}'


def say(ad, ek="", aralik="$__range", by=""):
    return f"sum{by} (count_over_time({olay(ad, ek)} [{aralik}]))"


def topla(alan, ek="", aralik="$__range", by=""):
    return f'sum{by} (sum_over_time({olay("model", ek)} | {alan}!="" | unwrap {alan} [{aralik}]))'


def yuzde(q, alan, ad, ek="", aralik="$__range", by="()"):
    return f'quantile_over_time({q}, {olay(ad, ek)} | {alan}!="" | unwrap {alan} [{aralik}]) by {by}'


def satir(baslik):
    global y
    paneller.append({"type": "row", "title": baslik, "gridPos": {"x": 0, "y": y, "w": 24, "h": 1}, "collapsed": False, "panels": []})
    y += 1


def panel(tur, baslik, x, w, h, sorgular, kaynak=LOKI, birim=None, renk=None, aciklama="", ek=None, fc=None, anlik=False, donustur=None):
    hedef = []
    for i, q in enumerate(sorgular):
        ifade, ad = q if isinstance(q, tuple) else (q, "")
        t = {"refId": chr(65 + i), "datasource": kaynak, "legendFormat": ad}
        if kaynak is TEMPO:
            t.update(queryType="traceql", query=ifade, limit=25, tableType="traces")
        else:
            t["expr"] = ifade
            if kaynak is LOKI:
                t["queryType"] = "instant" if anlik else "range"
            else:
                t.update(instant=anlik, range=not anlik)
                if anlik and tur == "table":
                    t["format"] = "table"
        hedef.append(t)
    v = {"unit": birim} if birim else {}
    if tur == "bargauge":
        v["min"] = 0
    if renk:
        v["color"] = {"mode": "fixed", "fixedColor": renk}
    v.update((fc or {}).get("defaults", {}))
    paneller.append({"type": tur, "title": baslik, "description": aciklama, "datasource": kaynak, "targets": hedef,
                     "gridPos": {"x": x, "y": y, "w": w, "h": h}, "options": ek or {}, "transformations": donustur or [],
                     "fieldConfig": {"defaults": v, "overrides": (fc or {}).get("overrides", [])}})


# Loki'nin anlık sorgusu tek tablo döndürür (Time, etiket, değer): her satır ayrı çubuk/dilim olsun.
SATIRLAR = {"values": True, "calcs": [], "fields": "/^Value/", "limit": 25}


def stat(baslik, x, w, q, birim=None, renk=MAVI, aciklama="", kaynak=LOKI, fc=None):
    panel("stat", baslik, x, w, 4, [q], kaynak, birim, renk if not fc else None, aciklama, anlik=True, fc=fc, ek={
        "colorMode": "value", "graphMode": "none", "textMode": "value", "reduceOptions": {"calcs": ["lastNotNull"]}})


def cizgi(baslik, x, w, sorgular, birim=None, kaynak=LOKI, cubuk=False, aciklama="", h=8):
    panel("timeseries", baslik, x, w, h, sorgular, kaynak, birim, None, aciklama, fc={"defaults": {
        "custom": {"drawStyle": "bars" if cubuk else "line", "fillOpacity": 70 if cubuk else 12, "lineWidth": 1 if cubuk else 2,
                   "showPoints": "auto", "spanNulls": True, "stacking": {"mode": "normal" if cubuk else "none"}}}},
          ek={"legend": {"displayMode": "list", "placement": "bottom"}, "tooltip": {"mode": "multi", "sort": "desc"}})


IZ_BAG = {"title": "İzi aç", "url": '/explore?schemaVersion=1&panes=%7B%22a%22:%7B%22datasource%22:%22tempo%22,%22queries%22:%5B%7B%22refId%22:%22A%22,'
          '%22datasource%22:%7B%22type%22:%22tempo%22,%22uid%22:%22tempo%22%7D,%22queryType%22:%22traceql%22,%22query%22:%22${__value.raw}%22%7D%5D%7D%7D'}


def kayit_tablosu(baslik, x, w, h, ifade, alanlar, aciklama=""):
    """Loki satırlarını seçili alanlardan oluşan tabloya çevirir; görev sütunu Tempo izine bağlanır."""
    panel("table", baslik, x, w, h, [ifade], LOKI, aciklama=aciklama, donustur=[
        {"id": "extractFields", "options": {"source": "labels", "format": "json", "replace": True, "keepTime": True}},
        {"id": "organize", "options": {
            "excludeByName": {k: True for k in ("labels", "Line", "tsNs", "id", "labelTypes")},
            "includeByName": {k: True for k in ("Time", *alanlar)},
            "indexByName": {k: i for i, k in enumerate(("Time", *alanlar))},
            "renameByName": {"Time": "Zaman", **alanlar}}},
        {"id": "sortBy", "options": {"sort": [{"field": "Zaman", "desc": True}]}}],
        fc={"overrides": [
            {"matcher": {"id": "byName", "options": "İz"}, "properties": [{"id": "links", "value": [IZ_BAG]}, {"id": "custom.width", "value": 110}]},
            {"matcher": {"id": "byName", "options": "Zaman"}, "properties": [{"id": "custom.width", "value": 165}]},
            *({"matcher": {"id": "byName", "options": a}, "properties": [{"id": "custom.width", "value": g}]}
              for a, g in (("Durum", 115), ("Süre (sn)", 90), ("Olay", 110), ("Araç", 130), ("Ekran sonucu", 140), ("Tür", 130), ("Kod yeri", 200)))]},
        ek={"cellHeight": "sm", "footer": {"show": False}})


esik = lambda *a: {"defaults": {"color": {"mode": "thresholds"}, "thresholds": {"mode": "absolute", "steps": [
    {"color": c, "value": v} for v, c in a]}}}

satir("Özet (seçili zaman aralığı)")
stat("Görev", 0, 3, say("bitti"))
stat("Başarı", 3, 3, f'100 * {say("bitti", " | durum=~`tamam|yanit`")} / {say("bitti", " | durum!=`iptal`")}', "percent",
     fc=esik((None, KIRMIZI), (70, SARI), (90, YESIL)), aciklama="İptal edilenler hariç, 'tamam' veya 'yanıt' ile biten görevler")
stat("Süre · ortanca", 6, 3, yuzde(.5, "sure", "bitti"), "s", MOR)
stat("Süre · p95", 9, 3, yuzde(.95, "sure", "bitti"), "s", MOR)
stat("Girdi token", 12, 3, topla("prompt_tokens"), "short")
stat("Üretilen token", 15, 3, topla("completion_tokens"), "short")
stat("Önbellek", 18, 3, f'100 * {topla("onbellek")} / {topla("prompt_tokens")}', "percent",
     fc=esik((None, KIRMIZI), (30, SARI), (60, YESIL)), aciklama="Yeniden hesaplanmayan girdi token oranı. Düşükse yanıtlar yavaşlar.")
stat("Model", 21, 3, "max(alterego_model_ayakta)", kaynak=PROM, fc={"defaults": {
    "color": {"mode": "thresholds"}, "thresholds": {"mode": "absolute", "steps": [{"color": KIRMIZI, "value": None}, {"color": YESIL, "value": 1}]},
    "mappings": [{"type": "value", "options": {"0": {"text": "Kapalı"}, "1": {"text": "Çalışıyor"}}}]}})
y += 4

satir("Hata nerede?")
kayit_tablosu("Sorunlu görevler", 0, 14, 9, olay("bitti", ' | durum!~"tamam|yanit|iptal"'),
              {"durum": "Durum", "neden_metni": "Neden", "sure": "Süre (sn)", "gorev": "İz"}, "İz sütununa tıklayınca görevin adım adım izi açılır")
panel("bargauge", "Hata veren araçlar", 14, 10, 9, [(say("arac", ' | ok="false"', by=" by (ad)"), "{{ad}}")], renk=KIRMIZI, anlik=True,
      ek={"orientation": "horizontal", "displayMode": "gradient", "reduceOptions": SATIRLAR})
y += 9
kayit_tablosu("Araç hataları ve istisnalar", 0, 24, 8, f'{S} | severity_text=~"UYARI|HATA" | olay!="bitti"',
              {"olay": "Olay", "ad": "Araç", "ekran_sonucu": "Ekran sonucu", "tip": "Tür", "yer": "Kod yeri", "hata_metni": "Neden", "gorev": "İz"})
y += 8

satir("Model ve token")
cizgi("Token (kaynağa göre)", 0, 12, [
    (topla("prompt_tokens", aralik="$__interval", by=" by (kaynak)"), "girdi · {{kaynak}}"),
    (topla("completion_tokens", aralik="$__interval", by=" by (kaynak)"), "çıktı · {{kaynak}}")], "short", cubuk=True,
      aciklama="ajan: ana döngü · freefall: ekran kullanımı · yan: hafıza gibi kısa sorular")
cizgi("Model çağrısı süresi", 12, 6, [(yuzde(.5, "sure", "model", aralik="$__interval", by="(kaynak,profil)"), "{{kaynak}} · {{profil}}")], "s")
cizgi("İlk token gecikmesi", 18, 6, [(yuzde(.5, "ttft", "model", aralik="$__interval", by="(kaynak)"), "{{kaynak}}")], "s",
      aciklama="Girdiyi işleme süresi. Önbellek kapalıysa her çağrıda baştan ödenir.")
y += 8
cizgi("Üretim hızı", 0, 6, [(yuzde(.5, "decode", "model", aralik="$__interval", by="(profil)"), "{{profil}}")], "suffix: tok/s")
cizgi("Model belleği", 6, 6, [("max(alterego_model_bellek_bytes)", "kullanılan"), ("max(alterego_model_bellek_siniri_bytes)", "sınır")], "bytes", PROM)
cizgi("oMLX kuyruğu", 12, 6, [("max by (durum) (alterego_model_istek)", "{{durum}}")], None, PROM)
panel("piechart", "Token payı", 18, 6, 8, [(f'sum by (kaynak) (sum_over_time({olay("model")} | prompt_tokens!="" | unwrap prompt_tokens [$__range]))', "{{kaynak}}")],
      birim="short", anlik=True, ek={"pieType": "donut", "legend": {"displayMode": "table", "placement": "right", "values": ["value", "percent"]},
                                    "reduceOptions": SATIRLAR})
y += 8

satir("Model seçimi ve harcama")
stat("Harcama", 0, 4, topla("maliyet"), "currencyUSD", fc={"defaults": {"decimals": 4, "color": {"mode": "fixed", "fixedColor": MOR}}}, aciklama="Sağlayıcının bildirdiği tutar (OpenRouter). Bildirmeyen sağlayıcıda ve Qwen4'te boştur; tahmin yazılmaz.")
stat("Yedeğe geçiş", 4, 4, say("yedek"), renk=SARI, aciklama="Bulut yanıt veremediği için Qwen4'ün devraldığı görevler")
panel("bargauge", "Modele göre çağrı", 8, 8, 8, [(say("model", by=" by (model)"), "{{model}}")], renk=MAVI, anlik=True,
      ek={"orientation": "horizontal", "displayMode": "gradient", "reduceOptions": SATIRLAR})
panel("bargauge", "Modele göre çağrı süresi (ortanca)", 16, 8, 8, [(yuzde(.5, "sure", "model", by="(model)"), "{{model}}")], renk=MOR, birim="s", anlik=True,
      ek={"orientation": "horizontal", "displayMode": "gradient", "reduceOptions": SATIRLAR})
y += 4
panel("bargauge", "Yedeğe geçiş nedeni", 0, 8, 4, [(say("yedek", by=" by (kod)"), "{{kod}}")], renk=SARI, anlik=True,
      ek={"orientation": "horizontal", "displayMode": "gradient", "reduceOptions": SATIRLAR})
y += 4
cizgi("Harcama (modele göre)", 0, 24, [(topla("maliyet", aralik="$__interval", by=" by (model)"), "{{model}}")], "currencyUSD", cubuk=True, h=6)
y += 6

satir("Araçlar ve ekran kullanımı")
panel("bargauge", "Araç kullanımı", 0, 8, 8, [(say("arac", by=" by (ad)"), "{{ad}}")], renk=MAVI, anlik=True,
      ek={"orientation": "horizontal", "displayMode": "gradient", "reduceOptions": SATIRLAR})
panel("bargauge", "Araç süresi (p95)", 8, 8, 8, [(yuzde(.95, "sure", "arac", by="(ad)"), "{{ad}}")], renk=MOR, birim="s", anlik=True,
      ek={"orientation": "horizontal", "displayMode": "gradient", "reduceOptions": SATIRLAR})
panel("piechart", "Ekran görevlerinin sonucu", 16, 8, 8, [(say("arac", ' | ekran_sonucu!=""', by=" by (ekran_sonucu)"), "{{ekran_sonucu}}")], anlik=True,
      ek={"pieType": "donut", "legend": {"displayMode": "table", "placement": "right", "values": ["value"]}, "reduceOptions": SATIRLAR})
y += 8
panel("bargauge", "Zaman nereye gidiyor? (iz adımlarının ortalama süresi)", 0, 24, 9, [(
    'sort_desc(sum by (span_name) (increase(traces_spanmetrics_latency_sum{service="alterego"}[$__range])) '
    '/ sum by (span_name) (increase(traces_spanmetrics_latency_count{service="alterego"}[$__range])))', "{{span_name}}")], PROM, "s", MOR, anlik=True,
      ek={"orientation": "horizontal", "displayMode": "gradient", "reduceOptions": {"calcs": ["lastNotNull"]}})
y += 9

satir("İzler ve canlı günlük")
panel("table", "Son görevler (iz)", 0, 10, 10, ['{resource.service.name="alterego" && name="gorev"}'], TEMPO)
panel("logs", "Canlı günlük", 10, 14, 10, [S], ek={"showTime": True, "wrapLogMessage": True, "enableLogDetails": True, "sortOrder": "Descending"})

pano = {"uid": "alterego", "title": "AlterEgo", "tags": ["alterego"], "timezone": "browser", "schemaVersion": 39, "refresh": "10s",
        "time": {"from": "now-6h", "to": "now"}, "panels": [{**p, "id": i + 1} for i, p in enumerate(paneller)],
        "templating": {"list": [{"name": "ortam", "label": "Ortam", "type": "custom", "query": "gercek,test", "includeAll": True, "allValue": ".*",
                                 "current": {"text": "gercek", "value": "gercek"}, "options": [
                                     {"text": "All", "value": "$__all", "selected": False}, {"text": "gercek", "value": "gercek", "selected": True},
                                     {"text": "test", "value": "test", "selected": False}]}]}}
Path(__file__).with_name("grafana").joinpath("alterego.json").write_text(json.dumps(pano, ensure_ascii=False, indent=1) + "\n")
