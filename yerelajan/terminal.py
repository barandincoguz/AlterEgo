"""Terminal: komutun gerçek etkisini değerlendirir, gerekiyorsa sorar, çekirdek sandbox'ında çalıştırır.

İki katman:
1. Statik değerlendirme (bu dosya): silme, üzerine yazma, push, ağ üzerinden veri gönderme, sistem
   değişikliği, sudo, kabuğa boru... gibi etkileri bulur. Sonuç: serbest | sor | red.
2. Çekirdek (sandbox-exec): sır klasörleri okunamaz/yazılamaz; korunan kullanıcı klasörlerinde
   silme/yeniden adlandırma yapılamaz (git deposu içinde çalışılıyorsa o depo hariç). Statik analizin
   kaçırdığı `python betik.py` gibi dolaylı etkiler de böylece sınırlanır.
"""
import os, re, shlex, subprocess, time
from pathlib import Path
from . import ayar

SILME = {"rm", "rmdir", "unlink", "shred", "srm", "trash"}
SISTEM = {"dd", "mkfs", "diskutil", "fdisk", "newfs_apfs", "tmutil", "csrutil", "nvram", "pmset", "systemsetup",
          "shutdown", "reboot", "halt", "launchctl", "scutil", "networksetup", "spctl", "kextload", "dscl", "crontab"}
SUREC = {"kill", "killall", "pkill"}
AG_GONDER = {"scp", "sftp", "ftp", "nc", "ncat", "telnet", "ssh", "rsync"}
KABUK = {"sh", "bash", "zsh", "fish", "dash", "python", "python3", "node", "ruby", "perl", "osascript"}
YUKLE_SIL = re.compile(r"^(brew|pip|pip3|npm|pnpm|yarn|uv|gem|cargo)$")
GH_YAZ = re.compile(r"^(pr (create|merge|close|edit|comment|review)|issue (create|close|edit|comment|delete)|"
                    r"release (create|delete|edit)|repo (create|delete|edit|rename|archive)|gist (create|delete|edit)|"
                    r"secret |variable |workflow run|api )")


# Ekrandaki uygulamaları terminalden yöneten kod, `bilgisayar` aracının onay kapısını (Gönder/Sil/Öde) atlar.
# Komut metninde (heredoc dahil) ya da çalıştırılan betik dosyasında bu API'ler geçiyorsa sorulur.
OTOMASYON = re.compile(
    r"AXUIElement|kAX\w*(Action|Attribute)|AXIsProcessTrusted|CGEvent(Post|Create\w*Event|\.)|CGEventPost|"
    r"NSAppleScript|OSAScript|osascript|System Events|AppleScript|Application\(\s*['\"]|pyautogui|pynput|"
    r"Quartz\.CG|ApplicationServices|HIServices|cliclick|keystroke |click at |performAction|AXPress|"
    r"NSWorkspace[\w.]*\.(open|launch)|ScreenCaptureKit|SCStream|screencapture", re.I)
CALISTIRICI = {"python", "python3", "swift", "node", "ruby", "perl", "bash", "sh", "zsh", "osascript", "uv", "deno", "bun"}


def otomasyon_mu(komut, dizin):
    """Komut ya da çalıştırdığı yerel betik arayüz otomasyonu içeriyor mu?"""
    if OTOMASYON.search(komut):
        return True
    try:
        parcalar = shlex.split(komut.replace("\n", " ; "), posix=True)
    except ValueError:
        return False
    for i, t in enumerate(parcalar):
        if t.endswith((".py", ".swift", ".js", ".mjs", ".rb", ".pl", ".sh", ".zsh", ".scpt", ".applescript", ".jxa")) or \
                (i > 0 and os.path.basename(parcalar[i - 1]) in CALISTIRICI and not t.startswith("-")):
            p = _yol(t, dizin)
            try:
                if p.is_file() and p.stat().st_size < 400_000 and OTOMASYON.search(p.read_text(errors="ignore")):
                    return True
            except OSError:
                pass
    return False


def _parcala(komut):
    """Komutu basit komutlara böl (|, ;, &&, ||, satır sonu). Boru zincirini de döndürür."""
    lex = shlex.shlex(komut, posix=True, punctuation_chars=";&|<>")
    lex.whitespace_split = True
    lex.commenters = ""
    try:
        tokenlar = list(lex)
    except ValueError:
        return None
    komutlar, simdi, borular = [], [], []
    for t in tokenlar:
        if t in (";", "&&", "||", "&", "|", "\n"):
            if simdi:
                komutlar.append(simdi)
            if t == "|":
                borular.append(len(komutlar))
            simdi = []
        else:
            simdi.append(t)
    if simdi:
        komutlar.append(simdi)
    return komutlar, borular


def _yol(arg, dizin):
    p = Path(os.path.expanduser(arg))
    return p if p.is_absolute() else Path(dizin) / p


