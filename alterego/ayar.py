"""Yollar, model adresi ve kullanıcı ayarları. Test modunda ALTEREGO_EV her şeyi ayrı bir klasöre taşır."""
from pathlib import Path
import fcntl, json, os, re

ROOT = Path(__file__).resolve().parents[1]
HOME = Path.home()
EV = Path(os.environ.get("ALTEREGO_EV") or HOME / ".alterego")
RUNTIME = ROOT / "runtime"  # model ağırlıkları, Whisper, ptt ve yerel anahtar (git dışı)
OMLX_APP = HOME / "Applications/oMLX.app"  # tek oMLX kurulumu; AlterEgo kendi ayarlarıyla (runtime/private/omlx) çalıştırır
def yerel_url(url):
    from urllib.parse import urlsplit
    u = urlsplit(url)
    if not (re.fullmatch(r"http://127\.0\.0\.1:[0-9]{1,5}(/v1)?/?", url) and u.port):
        raise ValueError("oMLX yalnız 127.0.0.1 üzerinde çalışabilir")
    return url.rstrip("/")


OMLX = yerel_url(os.environ.get("ALTEREGO_OMLX", "http://127.0.0.1:18588/v1"))
MODEL = "Qwen4-35B-A3B-oQ4h-mtp"
CALISMA = Path(os.environ.get("ALTEREGO_CALISMA") or HOME)  # terminalin varsayılan dizini
WHISPER = RUNTIME / "whisper/whisper-cli"
WHISPER_MODEL = RUNTIME / "whisper/ggml-large-v3-turbo-q5_0.bin"
PTT = RUNTIME / "bin/ptt"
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
    RUNTIME / "private", HOME / ".omlx", EV / "gizli",
    EV / "ayar.json", EV / "oturum.json", EV / "eylemler.db", EV / "hafiza.db", EV / "iz", EV / "freefall",
    HOME / ".git-credentials", HOME / ".pypirc", HOME / ".kube", HOME / ".config/gcloud", HOME / ".password-store",
    HOME / ".config/op", HOME / ".zsh_history", HOME / ".bash_history", HOME / ".zsh_sessions",
    HOME / "Library/Application Support/1Password", HOME / "Library/Safari",
]
# Tarayıcı profillerindeki çerez/parola veritabanları (her profil: Default, Profile 1, …).
# Dosya ADINA göre (üst klasör yeniden adlandırılsa da eşleşir; APFS büyük/küçük harf duyarsız, çekirdek gerçek adı görür)
SIR_DESEN = [
    r"/(client_secret[^/]*\.json|credentials\.json|google[-_]?oauth[^/]*\.json)$",
    r"/(Cookies|Login Data|Login Data For Account|Web Data|Local State)(-journal|-wal|-shm)?$",
    r"/(cookies\.sqlite|logins\.json|key[34]\.db|signons\.sqlite|cert9\.db)(-wal|-shm)?$",
    r"/Library/Application Support/(Google/Chrome[^/]*|BraveSoftware/Brave-Browser[^/]*|Microsoft Edge[^/]*|Arc/User Data|"
    r"Vivaldi|Chromium|com\.operasoftware\.Opera)/[^/]+/(Network/)?(Cookies|Login Data|Login Data For Account|Web Data)",
    r"/Library/Application Support/(Google/Chrome[^/]*|BraveSoftware/Brave-Browser[^/]*|Microsoft Edge[^/]*|Arc/User Data)/Local State",
    r"/Library/Application Support/Firefox/Profiles/",
]
TARAYICI_KOKLERI = [HOME / "Library/Application Support" / x for x in (
    "Google", "Google/Chrome", "BraveSoftware", "BraveSoftware/Brave-Browser", "Microsoft Edge", "Arc", "Arc/User Data",
    "Vivaldi", "Chromium", "com.operasoftware.Opera", "Firefox", "Firefox/Profiles")]
# Bu klasörlerde terminalden dosya silme/yeniden adlandırma çekirdek düzeyinde engellenir;
# silme yalnız onaylı `dosya_sil` (Çöp'e taşıma) ile yapılır.
KORUNAN = [HOME / d for d in ("Documents", "Desktop", "Downloads", "Pictures", "Movies", "Music",
                               "Library/Mobile Documents")]


def anahtar() -> str:
    k = os.environ.get("OPENAI_COMPATIBLE_API_KEY")
    if not k:
        k = (RUNTIME / "private/client").read_text().strip()
        os.environ["OPENAI_COMPATIBLE_API_KEY"] = k  # Freefall de aynı değişkeni okur; asla yazdırılmaz
    return k


