"""Buluta giden metinlerde sır maskesi: anahtar, özel anahtar, parola ve kart numarası ⟦SIR-n⟧ olur.

Tablo yalnız görev süresince bellektedir. Model bir dosyayı geri yazarken gerçek değer `ac` ile yerine konur.
Güçlü biçimli sır (anahtar, kart, harf-rakam karışık parola) geçtiği her yerde gizlenir. `admin` gibi sözcük parolalar yalnız
parola olarak yazıldıkları yerde gizlenir; yoksa aynı sözcük bütün metinden silinir ve kod işleri yürümez.
IBAN, TC kimlik ve doğrulama kodu bilerek dışarıdadır (fatura gibi gündelik işler bunlara bağlı).
Kaçırma mümkündür: bu bir süzgeçtir, sır konumlarını korumanın yerine geçmez (ayar.SIRLAR).
"""
import re
from .hafiza import _luhn

GIZLI_DEGER = "[gizli değer]"  # görev bitince yer tutucunun yerine konuşma geçmişine yazılan metin
_D = r"(?:(?!</)[^\s\\\"'`,;|⟦⟧])"
_EK = r"(?:m|mız|miz|n|niz|nız|si|sı|leri|ları)?"
_PAROLA = rf"(?:şifre|sifre|parola|password|passwd|passcode|passphrase|pin kodu|pin){_EK}"
_RAKAMLI = rf"(?={_D}{{0,200}}\d)(?={_D}{{0,200}}[a-zçğıöşü])"
BICIM = [re.compile(k) for k in (  # biçiminden tanınan sırlar
    r"(?s)(-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z))",
    r"\b((?:sk|pk|rk)[-_][A-Za-z0-9_-]{16,}|gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|xox[abprs]-[A-Za-z0-9-]{10,}|"
    r"(?:AKIA|ASIA)[0-9A-Z]{16}|AIza[0-9A-Za-z_-]{30,}|npm_[A-Za-z0-9]{30,}|glpat-[A-Za-z0-9_-]{20,}|"
    r"eyJ[A-Za-z0-9_-]{10,5000}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]*)",
    # Şirketi tanınmayan anahtar: `evren_llm_…`, `acme_live_key_…` + harf ve rakamı karışık en az 16 karakterlik parça. Tarihli adlar ve dosya adları değil.
    r"(?i)(?<![\w-])((?:[a-z0-9]{1,16}[-_]){0,3}(?:api[-_]?key|key|token|secret|sk|pk|csk|llm|pat|nvapi)[-_](?=[\w-]{0,40}?(?=[a-z]{0,40}\d)(?=\d{0,40}[a-z])[a-z0-9]{16})"
    r"(?![\w-]{0,512}20\d\d[01]\d[0-3]\d)[\w-]{16,512}+(?!\.\w))",
    r"(?i)\bbearer\s+([A-Za-z0-9._~+/=-]{16,})",
    r"(?i)\bbasic\s+((?=\S*\d)[A-Za-z0-9+/]{12,}={0,2})",
)]
CUMLE = [re.compile(k) for k in (  # cümle içinde ya da adres içinde yazılan parola
    rf"(?i)(?<![a-zçğıöşü]){_PAROLA}\s+is\s+({_D}{{4,}})",
    rf"(?i)(?<![a-zçğıöşü]){_PAROLA}\s+(?:[-–]\s+)?({_RAKAMLI}{_D}{{4,}})",
    r"(?i)\b(?:cvv|cvc)\W{0,3}(\d{3,4})\b",
    r"(?<![\w+.-])[A-Za-z][\w+.-]{0,30}://[^\s:/@\"'⟦⟧]{0,200}:([^\s/@\"'⟦⟧]{3,500})@",
)]
KART = re.compile(r"(?<![\dA-Za-z])(?<!\d[ -])\d(?:[ -]?\d){12,18}(?![ -]?\d)")
YER = re.compile(r"⟦SIR-\d+⟧")