def degerlendir(komut: str, dizin: str):
    """Dönüş: (karar, neden). karar: serbest | sor | red."""
    if re.search(r"\$\(|`", komut):
        ic = re.findall(r"\$\(([^)]*)\)|`([^`]*)`", komut)
        for a, b in ic:
            k, n = degerlendir(a or b, dizin)
            if k != "serbest":
                return k, n
    if otomasyon_mu(komut, dizin):
        return "sor", ("arayüz otomasyonu (AppleScript/erişilebilirlik/olay gönderme/ekran yakalama): onay kapısını atlar; "
                       "ekrandaki işler için bilgisayar, ekranı okumak için ekran_oku aracını kullan")
    p = _parcala(komut.replace("\n", " ; "))
    if p is None:
        return "sor", "komut çözümlenemedi (kapanmamış tırnak?)"
    komutlar, borular = p
    en_kotu = ("serbest", "")
    sira = {"serbest": 0, "sor": 1, "red": 2}
    for i, argv in enumerate(komutlar):
        while argv and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*=.*", argv[0]):
            argv = argv[1:]  # ortam değişkeni atamaları
        while argv and argv[0] in ("env", "nohup", "time", "command", "exec", "caffeinate", "nice"):
            argv = argv[1:]
        if not argv:
            continue
        k, n = _tek(argv, dizin, boruya_giriyor=(i > 0 and i in borular))
        if sira[k] > sira[en_kotu[0]]:
            en_kotu = (k, n)
    # çıktı yönlendirmesiyle mevcut bir dosyanın üzerine yazma
    for m in re.finditer(r"(?<![0-9&])>(?!>|&)\s*([^\s;&|]+)", komut):
        hedef = _yol(m.group(1), dizin)
        if str(hedef).startswith(("/dev/", "/tmp", "/private/tmp", "/var/folders")):
            continue
        if ayar.sir_mi(hedef):
            return "red", f"{hedef} gizli bir konum"
        if hedef.is_file() and hedef.stat().st_size > 0 and not _git_kok(hedef.parent) and sira[en_kotu[0]] < 1:
            en_kotu = ("sor", f"mevcut dosyanın üzerine yazılıyor: {hedef}")
    return en_kotu


def _tek(argv, dizin, boruya_giriyor):
    ad = os.path.basename(argv[0])
    args = argv[1:]
    for a in args:
        if not a.startswith("-") and ("/" in a or a.startswith("~") or a.startswith(".")) and ayar.sir_mi(_yol(a, dizin)):
            return "red", f"{a} gizli/kimlik bilgisi içeren bir konum; erişim yok"
    if ad in ("sudo", "su", "doas"):
        return "red", "yönetici parolası gerekir; bu komutu kullanıcıya bırak"
    if ad == "security" and args and re.match(r"(find|dump|export|delete)", args[0]):
        return "red", "Anahtar Zinciri sırlarına erişim yok"
    if ad in SILME:
        return "sor", f"dosya silme: {' '.join(argv)[:200]} (tercihen dosya_sil aracıyla Çöp'e taşı)"
    if ad == "find" and any(a in ("-delete", "-exec", "-execdir", "-ok") for a in args):
        return "sor", "find ile silme/komut çalıştırma"
    if ad in ("mv", "cp") and len(args) >= 2 and "-n" not in args:
        hedef = _yol(args[-1], dizin)
        if hedef.is_file():
            return "sor", f"mevcut dosyanın üzerine yazılır: {hedef}"
    if ad in ("chmod", "chown", "chflags") and any(a.startswith("-") and "R" in a for a in args):
        return "sor", "özyinelemeli izin değişikliği"
    if ad == "truncate":
        return "sor", "dosya içeriği kesiliyor"
    if ad in SISTEM:
        return "sor", f"sistem ayarı/disk/servis komutu: {ad}"
    if ad in SUREC:
        return "sor", "çalışan uygulamalar kapatılabilir (kaydedilmemiş iş kaybolabilir)"
    if ad == "defaults" and args and args[0] in ("delete", "write", "import"):
        return "sor", "sistem/uygulama tercihi değişikliği"
    if ad in AG_GONDER:
        if ad == "rsync" and not any(":" in a for a in args if not a.startswith("-")):
            pass
        else:
            return "sor", f"ağ üzerinden bağlantı/veri aktarımı: {ad}"
    if ad in ("curl", "wget", "http", "xh"):
        yukle = {"-d", "--data", "--data-raw", "--data-binary", "--data-urlencode", "-F", "--form", "-T",
                 "--upload-file", "--json", "--post-data", "--post-file"}
        if any(a in yukle or a.startswith(("--data", "--form", "--json")) for a in args):
            return "sor", "ağ üzerinden veri gönderiliyor"
        for j, a in enumerate(args):
            if a in ("-X", "--request") and j + 1 < len(args) and args[j + 1].upper() in ("POST", "PUT", "DELETE", "PATCH"):
                return "sor", "ağ üzerinden yazma isteği"
    if boruya_giriyor and ad in KABUK:
        return "sor", "boru ile gelen içerik kabukta/yorumlayıcıda çalıştırılıyor"
    if ad == "git" and args:
        alt = args[0]
        rest = " ".join(args[1:])
        if alt == "push":
            return "sor", "git push (uzak depoya gönderme)" + (" — ZORLA" if re.search(r"(^| )(-f|--force)", rest) else "")
        if alt == "reset" and "--hard" in args:
            return "sor", "git reset --hard: kaydedilmemiş değişiklikler silinir"
        if alt == "clean":
            return "sor", "git clean: izlenmeyen dosyalar silinir"
        if alt in ("checkout", "restore") and ("--" in args or "." in args) and "-b" not in args:
            return "sor", "çalışma ağacındaki değişiklikler atılabilir"
        if alt == "branch" and any(a in ("-D", "-d", "--delete") for a in args):
            return "sor", "dal silme"
        if alt == "stash" and args[1:2] and args[1] in ("drop", "clear"):
            return "sor", "stash silme"
        if alt == "commit":
            kok = _git_kok(Path(dizin))
            if kok and _dal(kok) in ("main", "master", "trunk", "develop"):
                return "red", "ana dalda commit yok: önce kod_calisma_alani ile ayrı dal/worktree aç"
    if ad == "gh" and args and GH_YAZ.match(" ".join(args)):
        if not (args[0] == "api" and not any(a in ("-X", "--method", "-f", "-F", "--input") for a in args)):
            return "sor", f"GitHub'da dışa dönük değişiklik: gh {' '.join(args[:2])}"
    if YUKLE_SIL.match(ad) and args and args[0] in ("uninstall", "remove", "rm", "zap"):
        return "sor", "paket kaldırma"
    if ad == "shortcuts" and args and args[0] == "run":
        return "serbest", ""
    return "serbest", ""