def ayarlar() -> dict:
    p = EV / "ayar.json"
    try:
        return json.loads(p.read_text())
    except Exception:
        return {}


def ayar_yaz(**alanlar) -> None:
    """ayar.json'daki yalnız bu alanları değiştirir (None siler). Okunamayan dosyanın üstüne yazmaz: içinde başka ayarlar var."""
    p = EV / "ayar.json"
    p.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with open(os.open(EV / "ayar.kilit", os.O_WRONLY | os.O_CREAT, 0o600), "w") as kilit:
        fcntl.flock(kilit, fcntl.LOCK_EX)  # görev ile arayüz ayrı süreçlerden aynı anda yazabilir; dosya kapanınca açılır
        x = json.loads(p.read_text()) if p.exists() else {}
        if not isinstance(x, dict):
            raise ValueError("ayar.json bozuk")
        x = {k: v for k, v in {**x, **alanlar}.items() if v is not None}
        tmp = p.with_suffix(".yeni")
        with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
            json.dump(x, f, ensure_ascii=False, indent=2)
        os.replace(tmp, p)


def sir_mi(p) -> bool:
    """Sır/kimlik bilgisi konumu mu? APFS büyük/küçük harf duyarsız: ~/.SSH de ~/.ssh'tir."""
    try:
        r = str(Path(p).expanduser().resolve()).casefold()
    except Exception:
        return False
    for x in SIRLAR:
        try:
            s = str(x.resolve()).casefold()
        except OSError:
            s = str(x).casefold()
        if r == s or r.startswith(s + "/"):
            return True
    return any(re.search(d, r, re.I) for d in SIR_DESEN)


# Ajanın kendi kodu, ayarları, defteri, yedekleri: terminal/python asla yazamaz (onaylı komut dahil).
DAIMA_KORUNAN = [ROOT, EV / "oturum.json", EV / "hafiza", EV / "google_araclar.json", EV / "ayar.json", EV / "eylemler.db", EV / "hafiza.db", EV / "iz", EV / "gizli", EV / "yedek",
                 EV / "is-defteri.jsonl",
                 EV / "zamanli", EV / "calisma_alanlari.json", EV / "freefall", HOME / ".local/bin"]


def kullanici_alanlari():
    """Kişisel içerik: ana klasördeki noktasız her şey (Library hariç), uygulama verileri, harici diskler. Onaysız terminal
    komutları burada yeni dosya oluşturabilir ama mevcut dosyayı değiştiremez, silemez, üzerine taşıyamaz."""
    out = []
    try:
        out = [p for p in HOME.iterdir() if not p.name.startswith(".") and p.name != "Library"]
    except OSError:
        pass
    out += [HOME / "Library" / d for d in ("Mobile Documents", "Mail", "Messages", "Group Containers", "Containers",
                                            "Application Support", "Safari", "Calendars", "Accounts", "Notes")]
    return out + [Path("/Volumes")]


def kalicilik():
    """Oturum açılışında/komut öncesi çalışan yerler ve kurulu uygulamalar: onaysız komut yazamaz (kalıcı arka kapı olmasın)."""
    adaylar = [HOME / x for x in ("Library/LaunchAgents", ".zshrc", ".zprofile", ".zshenv", ".zlogin", ".zlogout", ".bashrc",
                                  ".bash_profile", ".profile", ".config/fish", ".gitconfig", ".config/git", ".ssh",
                                  ".local/bin", ".config/zsh", ".claude", ".oh-my-zsh", ".cargo/bin", ".npmrc", ".vimrc",
                                  ".config/nvim", ".tmux.conf", ".bun/bin", "go/bin", ".hammerspoon", ".config/direnv",
                                  ".envrc", ".curlrc", ".wgetrc", ".netrc", ".config/pip", ".pip", ".config/yt-dlp", ".yt-dlp",
                                  "yt-dlp.conf", ".config/wget", ".docker", ".condarc", "Applications")] + [Path(x) for x in ("/Applications", "/opt/homebrew/bin", "/opt/homebrew/sbin", "/usr/local/bin")]
    out = []
    for p in adaylar:
        out.append(p)
        try:
            r = p.resolve()
            if r != p:
                out.append(r)
        except OSError:
            pass
    return out


EV.mkdir(parents=True, exist_ok=True, mode=0o700)
