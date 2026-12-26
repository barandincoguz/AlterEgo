"""Belge oluşturma: Word (docx), Excel (xlsx), PowerPoint (pptx), PDF (Chromium ile), Markdown/HTML.
Okuma için dosya_oku kullanılır: Excel buradaki excel_metni ile, diğerleri MarkItDown ile."""
import csv, datetime as dt, io, json, re
from pathlib import Path
from . import arac
from .cekirdek import olusturdu, yol as _yol, yazma_denetimi, yedekle
from ..baglam import AracHatasi


def _satir_ici(par, metin):
    for parca in re.split(r"(\*\*[^*]+\*\*|\*[^*]+\*)", metin):
        if parca.startswith("**") and parca.endswith("**"):
            par.add_run(parca[2:-2]).bold = True
        elif parca.startswith("*") and parca.endswith("*") and len(parca) > 2:
            par.add_run(parca[1:-1]).italic = True
        elif parca:
            par.add_run(parca)


def _docx(p, md):
    from docx import Document
    d = Document()
    satirlar = md.splitlines()
    i = 0
    while i < len(satirlar):
        s = satirlar[i].rstrip()
        if s.startswith("|") and i + 1 < len(satirlar) and re.match(r"^\|[\s:|-]+\|$", satirlar[i + 1].strip()):
            hucre = lambda x: [c.strip() for c in x.strip().strip("|").split("|")]  # noqa: E731
            bas = hucre(s)
            i += 2
            govde = []
            while i < len(satirlar) and satirlar[i].strip().startswith("|"):
                govde.append(hucre(satirlar[i]))
                i += 1
            t = d.add_table(rows=1 + len(govde), cols=len(bas))
            t.style = "Table Grid"
            for j, c in enumerate(bas):
                t.rows[0].cells[j].text = c
                for r in t.rows[0].cells[j].paragraphs[0].runs:
                    r.bold = True
            for k, row in enumerate(govde, 1):
                for j, c in enumerate(row[: len(bas)]):
                    t.rows[k].cells[j].text = c
            continue
        m = re.match(r"^(#{1,4})\s+(.*)", s)
        if m:
            d.add_heading(m.group(2), level=len(m.group(1)) - (1 if len(m.group(1)) > 1 else 0))
        elif re.match(r"^\s*[-*•]\s+", s):
            _satir_ici(d.add_paragraph(style="List Bullet"), re.sub(r"^\s*[-*•]\s+", "", s))
        elif re.match(r"^\s*\d+[.)]\s+", s):
            _satir_ici(d.add_paragraph(style="List Number"), re.sub(r"^\s*\d+[.)]\s+", "", s))
        elif s.strip():
            _satir_ici(d.add_paragraph(), s)
        i += 1
    d.save(p)
    return {"paragraf": len(Document(p).paragraphs)}