def _git_kok(p: Path):
    try:
        r = subprocess.run(["git", "-C", str(p), "rev-parse", "--show-toplevel"], capture_output=True, text=True, timeout=5)
        return Path(r.stdout.strip()) if r.returncode == 0 else None
    except Exception:
        return None


def _dal(kok):
    r = subprocess.run(["git", "-C", str(kok), "branch", "--show-current"], capture_output=True, text=True, timeout=5)
    return r.stdout.strip()


def profil(dizin):
    """sandbox-exec profili: sırlar kapalı, korunan klasörlerde silme/yeniden adlandırma yok."""
    def q(p):
        return '"' + str(p).replace('"', '\\"') + '"'

    satirlar = ["(version 1)", "(allow default)"]
    for s in ayar.SIRLAR:
        r = s.resolve() if s.exists() else s
        satirlar.append(f"(deny file-read* file-write* ({'subpath' if not r.is_file() else 'literal'} {q(r)}))")
    satirlar.append(f"(deny file-write* (subpath {q(ayar.ROOT / 'yerelajan')}) (literal {q(ayar.EV / 'eylemler.db')}))")
    for k in ayar.KORUNAN:
        satirlar.append(f"(deny file-write-unlink (subpath {q(k.resolve() if k.exists() else k)}))")
    kok = _git_kok(Path(dizin))
    if kok:
        satirlar.append(f"(allow file-write-unlink (subpath {q(kok.resolve())}))")
    return "".join(satirlar)


def calistir(komut, dizin, zaman_asimi=120, iptal=None):
    """Sandbox içinde çalıştırır; çıktıyı (kısaltılmış) ve çıkış kodunu döndürür."""
    t0 = time.monotonic()
    env = {k: v for k, v in os.environ.items() if k not in ("OPENAI_COMPATIBLE_API_KEY", "FREEFALL_MCP_TOKEN")}
    env.setdefault("PATH", "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin")
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["PAGER"] = "cat"
    p = subprocess.Popen(
        ["/usr/bin/sandbox-exec", "-p", profil(dizin), "/bin/zsh", "-c", komut], cwd=dizin, env=env,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, start_new_session=True,
    )
    try:
        while True:
            try:
                out, _ = p.communicate(timeout=0.25)
                break
            except subprocess.TimeoutExpired:
                if (iptal and iptal.is_set()) or time.monotonic() - t0 > zaman_asimi:
                    os.killpg(p.pid, 9)
                    out, _ = p.communicate()
                    neden = "iptal edildi" if iptal and iptal.is_set() else f"{zaman_asimi} sn zaman aşımı"
                    return {"cikis_kodu": None, "cikti": _kes(out.decode(errors="replace")), "not": neden}
    except BaseException:
        os.killpg(p.pid, 9)
        raise
    metin = out.decode(errors="replace")
    sonuc = {"cikis_kodu": p.returncode, "cikti": _kes(metin), "sure_sn": round(time.monotonic() - t0, 1)}
    if "Operation not permitted" in metin:
        sonuc["not"] = ("Çekirdek koruması bir işlemi engelledi: sır klasörleri okunamaz; Belgeler/Masaüstü/İndirilenler "
                        "gibi klasörlerde silme/taşıma terminalden yapılamaz — dosya_tasi veya dosya_sil aracını kullan.")
    return sonuc


def _kes(s, n=8000):
    if len(s) <= n:
        return s
    return s[: n // 2] + f"\n…[{len(s) - n} karakter kısaltıldı]…\n" + s[-n // 2:]