# `AD=değer`, `"ad": "değer"`, `| ad | değer |`, `<ad>değer</ad>`
ALAN = re.compile(r"(?<![\w.-])((?i:pin kodu)\w{0,6}|[^\W\d][\w.-]{0,80})\??[\\\"'`*]*[ \t]*(=>|:=|={1,3}|[:|>])[*\t ]*(\n[ \t]*)?")
DEGER = re.compile(
    rf"\\([\"'`])((?:\\{{3}}\1|\\{{2}}|\\(?!\1)|[^\n⟦⟧\\]){{4,5000}})"
    rf"|([\"'`])((?:\\.|(?!\3)[^\n⟦⟧\\]){{4,5000}})"
    rf"|({_D}{{4,5000}})"
)
_KELIME = re.compile(r"[A-ZÇĞİÖŞÜ]+(?![a-zçğıöşü])|[A-ZÇĞİÖŞÜ]?[a-zçğıöşü]+")
_PAROLA_ADI = re.compile(rf"(?:{_PAROLA}|pass|pwd|secret)")
_ANAHTAR_ADI = {"key", "apikey", "accesskey", "secretkey", "token", "auth", "credential", "credentials"}
_ACIK_ANAHTAR = {"public", "primary", "foreign", "cache", "sort", "partition", "group", "row"}  # `primary_key` sır değildir
_SOZCUK = set("""string str text char varchar number integer int float double bool boolean bytes data object any unknown none null nil undefined
    true false required optional hidden input field textfield securefield gerekli zorunlu yanlış hatalı değer value example örnek""".split())
_KOD = re.compile(r"\$[{(]|\$[A-Z_]+$|\{[{%]|<[\w -]+>?$|%\(|[*•xX.…_-]+$|~?/[\w.-]+/")  # değişken, şablon, zaten gizli, dosya yolu
_IFADE = re.compile(r"[A-Za-z_][\w.]*[(\[]|[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)+\W*$")  # `getpass.getpass()`, `form.password`


def _kucuk(s):
    return s.replace("İ", "i").lower()


def _guclu(v):
    """Başka yerde rastlantıyla geçmeyecek kadar özgün mü?"""
    return bool(re.search(r"\d", v) and re.search(r"[^\W\d_]", v) and (len(v) >= 8 or len(v) >= 6 and re.search(r"[^\w\s.-]", v)))


def _sir_adi(ad):
    """Sır taşıyabilecek alan adının sözcükleri; değilse boş."""
    kelime = ["pin kodu"] if _kucuk(ad).startswith("pin kodu") else [_kucuk(k) for k in _KELIME.findall(ad)]
    return kelime if kelime and (_PAROLA_ADI.fullmatch(kelime[-1]) or kelime[-1] in _ANAHTAR_ADI and not _ACIK_ANAHTAR & set(kelime)) else []


def _alan_sirri(ad, kelime, ayirac, alt_satir, v, tirnakli):
    """`ad` alanındaki `v` gerçek bir sır mı, yoksa tür adı, değişken ya da açıklama mı?"""
    if _KOD.match(v) or _kucuk(v).strip("?!.:()[]{}<>*") in _SOZCUK:
        return False
    env = ayirac == "=" and ad.isupper()  # ortam dosyası: değer olduğu gibidir, kod ifadesi olamaz
    rakam = bool(re.search(r"\d", v))
    if not (tirnakli or env) and _IFADE.match(v):
        return False
    if (alt_satir or ayirac in "|>") and not (rakam or (ad.isupper() and "_" in ad)):
        return False  # tablo başlığı, etiket metni
    if _PAROLA_ADI.fullmatch(kelime[-1]):
        if kelime[-1] in ("pass", "pwd") and len(kelime) == 1:
            return _guclu(v)
        # `password = new_password`, `"password": "Parola"`, `"şifre": "Şifreni gir"`
        return rakam or not (re.fullmatch(rf"\W*{_PAROLA_ADI.pattern}\W*", _kucuk(v)) or (
            _PAROLA_ADI.search(_kucuk(v)) and not env and (not tirnakli or " " in v)))
    return len(v) >= 8 and (rakam or env)


