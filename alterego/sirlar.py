"""Buluta giden metinlerde sır maskesi: anahtar, özel anahtar, parola ve kart numarası ⟦SIR-n⟧ olur.

Tablo yalnız görev süresince bellektedir. Model bir dosyayı geri yazarken gerçek değer `ac` ile yerine konur.
IBAN, TC kimlik ve doğrulama kodu bilerek dışarıdadır (fatura gibi gündelik işler bunlara bağlı).
Kaçırma mümkündür: bu bir süzgeçtir, sır konumlarını korumanın yerine geçmez (ayar.SIRLAR).
"""
import re
from .hafiza import _luhn

_AYRAC = r"[\\\"']*\s*(?::|=)\s*[\\\"']*"           # `KEY=`, `"key": "`
_DEGER = r"[^\s\\\"',;⟦⟧]"
_RAKAMLI = rf"(?={_DEGER}*\d)"                       # düz sözcükleri ("token: gerekli") sır sanma
_PAROLA = r"(?:şifre|sifre|parola|password|passwd|passcode|pin kodu|pin)(?:m|mız|miz|n|si|sı|leri|ları)?"
KALIPLAR = [re.compile(k) for k in (
    r"(?s)(-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z))",
    r"\b((?:sk|pk|rk)[-_][A-Za-z0-9_-]{16,}|gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|xox[abprs]-[A-Za-z0-9-]{10,}|"
    r"(?:AKIA|ASIA)[0-9A-Z]{16}|AIza[0-9A-Za-z_-]{30,}|npm_[A-Za-z0-9]{30,}|glpat-[A-Za-z0-9_-]{20,}|"
    r"eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]*)",
    r"(?i)\bbearer\s+([A-Za-z0-9._~+/=-]{16,})",
    rf"(?i)(?:api[_-]?key|secret|token|access[_-]?key|auth){_AYRAC}({_RAKAMLI}{_DEGER}{{8,}})",
    rf"(?i)(?<![a-zçğıöşü]){_PAROLA}(?:{_AYRAC}|\s+is\s+)({_DEGER}{{4,}})",
    rf"(?i)(?<![a-zçğıöşü]){_PAROLA}\s+(?=\S*[a-zçğıöşü])({_RAKAMLI}{_DEGER}{{4,}})",
    r"(?i)\b(?:cvv|cvc)\W{0,3}(\d{3,4})\b",
)]
KART = re.compile(r"(?<![\dA-Za-z])(?<!\d[ -])\d(?:[ -]?\d){12,18}(?![ -]?\d)")
YER = re.compile(r"⟦SIR-\d+⟧")


class Maske:
    def __init__(self):
        self._yer, self._sir = {}, {}  # sır → yer tutucu, yer tutucu → sır

    def _tut(self, sir):
        if sir not in self._yer:
            y = f"⟦SIR-{len(self._yer) + 1}⟧"
            self._yer[sir], self._sir[y] = y, sir
        return self._yer[sir]

    def _metin(self, m):
        for sir in sorted((s for s in self._yer if len(s) >= 6), key=len, reverse=True):
            m = m.replace(sir, self._yer[sir])  # bir kez görülen sır, etiketsiz geçtiği yerde de gizlenir
        for k in KALIPLAR:
            m = k.sub(lambda e: e.group().replace(e.group(1), self._tut(e.group(1))) if not YER.search(e.group(1)) else e.group(), m)
        return KART.sub(lambda e: self._tut(e.group()) if e.group()[0] in "3456" and _luhn(re.sub(r"\D", "", e.group())) else e.group(), m)

    def _gez(self, x, f):
        if isinstance(x, str):
            return f(x)
        if isinstance(x, (list, tuple)):
            return [self._gez(i, f) for i in x]
        return {k: self._gez(v, f) for k, v in x.items()} if isinstance(x, dict) else x

    def gizle(self, x):
        return self._gez(x, self._metin)

    def ac(self, x):
        return self._gez(x, lambda m: YER.sub(lambda e: self._sir.get(e.group(), e.group()), m))

    def var_mi(self, x):
        bulundu = []
        self._gez(x, lambda m: bulundu.append(m) if YER.search(m) else None)
        return bool(bulundu)