def _tablo_ayristir(icerik):
    try:
        v = json.loads(icerik)
    except ValueError:
        satir = [x.strip() for x in icerik.strip().splitlines() if x.strip()]
        if satir and sum(x.startswith("|") for x in satir) >= max(2, len(satir) // 2):  # markdown tablosu
            tablo = [[h.strip() for h in x.strip().strip("|").split("|")] for x in satir
                     if x.startswith("|") and not re.fullmatch(r"\|?[\s:|-]+\|?", x)]
            return {"Sayfa1": tablo}
        ilk = next((x for x in icerik.splitlines() if x.strip()), "")
        ayrac = max(",;\t", key=ilk.count)
        return {"Sayfa1": list(csv.reader(io.StringIO(icerik), delimiter=ayrac))}
    if isinstance(v, dict) and "sayfalar" in v:
        sayfalar = {s.get("ad", f"Sayfa{i+1}"): _satirlar(s["satirlar"]) for i, s in enumerate(v["sayfalar"])}
        if not sayfalar:
            raise AracHatasi("Excel içeriğinde en az bir sayfa olmalı.")
        return sayfalar
    if isinstance(v, list):
        return {"Sayfa1": _satirlar(v)}
    raise AracHatasi("Excel içeriği: CSV metni, satır listesi, nesne listesi ya da {\"sayfalar\":[{\"ad\",\"satirlar\"}]} olmalı.")


def _satirlar(v):
    """Satır listesi ya da nesne listesi. Nesnelerde sütunlar bütün satırlardan toplanır: sonradan gelen alan kaybolmaz."""
    if v and isinstance(v[0], dict):
        bas = list(dict.fromkeys(k for r in v if isinstance(r, dict) for k in r))
        v = [bas] + [[r.get(k) for k in bas] if isinstance(r, dict) else r for r in v]
    return [list(r) if isinstance(r, (list, tuple)) else [r] for r in v]


def _hucreler(satirlar):
    """Sayı gibi görünen metin sayıya çevrilir. Sıfırla başlayan ya da Excel'in 15 basamağına sığmayan değer koddur (posta kodu,
    ürün kodu, kart); öyle bir değerin geçtiği sütunun tamamı metin kalır."""
    metin = [[x if isinstance(x, str) else "" for x in r] for r in satirlar]
    kod = {j for r in metin for j, x in enumerate(r) if re.fullmatch(r"-?0\d+|-?\d{16,}", x)}
    # 12.500 on iki bin beş yüz mü, on iki buçuk mu? Sütunda ondalık olduğu belli bir değer (0.5, 12.50) yoksa karar verilmez:
    # sütun metin kalır ve modele söylenir. Yarısını çevirmek toplamı sessizce bozardı.
    notlar = []
    for j in range(max(map(len, metin), default=0)):
        sutun = [r[j] for r in metin if j < len(r)]
        binlik = next((x for x in sutun if re.fullmatch(r"-?[1-9]\d{0,2}(\.\d{3})+", x)), None)
        belli = any(re.fullmatch(r"-?(0\.\d+|\d+\.(\d{1,2}|\d{4,})|\d{4,}\.\d+)", x) for x in sutun)
        if j not in kod and binlik and (not belli or any(re.fullmatch(r"-?[1-9]\d{0,2}(\.\d{3}){2,}", x) for x in sutun)):
            kod.add(j)
            notlar.append(f"{sutun[0] or j + 1} sütunu metin kaldı: {binlik} binlik mi ondalık mı belli değil. Sayı olacaksa binlik noktası olmadan "
                          f"({binlik.replace('.', '')}) yazıp yeniden oluştur.")

    def cevir(j, x):
        if isinstance(x, (dict, list)):
            return json.dumps(x, ensure_ascii=False)
        if j in kod or not isinstance(x, str) or not re.fullmatch(r"-?\d+(\.\d+)?", x):
            return x
        return float(x) if "." in x else int(x)
    return [[cevir(j, x) for j, x in enumerate(r)] for r in satirlar], notlar


def _xlsx(p, icerik):
    from openpyxl import Workbook, load_workbook
    from openpyxl.styles import Font
    wb = Workbook()
    wb.remove(wb.active)
    beklenen, notlar = [], []
    for ad, satirlar in _tablo_ayristir(icerik).items():
        ws = wb.create_sheet(str(ad)[:31])
        satirlar, belirsiz = _hucreler(satirlar)
        notlar += belirsiz
        beklenen.append(satirlar)
        for r in satirlar:
            ws.append(r)
        for c in ws[1]:
            c.font = Font(bold=True)
        for col in ws.columns:
            ws.column_dimensions[col[0].column_letter].width = min(60, max(10, *(len(str(c.value or "")) + 2 for c in col)))
        ws.freeze_panes = "A2"
    wb.save(p)
    wb2 = load_workbook(p)
    ayni = lambda x, y: x == y or (x in (None, "") and y in (None, ""))  # noqa: E731
    dogru = len(wb2.worksheets) == len(beklenen) and all(
        ayni(s.cell(i, j).value, x) for s, satirlar in zip(wb2.worksheets, beklenen)
        for i, r in enumerate(satirlar, 1) for j, x in enumerate(r, 1))
    return {"sayfalar": {s.title: s.max_row for s in wb2.worksheets}, "dogrulandi": dogru, **({"not": " ".join(notlar)} if notlar else {})}


def excel_metni(p):
    """Excel dosyasını olduğu gibi gösterir: baştaki sıfırlar, metin sayılar ve tarihler durur; hesaplanmamış formül formül olarak
    görünür. (MarkItDown pandas'tan geçirdiği için 0532… → 532…, formül → NaN oluyordu.)"""
    from openpyxl import load_workbook

    def metin(x):
        if isinstance(x, dt.datetime) and x.time() == dt.time():
            x = x.date()
        x = getattr(x, "text", x)  # dizi formülü
        return "" if x is None else " ".join(str(x).replace("|", "\\|").split("\n"))
    degerler, formuller = (load_workbook(p, read_only=True, data_only=v) for v in (True, False))
    cikti = []
    try:
        for s, f in zip(degerler.worksheets, formuller.worksheets):
            s.reset_dimensions()  # bazı programlar tablo boyutunu yanlış yazar; satırlar eksik okunurdu
            f.reset_dimensions()
            satirlar = []
            for r, g in zip(s.iter_rows(values_only=True), f.iter_rows(values_only=True)):
                h = [metin(y if x is None else x) for x, y in zip(r, g)]
                while h and not h[-1]:
                    h.pop()
                satirlar.append(h)
            while satirlar and not satirlar[-1]:
                satirlar.pop()
            en = max(map(len, satirlar), default=0)
            tablo = ["| " + " | ".join(h + [""] * (en - len(h))) + " |" for h in satirlar]
            cikti += [f"## {s.title}", *tablo[:1], *(["| " + " | ".join(["---"] * en) + " |"] if tablo else ["(boş sayfa)"]), *tablo[1:], ""]
    finally:
        degerler.close()
        formuller.close()
    return "\n".join(cikti).strip()


def _pptx(p, md):
    from pptx import Presentation
    from pptx.util import Pt
    pr = Presentation()
    slaytlar = [s.strip() for s in re.split(r"^\s*---\s*$", md, flags=re.M) if s.strip()]
    for i, sl in enumerate(slaytlar):
        satirlar = sl.splitlines()
        baslik = re.sub(r"^#+\s*", "", satirlar[0]).strip()
        govde = [re.sub(r"^\s*[-*•]\s*", "", x).rstrip() for x in satirlar[1:] if x.strip()]
        layout = pr.slide_layouts[0 if i == 0 and len(govde) <= 1 else 1]
        s = pr.slides.add_slide(layout)
        s.shapes.title.text = baslik
        if len(s.placeholders) > 1:
            tf = s.placeholders[1].text_frame
            tf.clear()
            for j, g in enumerate(govde):
                par = tf.paragraphs[0] if j == 0 else tf.add_paragraph()
                par.text = g
                par.font.size = Pt(20)
    pr.save(p)
    return {"slayt": len(Presentation(p).slides)}


def _html(md):
    import html
    def _bicim(metin):
        return re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", html.escape(metin))

    out, liste = [], None
    satirlar = md.splitlines()
    i = 0
    while i < len(satirlar):
        s = satirlar[i]
        if (s.strip().startswith("|") and i + 1 < len(satirlar)
                and re.fullmatch(r"\|?[\s:|-]+\|?", satirlar[i + 1].strip()) and "-" in satirlar[i + 1]):
            if liste:
                out.append(f"</{liste}>")
                liste = None
            hucre = lambda x: [c.strip() for c in x.strip().strip("|").split("|")]  # noqa: E731
            bas = hucre(s)
            i += 2
            govde = []
            while i < len(satirlar) and satirlar[i].strip().startswith("|"):
                govde.append(hucre(satirlar[i]))
                i += 1
            out.append("<table><thead><tr>" + "".join(f"<th>{_bicim(c)}</th>" for c in bas) + "</tr></thead><tbody>")
            for row in govde:
                out.append("<tr>" + "".join(f"<td>{_bicim(c)}</td>" for c in row) + "</tr>")
            out.append("</tbody></table>")
            continue
        if re.match(r"^\s*[-*•]\s+", s):
            if liste != "ul":
                if liste:
                    out.append(f"</{liste}>")
                out.append("<ul>")
                liste = "ul"
            out.append("<li>" + _bicim(re.sub(r"^\s*[-*•]\s+", "", s)) + "</li>")
            i += 1
            continue
        if re.match(r"^\s*\d+[.)]\s+", s):
            if liste != "ol":
                if liste:
                    out.append(f"</{liste}>")
                out.append("<ol>")
                liste = "ol"
            out.append("<li>" + _bicim(re.sub(r"^\s*\d+[.)]\s+", "", s)) + "</li>")
            i += 1
            continue
        if liste:
            out.append(f"</{liste}>")
            liste = None
        m = re.match(r"^(#{1,4})\s+(.*)", s)
        if m:
            out.append(f"<h{len(m.group(1))}>{html.escape(m.group(2))}</h{len(m.group(1))}>")
        elif s.strip():
            out.append(f"<p>{_bicim(s)}</p>")
        i += 1
    if liste:
        out.append(f"</{liste}>")
    return ("<html><head><meta charset='utf-8'><style>body{font-family:-apple-system,Helvetica;margin:2cm;line-height:1.5}"
            "h1,h2{color:#222}table{border-collapse:collapse}td,th{border:1px solid #999;padding:4px}</style></head><body>"
            + "\n".join(out) + "</body></html>")


def _pdf(p, md):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        br = pw.chromium.launch(headless=True)
        pg = br.new_page()
        pg.set_content(_html(md))
        pg.pdf(path=str(p), format="A4", print_background=True)
        br.close()
    from pypdf import PdfReader
    return {"sayfa": len(PdfReader(str(p)).pages)}


@arac("belge", "Belge oluşturur. docx/pdf/md/html: içerik Markdown (#, -, 1., **kalın**, | tablo |). "
      "xlsx: CSV metni, markdown tablosu, JSON satır listesi ya da {\"sayfalar\":[{\"ad\":..,\"satirlar\":[[..]]}]} ('=' ile başlayan hücre formül). "
      "pptx: slaytlar '---' ile ayrılır; her slaytın ilk satırı başlık, sonra '- madde'.", yazar=True,
      yol=("string", "çıktı dosyası (uzantı türü belirler)"), icerik=("string", "içerik"))
def belge_olustur(b, yol, icerik):
    p = _yol(b, yol)
    if p.suffix.lower() not in YAZAN and p.suffix.lower() not in (".md", ".txt", ".html", ".htm"):
        raise AracHatasi("Desteklenen türler: docx, xlsx, pptx, pdf, md, txt, html")
    if p.is_symlink():
        raise AracHatasi("Sembolik bağlantıya belge yazılamaz.")
    return yazma_denetimi(b, p, "Belge yazılıyor", lambda: _olustur(b, p, icerik), tam=True)


YAZAN = {".docx": _docx, ".xlsx": _xlsx, ".pptx": _pptx, ".pdf": _pdf}


def _olustur(b, p, icerik):
    uz = p.suffix.lower()
    f = YAZAN.get(uz)
    vardi = p.exists()
    yedek = yedekle(b, p) if vardi else None
    p.parent.mkdir(parents=True, exist_ok=True)
    if f:
        bilgi = f(p, icerik)
    elif uz in (".md", ".txt"):
        p.write_text(icerik, encoding="utf-8")
        bilgi = {}
    else:
        p.write_text(_html(icerik), encoding="utf-8")
        bilgi = {}
    if not vardi:
        olusturdu(b, p)
    return {"dosya": str(p), "boyut": p.stat().st_size, "yedek": yedek, "dogrulandi": p.stat().st_size > 0, **bilgi}