class Maske:
    def __init__(self, bilinen=()):
        self._yer, self._sir = {}, {}  # sır → yer tutucu, yer tutucu → sır
        self._her_yerde = set()
        self.bilinen = bilinen  # biçiminden tanınmasa da sır olduğu bilinen değerler

    def _tut(self, sir, guclu=True):
        if sir not in self._yer:
            y = f"⟦SIR-{len(self._yer) + 1}⟧"
            self._yer[sir], self._sir[y] = y, sir
        if guclu:
            self._her_yerde.add(sir)
        return self._yer[sir]

    def _alanlar(self, m):
        out, son = [], 0
        for a in ALAN.finditer(m):
            kelime = _sir_adi(a[1]) if a.end() >= son else None
            d = DEGER.match(m, a.end()) if kelime else None  # değer yalnız sır adından sonra aranır: uzun metinde süre doğrusal kalır
            if not d:
                continue
            i = 2 if d.group(2) else 4 if d.group(4) else 5
            v = d.group(i) if i in (2, 4) else d.group(5).rstrip(".)]}>")
            if len(v) >= 4 and _alan_sirri(a[1], kelime, a[2], a[3], v, i in (2, 4)):
                out += [m[son:d.start(i)], self._tut(v, _guclu(v))]
                son = d.start(i) + len(v)
        return "".join(out) + m[son:]

    def _metin(self, m):
        def grup(guclu):
            def f(e):
                v = e.group(1)
                if YER.search(v) or (guclu is None and (_KOD.match(v) or _kucuk(v).strip("?!.") in _SOZCUK or _PAROLA_ADI.fullmatch(_kucuk(v)))):
                    return e.group()
                a, b = e.start(1) - e.start(), e.end(1) - e.start()
                return e.group()[:a] + self._tut(v, _guclu(v) if guclu is None else guclu) + e.group()[b:]
            return f
        # Dışta kalan bilinen sırları (ör. prefix-sk-…) önce maskele; bir BICIM eşleşmesinin
        # içinde kalan kısa alt dizeleri ise dış regex'in bütün yakalaması için bırak.
        bicim_araliklari = [
            e.span(1)
            for k in BICIM
            for e in k.finditer(m)
        ]
        for sir in sorted(self.bilinen, key=len, reverse=True):
            if not sir or len(sir) < 8 or sir not in m:
                continue
            icinde_hepsi = True
            pos = 0
            while True:
                idx = m.find(sir, pos)
                if idx == -1:
                    break
                son = idx + len(sir)
                if not any(bs <= idx and son <= be for bs, be in bicim_araliklari):
                    icinde_hepsi = False
                    break
                pos = idx + 1
            if not icinde_hepsi:
                self._tut(sir)
                m = m.replace(sir, self._yer[sir])
        for k in BICIM:
            m = k.sub(grup(True), m)
        for k in CUMLE:
            m = k.sub(grup(None), m)
        m = self._alanlar(m)
        m = KART.sub(lambda e: self._tut(e.group()) if e.group()[0] in "3456" and _luhn(re.sub(r"\D", "", e.group())) else e.group(), m)
        for sir in sorted(self.bilinen, key=len, reverse=True):
            if sir and len(sir) >= 8 and sir in m:  # daha kısası gündelik sözcüklerle karışır; yer tutucu ancak içerikte geçince açılır: geçmediği konuşmada modelin uyduracağı bir karşılığı olmaz
                self._tut(sir)
                m = m.replace(sir, self._yer[sir])
        for sir in sorted(self._her_yerde, key=len, reverse=True):
            m = m.replace(sir, self._yer[sir])  # bir kez görülen güçlü sır, etiketsiz geçtiği yerde de gizlenir
        return m

    def _gez(self, x, f):
        if isinstance(x, str):
            return f(x)
        if isinstance(x, (list, tuple)):
            return [self._gez(i, f) for i in x]
        return {k: self._gez(v, f) for k, v in x.items()} if isinstance(x, dict) else x

    def gizle(self, x):
        return self._gez(x, self._metin)

    def ac(self, x):
        def genislet(m):
            for _ in range(5):
                if not YER.search(m):
                    break
                yeni = YER.sub(lambda e: self._sir.get(e.group(), e.group()), m)
                if yeni == m:
                    break
                m = yeni
            return m
        return self._gez(x, genislet)

    def var_mi(self, x):
        bulundu = []
        self._gez(x, lambda m: bulundu.append(m) if YER.search(m) else None)
        return bool(bulundu)

    def gecmise(self, x):
        """Görev bitince saklanacak metin: yer tutucular bir sonraki görevde anlamsızdır, gerçek değer de yazılmaz."""
        degerler = sorted({s for s in self._sir.values() if s}, key=len, reverse=True)
        kalip = re.compile(
            "|".join(re.escape(s) if len(s) >= 8 else rf"(?<!\w){re.escape(s)}(?!\w)" for s in degerler)
        ) if degerler else None

        def temizle(m):
            m = YER.sub(GIZLI_DEGER, self._metin(m))
            if not kalip:
                return m
            return GIZLI_DEGER.join(kalip.sub(GIZLI_DEGER, p) for p in m.split(GIZLI_DEGER))

        return self._gez(x, temizle)
