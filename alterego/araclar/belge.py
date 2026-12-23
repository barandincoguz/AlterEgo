"""Belge oluşturma: Word (docx), Excel (xlsx), PowerPoint (pptx), PDF (Chromium ile), Markdown/HTML.
Okuma/dönüştürme için dosya_oku (MarkItDown) kullanılır."""
import csv, io, json, re
from pathlib import Path
from . import arac
from .cekirdek import yol as _yol, yazma_denetimi, yedekle, olusturdu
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
        ayrac = ";" if satir and satir[0].count(";") > satir[0].count(",") else ","
        return {"Sayfa1": list(csv.reader(io.StringIO(icerik), delimiter=ayrac))}
    if isinstance(v, dict) and "sayfalar" in v:
        sayfalar = {s.get("ad", f"Sayfa{i+1}"): s["satirlar"] for i, s in enumerate(v["sayfalar"])}
        if not sayfalar:
            raise AracHatasi("Excel içeriğinde en az bir sayfa olmalı.")
        return sayfalar
    if isinstance(v, list) and v and isinstance(v[0], dict):
        bas = list(dict.fromkeys(k for satir in v if isinstance(satir, dict) for k in satir))
        return {"Sayfa1": [bas] + [[r.get(k) if isinstance(r, dict) else None for k in bas] for r in v]}
    if isinstance(v, list):
        return {"Sayfa1": v}
    raise AracHatasi("Excel içeriği: CSV metni, satır listesi, nesne listesi ya da {\"sayfalar\":[{\"ad\",\"satirlar\"}]} olmalı.")


def _hucre_degeri(x):
    if not isinstance(x, str):
        return x
    if re.fullmatch(r"-?(?:0|[1-9]\d*)", x):
        return int(x) if len(x.lstrip("-")) <= 15 else x
    if re.fullmatch(r"-?(?:0|[1-9]\d*)\.\d+", x):
        return float(x)
    return x


def _xlsx(p, icerik):
    from openpyxl import Workbook, load_workbook
    from openpyxl.styles import Font
    wb = Workbook()
    wb.remove(wb.active)
    for ad, satirlar in _tablo_ayristir(icerik).items():
        ws = wb.create_sheet(str(ad)[:31])
        for r in satirlar:
            ws.append([_hucre_degeri(x) for x in r])
        for c in ws[1]:
            c.font = Font(bold=True)
        for col in ws.columns:
            ws.column_dimensions[col[0].column_letter].width = min(60, max(10, *(len(str(c.value or "")) + 2 for c in col)))
        ws.freeze_panes = "A2"
    wb.save(p)
    wb2 = load_workbook(p)
    return {"sayfalar": {s.title: s.max_row for s in wb2.worksheets}}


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
    return yazma_denetimi(b, p, "Belge yazılıyor", lambda: _olustur(b, p, icerik))


def _olustur(b, p, icerik):
    uz = p.suffix.lower()
    f = {".docx": _docx, ".xlsx": _xlsx, ".pptx": _pptx, ".pdf": _pdf}.get(uz)
    if not f and uz not in (".md", ".txt", ".html", ".htm"):
        raise AracHatasi("Desteklenen türler: docx, xlsx, pptx, pdf, md, txt, html")
    if p.is_symlink():
        raise AracHatasi("Sembolik bağlantıya belge yazılamaz.")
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
    return {"dosya": str(p), "boyut": p.stat().st_size, **bilgi, "yedek": yedek, "dogrulandi": p.stat().st_size > 0}
