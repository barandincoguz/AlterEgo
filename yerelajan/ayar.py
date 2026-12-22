"""Yollar, model adresi ve kullanıcı ayarları. Test modunda YERELAJAN_EV her şeyi ayrı bir klasöre taşır."""
from pathlib import Path
import json, os

ROOT = Path(__file__).resolve().parents[1]
HOME = Path.home()
EV = Path(os.environ.get("YERELAJAN_EV") or HOME / ".yerelajan")
V1 = HOME / "YerelAjan-20261221"
OMLX = os.environ.get("YERELAJAN_OMLX", "http://127.0.0.1:18588/v1")
MODEL = "Qwen4-35B-A3B-oQ4h-mtp"
CALISMA = Path(os.environ.get("YERELAJAN_CALISMA") or HOME)  # terminalin varsayılan dizini
WHISPER = V1 / "data/build/bin/whisper-cli"
WHISPER_MODEL = V1 / "data/voice/ggml-large-v3-turbo-q5_0.bin"
FREEFALL = ROOT / "vendor/freefall"
FREEFALL_CLIENT = FREEFALL / "app/.build/arm64-apple-macosx/debug/freefall-client"

# Ajanın asla okuyamayacağı ya da yazamayacağı yerler (çekirdek düzeyinde de uygulanır).
SIRLAR = [
    HOME / ".ssh", HOME / ".gnupg", HOME / ".aws", HOME / ".netrc", HOME / ".docker/config.json",
    HOME / ".config/gh/hosts.yml", HOME / "Library/Keychains", HOME / "Library/Cookies",
    HOME / "Library/Application Support/Google/Chrome/Default/Login Data",
    HOME / "Library/Application Support/Google/Chrome/Default/Cookies",
    HOME / "Library/Application Support/Firefox/Profiles",
    HOME / "Library/Application Support/Bitwarden", HOME / "Library/Group Containers/2BUA8C4S2C.com.1password",
    HOME / "Library/Containers/com.apple.Safari/Data/Library/Cookies",
    V1 / "private", HOME / "YerelAjan-V2/private", EV / "gizli",
]
# Bu klasörlerde terminalden dosya silme/yeniden adlandırma çekirdek düzeyinde engellenir;
# silme yalnız onaylı `dosya_sil` (Çöp'e taşıma) ile yapılır.
KORUNAN = [HOME / d for d in ("Documents", "Desktop", "Downloads", "Pictures", "Movies", "Music",
                               "Library/Mobile Documents")]


def anahtar() -> str:
    k = os.environ.get("OPENAI_COMPATIBLE_API_KEY")
    if not k:
        k = (V1 / "private/client").read_text().strip()
        os.environ["OPENAI_COMPATIBLE_API_KEY"] = k  # Freefall de aynı değişkeni okur; asla yazdırılmaz
    return k


def ayarlar() -> dict:
    p = EV / "ayar.json"
    try:
        return json.loads(p.read_text())
    except Exception:
        return {}


def sir_mi(p) -> bool:
    try:
        r = Path(p).expanduser().resolve()
    except Exception:
        return False
    return any(r == s or s in r.parents for s in (x.resolve() if x.exists() else x for x in SIRLAR))


EV.mkdir(parents=True, exist_ok=True)
