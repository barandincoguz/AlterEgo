"""Terminal: komutun etkisini değerlendirir, gerekiyorsa sorar, çekirdek sandbox'ında çalıştırır.

Asıl güvence çekirdektedir (profil()); komut metnine bakan analiz atlatılabilir (bash -c, python -c…) diye ona
güvenilmez, yalnız onay sorulacak işleri ve kullanıcıya gösterilecek nedeni belirler.
- Onaysız komut: kullanıcı alanlarında yalnız YENİ dosya oluşturabilir (mevcut dosya değiştirilemez/silinemez/üzerine
  taşınamaz), kalıcılık noktalarına (LaunchAgents, kabuk/git ayarı) yazamaz, ağa yalnız şeffaf indirme/kurulum
  araçlarıyla çıkar. İstisna: ajanın kendi dalındaki (ajan/…) çalışma ağacı.
- Onaylı komut (kullanıcı tam komutu görüp onaylar): bu kısıtlar kalkar.
- Her durumda: sırlar okunamaz; ajanın kodu, ayarı, defteri ve yedekleri yazılamaz; Belgeler/Masaüstü/İndirilenler/
  iCloud'da silme yalnız onaylı dosya_sil (Çöp) ile.
"""
import os, re, shlex, subprocess, threading, time
from pathlib import Path
from . import ayar

SILME = {"rm", "rmdir", "unlink", "shred", "srm", "trash"}
SISTEM = {"dd", "mkfs", "diskutil", "fdisk", "newfs_apfs", "tmutil", "csrutil", "nvram", "pmset", "systemsetup",
          "shutdown", "reboot", "halt", "launchctl", "scutil", "networksetup", "spctl", "kextload", "dscl", "crontab"}
# SISTEM programlarının yalnız durum okuyan biçimleri (tüm argümanlar eşleşmeli): "pil yüzde kaç" onay istemesin.
SALT_OKUR = {
    "pmset": r"-g( [a-z]+)?", "csrutil": r"status", "spctl": r"--status",
    "networksetup": r"-(get|list|show)[a-z]+( [^-].*)?", "scutil": r"--get \w+|--dns|--proxy|--nwi",
    "diskutil": r"(list|info|apfs list)( [\w/. -]+)?",
    "tmutil": r"status|latestbackup|listbackups|destinationinfo|listlocalsnapshots /",
}
# Ses düzeyi: arayüz yönetmeyen, geri alınabilir tek AppleScript. Her -e satırı tümüyle bu biçimde olmalı.
SES_DUZEYI = re.compile(r"set volume (output volume \d{1,3}|output muted (true|false)|(with|without) output muted)|"
                        r"get volume settings|output (volume|muted) of \(?get volume settings\)?", re.I)


def _ses_duzeyi_mi(komut):
    if re.search(r"[;|&<>$`\\\n]", komut):
        return False
    try:
        p = shlex.split(komut)
    except ValueError:
        return False
    return (len(p) >= 3 and len(p) % 2 == 1 and p[0] == "osascript" and all(x == "-e" for x in p[1::2])
            and all(SES_DUZEYI.fullmatch(x.strip()) for x in p[2::2]))


SUREC = {"kill", "killall", "pkill"}
# Komutu korumalı alanın dışındaki (zaten çalışan) bir süreçte çalıştıranlar: çekirdek profili orada geçmez.
DIS_SUREC = {"docker", "podman", "nerdctl", "orb", "orbctl", "colima", "limactl", "lima", "tmux", "screen", "at", "batch",
             "automator", "osacompile"}
TERMINAL_UYG = re.compile(r"(?i)terminal|iterm|ghostty|warp|kitty|alacritty|wezterm|hyper|script editor|automator|shortcuts")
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
# sandbox-exec altındaki süreç, profil izin verse de başka uygulamaya Apple olayı gönderemez (-10004): alıcı uygulama reddeder.
BETIK_GEREK = ("Terminal ve Python korumalı alanda çalışır; macOS oradan uygulamalara AppleScript gönderilmesini onay verilse de "
               "engeller. Aynı AppleScript'i `uygulama_betigi` aracıyla çalıştır.")


def apple_olayi(metin):
    """Komut ya da kod başka bir uygulamaya AppleScript/JXA mı gönderiyor? (yalnız metin arayan salt-okur komut değil)"""
    return bool(re.search(r"\b(?:NSAppleScript|OSAScript)\b", metin) or "osascript" in metin and
                re.search(r"\btell\s+app(?:lication)?\b|\bApplication\(", metin)) and not salt_okur(metin)


MAS_KOK = re.compile(r"(?:^|[\n;&|(]\s*)(?:sudo\s+)?mas\s+(?:install|get|purchase|lucky|uninstall|update|upgrade)\b")
MAS_GEREK = ("`mas` ile kurma/kaldırma yönetici parolası ister, buradan çalışmaz. `mas search ad` ile kimliği bul, uygulama_ac ile "
             "macappstore://apps.apple.com/app/id<kimlik> sayfasını aç; Al düğmesine ve Apple Kimliği onayına kullanıcı basar.")


def yonlendir(metin):
    """Onay verilse de çalışamayacak komut için doğru yolu söyler; yoksa None."""
    return BETIK_GEREK if apple_olayi(metin) else MAS_GEREK if MAS_KOK.search(metin) else None


CALISTIRICI = {"python", "python3", "swift", "node", "ruby", "perl", "bash", "sh", "zsh", "osascript", "uv", "deno", "bun"}


def _var_mi(p):
    try:
        return p.exists()
    except (OSError, ValueError):
        return False


def _dizin_mi(p):
    try:
        return p.is_dir()
    except (OSError, ValueError):
        return False


def _dosya_mi(p):
    try:
        return p.is_file()
    except (OSError, ValueError):
        return False


def _bag_mi(p):
    try:
        return p.is_symlink()
    except (OSError, ValueError):
        return False


def _satir_hazirla(komut):
    """Tırnak dışındaki (ve çift tırnak içindeki) satır devamlarını birleştir, kalan satır sonlarını ' ; ' yap."""
    out, i, n, tirnak = [], 0, len(komut), None
    while i < n:
        c = komut[i]
        if tirnak == "'":
            out.append(c)
            if c == "'":
                tirnak = None
            i += 1
        elif tirnak == '"':
            if c == "\\" and i + 1 < n and komut[i + 1] == "\n":
                i += 2
                continue
            if c == "\\" and i + 1 < n:
                out.append(komut[i:i + 2])
                i += 2
                continue
            out.append(c)
            if c == '"':
                tirnak = None
            i += 1
        else:
            if c == "\\" and i + 1 < n and komut[i + 1] == "\n":
                i += 2
                continue
            if c == "\\" and i + 1 < n:
                out.append(komut[i:i + 2])
                i += 2
                continue
            if c in ("'", '"'):
                tirnak = c
                out.append(c)
                i += 1
            elif c == "\n":
                out.append(" ; ")
                i += 1
            else:
                out.append(c)
                i += 1
    return "".join(out)


def otomasyon_mu(komut, dizin):
    """Komut ya da çalıştırdığı yerel betik arayüz otomasyonu içeriyor mu?"""
    if OTOMASYON.search(komut):
        return True
    try:
        parcalar = shlex.split(_satir_hazirla(komut), posix=True)
    except ValueError:
        return False
    for i, t in enumerate(parcalar):
        if t.endswith((".py", ".swift", ".js", ".mjs", ".rb", ".pl", ".sh", ".zsh", ".scpt", ".applescript", ".jxa")) or \
                (i > 0 and os.path.basename(parcalar[i - 1]) in CALISTIRICI and not t.startswith("-")):
            p = _yol(t, dizin)
            try:
                if p.is_file() and p.stat().st_size < 400_000 and OTOMASYON.search(p.read_text(errors="ignore")):
                    return True
            except (OSError, ValueError):
                pass
    return False


_YONLENDIRME_SIRA = ("<<<", "&>>", "<<", ">>", ">&", "<&", "<>", ">|", "&>", "<", ">")
_AYIRAC_SIRA = (";;&", ";;", ";&", ";|", "|&", "||", "&&", "|", ";", "&", "(", ")", "\n")


def _parcala(komut):
    """Komutu tırnaksız/kaçışsız ayırıcılarda böl (|, ;, &&, ||, |&, parantez, satır sonu). Boru zincirini de döndürür."""
    parcalar, borular = [], []
    bas, i, n, tirnak = 0, 0, len(komut), None

    def ekle(bitis):
        seg = komut[bas:bitis]
        if not seg.strip():
            return True
        try:
            argv = shlex.split(seg, posix=True)
        except ValueError:
            return False
        if argv:
            parcalar.append(argv)
        return True

    while i < n:
        c = komut[i]
        if tirnak == "'":
            if c == "'":
                tirnak = None
            i += 1
        elif tirnak == '"':
            if c == "\\" and i + 1 < n:
                i += 2
                continue
            if c == '"':
                tirnak = None
            i += 1
        else:
            if c == "\\" and i + 1 < n:
                i += 2
                continue
            if c in ("'", '"'):
                tirnak = c
                i += 1
                continue
            eslesen_y = next((op for op in _YONLENDIRME_SIRA if komut.startswith(op, i)), None)
            if eslesen_y:
                i += len(eslesen_y)
                continue
            eslesen_a = next((op for op in _AYIRAC_SIRA if komut.startswith(op, i)), None)
            if eslesen_a:
                if not ekle(i):
                    return None
                if eslesen_a in ("|", "|&"):
                    borular.append(len(parcalar))
                i += len(eslesen_a)
                bas = i
                continue
            i += 1
    if tirnak is not None or not ekle(n):
        return None
    return parcalar, borular


def _yol(arg, dizin):
    p = Path(os.path.expanduser(arg))
    return p if p.is_absolute() else Path(dizin) / p


ON_EK = ("env", "nohup", "time", "command", "exec", "caffeinate", "nice", "builtin", "noglob", "nocorrect")
_ORTAM_ATAMA = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=.*")
_TEHLIKELI_ORTAM = re.compile(
    r"^(GIT_(CONFIG|SSH|EXEC_PATH|DIR|WORK_TREE|ASKPASS|EDITOR|PAGER|TEMPLATE)\w*|"
    r"DYLD_\w*|LD_\w*|BASH_ENV|ENV|ZDOTDIR|PROMPT_COMMAND|"
    r"PIP_CONFIG_FILE|CURL_HOME|PYTHONSTARTUP|PYTHONPATH|NODE_OPTIONS|RUBYOPT|PERL5OPT|PATH|HOME)="
)


def _ortam_atamalari(argv):
    """Komut başındaki ortam atamaları ile env/sarmalayıcı ve export içindeki tüm VAR=val atamalarını döndür."""
    atamalar, i = [], 0
    while i < len(argv) and argv[i] in ("{", "(", "!"):
        i += 1
    while i < len(argv):
        t = argv[i]
        ad = os.path.basename(t)
        if _ORTAM_ATAMA.match(t):
            atamalar.append(t)
            i += 1
        elif ad in ON_EK:
            i += 1
            while i < len(argv):
                a = argv[i]
                if _ORTAM_ATAMA.match(a):
                    atamalar.append(a)
                    i += 1
                elif a.startswith("-"):
                    if ad == "env" and (
                        a in ("-S", "--split-string") or a.startswith("--split-string=")
                        or (not a.startswith("--") and "S" in a[1:])
                    ):
                        return atamalar  # payload degerlendir()'de özyinelemeli incelenir
                    i += 1
                    if ad == "env" and a in ("-u", "-C", "-P", "--unset", "--chdir") and i < len(argv):
                        i += 1
                    elif ad == "exec" and a == "-a" and i < len(argv):
                        i += 1
                    elif ad == "nice" and a == "-n" and i < len(argv):
                        i += 1
                    elif i < len(argv) and argv[i].isdigit():
                        i += 1
                else:
                    break
        elif ad == "export":
            for a in argv[i + 1:]:
                if _ORTAM_ATAMA.match(a):
                    atamalar.append(a)
            break
        else:
            break
    return atamalar


def _env_ozel_degerlendir(argv, dizin, _derinlik=0):
    """env -S/--split-string yükünü özyinelemeli değerlendir; env -P için 'sor' döndür."""
    sira = {"serbest": 0, "sor": 1, "red": 2}
    en_kotu = ("serbest", "")
    i = 0
    while i < len(argv) and argv[i] in ("{", "(", "!"):
        i += 1
    while i < len(argv):
        t = argv[i]
        ad = os.path.basename(t)
        if _ORTAM_ATAMA.match(t):
            i += 1
        elif ad in ON_EK:
            i += 1
            while i < len(argv):
                a = argv[i]
                if _ORTAM_ATAMA.match(a):
                    i += 1
                elif a.startswith("-"):
                    if ad == "env":
                        if a == "--split-string":
                            payload = argv[i + 1] if i + 1 < len(argv) else ""
                            if not payload or _derinlik >= 5:
                                return "sor", "env --split-string komutu çözümlenemedi"
                            k, n = degerlendir(payload, dizin, _derinlik=_derinlik + 1)
                            return (k, n) if sira[k] > sira[en_kotu[0]] else en_kotu
                        if a.startswith("--split-string="):
                            payload = a.split("=", 1)[1]
                            if not payload or _derinlik >= 5:
                                return "sor", "env --split-string komutu çözümlenemedi"
                            k, n = degerlendir(payload, dizin, _derinlik=_derinlik + 1)
                            return (k, n) if sira[k] > sira[en_kotu[0]] else en_kotu
                        if not a.startswith("--") and "S" in a[1:]:
                            idx = a.index("S", 1)
                            payload = a[idx + 1:] if idx + 1 < len(a) else (argv[i + 1] if i + 1 < len(argv) else "")
                            if not payload or _derinlik >= 5:
                                return "sor", "env -S komutu çözümlenemedi"
                            k, n = degerlendir(payload, dizin, _derinlik=_derinlik + 1)
                            return (k, n) if sira[k] > sira[en_kotu[0]] else en_kotu
                        if a == "-P" or (not a.startswith("--") and "P" in a[1:]):
                            en_kotu = ("sor", "env -P ile PATH değiştiriliyor")
                            i += 2 if a == "-P" and i + 1 < len(argv) else 1
                            continue
                    i += 1
                    if ad == "env" and a in ("-u", "-C", "--unset", "--chdir") and i < len(argv):
                        i += 1
                    elif ad == "exec" and a == "-a" and i < len(argv):
                        i += 1
                    elif ad == "nice" and a == "-n" and i < len(argv):
                        i += 1
                    elif i < len(argv) and argv[i].isdigit():
                        i += 1
                else:
                    break
        else:
            break
    return en_kotu


def _sadelestir(argv):
    """Baştaki {, (, ! ile ortam atamalarını ve sarmalayıcıları (env, nohup, time…) at: asıl çalışan program kalsın."""
    while argv and argv[0] in ("{", "(", "!"):
        argv = argv[1:]
    while argv and _ORTAM_ATAMA.match(argv[0]):
        argv = argv[1:]
    while argv and os.path.basename(argv[0]) in ON_EK:
        ad = os.path.basename(argv[0])
        argv = argv[1:]
        while argv and (argv[0].startswith("-") or _ORTAM_ATAMA.match(argv[0])):
            a = argv[0]
            if ad == "env" and (
                a in ("-S", "--split-string") or a.startswith("--split-string=")
                or (not a.startswith("--") and "S" in a[1:])
            ):
                return argv  # -S/--split-string yükünü yutma
            argv = argv[1:]  # env -i, nice -n 5, exec -a ls, VAR=x …
            if argv and (
                (ad == "env" and a in ("-u", "-C", "-P", "--unset", "--chdir"))
                or (ad == "exec" and a == "-a")
                or (ad == "nice" and a == "-n")
                or argv[0].isdigit()
            ):
                argv = argv[1:]
    return argv


GIT_DEGERLI = {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--exec-path", "--config-env", "--super-prefix"}


def _git_hedef(args, dizin):
    """git'in alt komuttan önceki -C ve --git-dir seçeneklerini sırayla çözümle."""
    hedef, git_dir, i = Path(dizin), None, 0
    while i < len(args) and args[i].startswith("-"):
        a = args[i]
        if a == "-C" and i + 1 < len(args):
            hedef = _yol(args[i + 1], str(hedef))
            i += 2
        elif a.startswith("-C") and len(a) > 2:
            hedef = _yol(a[2:], str(hedef))
            i += 1
        elif a == "--git-dir" and i + 1 < len(args):
            git_dir = _yol(args[i + 1], str(hedef))
            i += 2
        elif a.startswith("--git-dir="):
            git_dir = _yol(a.split("=", 1)[1], str(hedef))
            i += 1
        elif a in GIT_DEGERLI:
            i += 2
        else:
            i += 1
    if git_dir is not None:
        return git_dir.parent if git_dir.name == ".git" and _var_mi(git_dir) else git_dir
    return hedef


def _git_alt(args):
    """git'in genel seçeneklerini (-C yol, -c a=b, --no-pager…) atla. Dönüş: (alt komut, kalan argümanlar, -c değerleri)."""
    i, cler = 0, []
    while i < len(args) and args[i].startswith("-"):
        a = args[i]
        if a in GIT_DEGERLI:
            if a == "-c" and i + 1 < len(args):
                cler.append(args[i + 1])
            i += 2
        else:
            if a.startswith("-c") and len(a) > 2:
                cler.append(a[2:])
            i += 1
    return (args[i] if i < len(args) else ""), args[i + 1:], cler


# Depoyu değiştiren git alt komutları: kullanıcının deposunda onaysız çalışırsa çekirdek yazmayı keser ve git
# yarım kilit dosyası (.git/index.lock) bırakır; bu yüzden önceden sorulur.
GIT_YAZAN = {"commit", "merge", "rebase", "cherry-pick", "revert", "am", "apply", "pull", "fetch", "checkout", "switch",
             "restore", "reset", "stash", "add", "rm", "mv", "notes", "gc", "prune", "repack", "update-index", "worktree",
             "submodule", "lfs", "sparse-checkout", "maintenance"}


def _kullanici_alaninda(p):
    r = _r(p)
    return any(r == _r(a) or _r(a) in r.parents for a in ayar.kullanici_alanlari())


TEHLIKELI_GIT_AYAR = re.compile(r"(?i)^(alias\.|core\.(hookspath|fsmonitor|sshcommand|pager|editor|askpass)|credential\.|"
                                r"url\..*insteadof|include\.|includeif\.|filter\.|diff\..*\.(command|textconv)|"
                                r"remote\..*\.(url|pushurl)|protocol\.|http\..*proxy)")


def degerlendir(komut: str, dizin: str, _derinlik=0):
    """Dönüş: (karar, neden). karar: serbest | sor | red. Etkinin asıl sınırı çekirdek profilidir (profil());
    bu katman onay sorulacak işleri belirler ve kullanıcıya anlamlı bir neden gösterir."""
    sira = {"serbest": 0, "sor": 1, "red": 2}
    en_kotu = ("serbest", "")
    if _derinlik > 5:
        return "sor", "iç içe komut derinliği aşıldı"
    if _ses_duzeyi_mi(komut):
        return en_kotu
    if re.search(r"\$\(|`|<\(|>\(", komut):
        ic = re.findall(r"\$\(([^)]*)\)|`([^`]*)`|[<>]\(([^)]*)\)", komut)
        for a, b_, c in ic:
            k, n = degerlendir(a or b_ or c, dizin, _derinlik=_derinlik + 1)
            if sira[k] > sira[en_kotu[0]]:
                en_kotu = (k, n)
    if otomasyon_mu(komut, dizin):
        return "sor", ("arayüz otomasyonu (AppleScript/erişilebilirlik/olay gönderme/ekran yakalama): onay kapısını atlar; "
                       "ekrandaki işler için bilgisayar, ekranı okumak için ekran_oku aracını kullan")
    p = _parcala(_satir_hazirla(komut))
    if p is None:
        return "sor", "komut çözümlenemedi (kapanmamış tırnak?)"
    komutlar, borular = p
    for argv in komutlar:
        for a in _ortam_atamalari(argv):
            if _TEHLIKELI_ORTAM.match(a):
                return "sor", f"komutun davranışını değiştiren ortam değişkeni: {a.split('=', 1)[0]}"
        k, n = _env_ozel_degerlendir(argv, dizin, _derinlik=_derinlik)
        if sira[k] > sira[en_kotu[0]]:
            en_kotu = (k, n)
    for i, argv in enumerate(komutlar):
        argv = _sadelestir(argv)
        if not argv:
            continue
        k, n = _tek(argv, dizin, boruya_giriyor=(i > 0 and i in borular), _derinlik=_derinlik)
        if sira[k] > sira[en_kotu[0]]:
            en_kotu = (k, n)
    # çıktı yönlendirmesiyle mevcut bir dosyanın üzerine yazma (>, 1>, >|, &>; ~ ve $HOME/$PWD açılır)
    for m in re.finditer(r"(?:(?<![>&0-9])|(?<=[1&]))>\|?(?!>|&)\s*([^\s;&|<>]+)", komut):
        hedef_metin = m.group(1).replace("$HOME", str(ayar.HOME)).replace("${HOME}", str(ayar.HOME)) \
            .replace("$PWD", dizin).replace("${PWD}", dizin)
        hedef = _yol(hedef_metin, dizin)
        if str(hedef).startswith(("/dev/", "/tmp", "/private/tmp", "/var/folders", "/private/var/folders")):
            continue
        if ayar.sir_mi(hedef):
            return "red", f"{hedef} gizli bir konum"
        try:
            dolu = hedef.is_file() and hedef.stat().st_size > 0
        except (OSError, ValueError):
            dolu = False
        if dolu and not _git_kok(hedef.parent) and sira[en_kotu[0]] < 1:
            en_kotu = ("sor", f"mevcut dosyanın üzerine yazılıyor: {hedef}")
    return en_kotu


def _tek(argv, dizin, boruya_giriyor, _derinlik=0):
    ad = os.path.basename(argv[0])
    args = argv[1:]
    if argv[0].startswith("$") or "$" in ad:
        return "sor", "komut adı değişkenle veriliyor; neyin çalışacağı bilinemiyor"
    for a in args:
        if not a.startswith("-") and ("/" in a or a.startswith("~") or a.startswith(".")) and ayar.sir_mi(_yol(a, dizin)):
            return "red", f"{a} gizli/kimlik bilgisi içeren bir konum; erişim yok"
    # İç içe komutlar: bash -c '…', eval …, xargs komut …
    if ad in ("sh", "bash", "zsh", "dash", "fish", "ksh") and "-c" in args:
        j = args.index("-c")
        if j + 1 < len(args):
            return degerlendir(args[j + 1], dizin, _derinlik=_derinlik + 1)
    if ad == "eval":
        return degerlendir(" ".join(args), dizin, _derinlik=_derinlik + 1)
    if ad == "xargs":
        j = 0
        while j < len(args) and args[j].startswith("-"):
            j += 2 if args[j] in ("-I", "-n", "-P", "-L", "-s", "-E", "-d", "-J", "-R", "-S") else 1
        if j < len(args):
            k, n = _tek(_sadelestir(args[j:]) or args[j:], dizin, False, _derinlik=_derinlik)
            if k != "serbest":
                return k, n + " (xargs ile)"
            if os.path.basename(args[j]) in KABUK | CALISTIRICI:
                return "sor", "xargs ile yorumlayıcı çalıştırılıyor"
    if ad in ("sudo", "su", "doas"):
        return "red", "yönetici parolası gerekir; bu komutu kullanıcıya bırak"
    if ad == "security":
        alt = next((a for a in args if not a.startswith("-")), "")
        if alt not in ("list-keychains", "show-keychain-info", "verify-cert", "find-certificate", "find-identity", ""):
            return "red", "Anahtar Zinciri sırlarına/ayarlarına erişim yok"
        if "-i" in args:
            return "red", "security etkileşimli kip"
    if ad in SILME:
        return "sor", f"dosya silme: {' '.join(argv)[:200]} (tercihen dosya_sil aracıyla Çöp'e taşı)"
    if ad == "find" and any(a in ("-delete", "-exec", "-execdir", "-ok", "-okdir") for a in args):
        return "sor", "find ile silme/komut çalıştırma"
    if ad in ("mv", "cp", "install", "ditto", "ln") and len(args) >= 2 and "-n" not in args:
        kaynak = [a for a in args[:-1] if not a.startswith("-")]
        hedef = _yol(args[-1], dizin)
        adaylar = [hedef / Path(k).name for k in kaynak] if _dizin_mi(hedef) else [hedef]
        if any(_dosya_mi(h) or _bag_mi(h) for h in adaylar):
            return "sor", f"mevcut dosyanın üzerine yazılır: {next(h for h in adaylar if _var_mi(h) or _bag_mi(h))}"
    if ad in ("chmod", "chown", "chflags") and any(a.startswith("-") and "R" in a for a in args):
        return "sor", "özyinelemeli izin değişikliği"
    if ad == "truncate":
        return "sor", "dosya içeriği kesiliyor"
    if ad in SISTEM and not re.fullmatch(SALT_OKUR.get(ad, r"(?!)"), " ".join(args), re.I):
        return "sor", f"sistem ayarı/disk/servis komutu: {ad}"
    if ad in SUREC:
        return "sor", "çalışan uygulamalar kapatılabilir (kaydedilmemiş iş kaybolabilir)"
    if ad == "defaults":
        alt = next((a for j, a in enumerate(args) if not a.startswith("-") and (j == 0 or args[j - 1] != "-host")), "")
        if alt in ("delete", "write", "import", "rename"):
            return "sor", "sistem/uygulama tercihi değişikliği"
    if ad == "shortcuts" and args and args[0] in ("run", "sign"):
        return "sor", "Kestirme çalıştırma (her şeyi yapabilir: mesaj, e-posta, dosya…)"
    if ad == "open":  # çekirdek de onaysız `open`ı durdurur (profil: lsopen)
        return "sor", "open, hedefi korumalı alanın dışında açar (dosya, adres ve uygulama için uygulama_ac aracı var)"
    if ad in AG_GONDER or ad == "rclone":
        if ad in ("rsync", "rclone") and not any(":" in a for a in args if not a.startswith("-")):
            if ad == "rsync" and any(a.startswith("--delete") or a.startswith("--remove-source") for a in args):
                return "sor", "rsync hedefte/kaynakta dosya siliyor"
        else:
            return "sor", f"ağ üzerinden bağlantı/veri aktarımı: {ad}"
    if ad in ("curl", "wget", "http", "xh"):
        for j, a in enumerate(args):
            if re.match(r"^--(data|form|json|upload-file|post-|body-|method|request|config|header-file)", a) or \
                    a in ("-T", "-K") or re.match(r"^-[A-Za-z]*[dFTXK]", a):
                if a.startswith(("-X", "--request", "--method")):
                    deger = a[2:] if a.startswith("-X") and len(a) > 2 else (a.split("=", 1)[1] if "=" in a else
                                                                              (args[j + 1] if j + 1 < len(args) else ""))
                    if deger.upper() in ("GET", "HEAD", "OPTIONS"):
                        continue
                return "sor", "ağ üzerinden veri gönderiliyor/yazma isteği"
            if ad in ("http", "xh") and re.match(r"^[\w.-]+(:=|=|@)", a):
                return "sor", "ağ üzerinden veri gönderiliyor"
    if ad in ("ffmpeg", "ffprobe"):
        girdi = {args[j + 1] for j, a in enumerate(args[:-1]) if a == "-i"}
        if any("://" in a and a not in girdi for a in args) or any(a in ("-attach", "-dump_attachment") for a in args):
            return "sor", "ffmpeg ağa çıktı yazıyor ya da dosya ekliyor"
    if boruya_giriyor and ad in KABUK and not (args[:2] == ["-m", "json.tool"]):
        return "sor", "boru ile gelen içerik kabukta/yorumlayıcıda çalıştırılıyor"
    if ad == "git":
        alt, rest, cler = _git_alt(args)
        if any(TEHLIKELI_GIT_AYAR.match(c) for c in cler):
            return "sor", "git -c ile komut çalıştırabilen/uzak adresi değiştiren ayar"
        r = " ".join(rest)
        if alt == "push":
            return "sor", "git push (uzak depoya gönderme)" + (" — ZORLA" if re.search(r"(^| )(-f|--force)", r) else "")
        if alt == "reset" and any(a in ("--hard", "--merge", "--keep") for a in rest):
            return "sor", "git reset: kaydedilmemiş değişiklikler silinebilir"
        if alt == "clean":
            return "sor", "git clean: izlenmeyen dosyalar silinir"
        if alt in ("checkout", "restore", "switch") and ("--" in rest or "." in rest or any(
                a in ("-f", "--force", "--discard-changes", "--overwrite-ignore") for a in rest)) and "-b" not in rest:
            return "sor", "çalışma ağacındaki değişiklikler atılabilir"
        if alt == "branch" and any(a in ("-D", "--delete") or (a == "-d" and "--force" in rest) for a in rest):
            return "sor", "dal silme"
        if alt == "worktree" and rest[:1] == ["remove"] and any(a in ("-f", "--force") for a in rest):
            return "sor", "değişiklikli worktree siliniyor"
        if alt == "stash" and rest[:1] and rest[0] in ("drop", "clear"):
            return "sor", "stash silme"
        if alt == "config" and any(TEHLIKELI_GIT_AYAR.match(a) for a in rest if not a.startswith("-")):
            return "sor", "git ayarıyla komut takma adı/kanca/uzak adres değişikliği"
        if alt == "config" and "--global" in rest and len([a for a in rest if not a.startswith("-")]) >= 2:
            return "sor", "genel git ayarı değişiyor"
        if alt in ("update-ref", "filter-branch", "filter-repo", "replace") or (alt == "reflog" and "expire" in rest):
            return "sor", "git geçmişi/referansları yeniden yazılıyor"
        if alt == "commit":
            hedef = _git_hedef(args, dizin)
            kok = _git_kok(hedef) if _var_mi(hedef) else None
            if kok is None and _dosya_mi(hedef / "HEAD"):
                kok = hedef
            if kok and _dal(kok) in ("main", "master", "trunk", "develop"):
                return "red", "ana dalda commit yok: önce kod_calisma_alani ile ayrı dal/worktree aç"
        if alt in GIT_YAZAN or (alt in ("branch", "tag") and rest and not all(
                a.startswith("-") and a in ("-a", "-r", "-v", "-vv", "--list", "-l", "--show-current", "--contains")
                for a in rest)):
            hedef = _git_hedef(args, dizin)
            kok = _git_kok(hedef) if _var_mi(hedef) else None
            if kok is None and _dosya_mi(hedef / "HEAD"):
                kok = hedef
            if kok and _kullanici_alaninda(kok) and not calisma_izni(str(kok)):
                return "sor", (f"kullanıcının deposunda git değişikliği ({alt}); kod işleri için önce kod_calisma_alani "
                               "ile ayrı worktree aç")
    if ad == "gh" and args:
        j = 0
        while j < len(args) and args[j].startswith("-"):
            j += 2 if args[j] in ("-R", "--repo", "--hostname") else 1
        alt = args[j:]
        if alt and GH_YAZ.match(" ".join(alt)):
            if not (alt[0] == "api" and not any(a in ("-X", "--method", "-f", "-F", "--field", "--raw-field", "--input")
                                                or a.startswith(("-X", "--method=")) for a in alt)):
                return "sor", f"GitHub'da dışa dönük değişiklik: gh {' '.join(alt[:2])}"
    if YUKLE_SIL.match(ad) and args and args[0] in ("uninstall", "remove", "rm", "zap"):
        return "sor", "paket kaldırma"
    if (pip := _pip(argv)) is not None and _pip_sinifi(pip) == "kaynak":
        return "sor", "paket kaynaktan kurulabilir, kurulum betiği ağ açıkken çalışır (--only-binary=:all: eklenirse sorulmaz)"
    if ad == "brew" and args and args[0] in ("install", "reinstall", "upgrade", "link", "unlink", "tap", "untap",
                                             "services", "bundle", "postinstall", "pin", "unpin", "cleanup", "autoremove"):
        return "sor", f"Homebrew ile sistem geneli değişiklik: brew {args[0]}"
    if ad == "mas" and args and args[0] in ("install", "get", "purchase", "lucky", "uninstall", "update", "upgrade"):
        return "red", MAS_GEREK
    if ad == "mas" and args and args[0] in ("reset", "signout"):
        return "sor", f"App Store oturumu/önbelleği: mas {args[0]}"
    if ad in DIS_SUREC:
        return "sor", f"{ad}: komut korumalı alanın dışındaki bir süreçte çalışır"
    return "serbest", ""


# ---- Ağ: onaysız komut yalnız "şeffaf" indirme/kurulum araçlarıyla ağa çıkar ----
AG_ARAC = {"git", "curl", "wget", "pip", "pip3", "uv", "uvx", "pipx", "npm", "npx", "pnpm", "yarn", "bun", "brew", "cargo",
           "go", "gem", "bundle", "mise", "asdf", "yt-dlp", "ffmpeg", "ffprobe", "ping", "dig", "host", "nslookup",
           "traceroute", "whois", "gh", "http", "xh", "aria2c", "mas", "conda", "mamba", "poetry", "rustup", "swiftly"}
YEREL_ARAC = {"ls", "cat", "grep", "egrep", "fgrep", "rg", "head", "tail", "wc", "sort", "uniq", "cut", "tr", "sed", "awk",
              "jq", "yq", "column", "echo", "printf", "pwd", "cd", "mkdir", "touch", "date", "du", "df", "file", "stat",
              "which", "whereis", "type", "tree", "fd", "find", "less", "more", "basename", "dirname", "realpath", "readlink",
              "cp", "mv", "ln", "tar", "unzip", "zip", "gzip", "gunzip", "xz", "bzip2", "shasum", "md5", "base64", "xxd",
              "od", "diff", "cmp", "comm", "paste", "join", "split", "tee", "true", "false", "test", "[", "sleep", "seq",
              "expr", "bc", "nl", "rev", "fold", "iconv", "plutil", "mdls", "sips", "textutil", "pdftotext", "pandoc",
              "exiftool", "open", "say", "mkdir", "rmdir", "chmod", "wait", "clear"}


CURL_DEGERLI = {"-o", "--output", "-C", "--continue-at", "-m", "--max-time", "--connect-timeout", "--retry",
                "--retry-delay", "--retry-max-time", "-A", "--user-agent", "-r", "--range", "-H", "--header", "-e",
                "--referer", "-X", "--request", "-w", "--write-out", "-z", "--time-cond", "--max-filesize",
                "--limit-rate", "--max-redirs", "-x", "--proxy", "--output-dir", "--url"}
CURL_BAYRAK = {"-s", "--silent", "-S", "--show-error", "-L", "--location", "-O", "--remote-name", "-f", "--fail",
               "-I", "--head", "-i", "--include", "--compressed", "-k", "--insecure", "-v", "--verbose", "-#",
               "--progress-bar", "-J", "--remote-header-name", "-N", "--no-buffer", "-4", "-6", "--http1.1", "--http2",
               "--create-dirs", "--fail-with-body", "-g", "--globoff", "-R", "--remote-time", "-q", "--remote-name-all"}
WGET_DEGERLI = {"-O", "--output-document", "-P", "--directory-prefix", "-t", "--tries", "-T", "--timeout", "-U",
                "--user-agent", "-l", "--level", "-A", "--accept", "-R", "--reject", "--header", "-w", "--wait"}
WGET_BAYRAK = {"-q", "--quiet", "-c", "--continue", "-nv", "--no-verbose", "-N", "--timestamping", "-nc", "--no-clobber",
               "-r", "--recursive", "-np", "--no-parent", "-nd", "--no-directories", "-k", "--convert-links", "-p",
               "--page-requisites", "-E", "--adjust-extension", "-m", "--mirror", "--show-progress", "-S",
               "--server-response", "--spider", "--no-check-certificate"}
YTDLP_YASAK = re.compile(r"^(--exec|--netrc|--config-location|--batch-file|-a$|--cookies|--load-info-json|"
                         r"--use-postprocessor|--postprocessor-args|--ppa|--downloader|--external-downloader|--plugin-dirs|"
                         r"--username|--password|-u$|-p$|--video-password|--ap-)")
KOD_CALISTIRAN = {"run", "test", "start", "exec", "x", "dlx", "run-script", "create", "init", "build", "generate", "sync",
                  "add", "remove", "lock", "publish", "dev", "serve"}


def _url_mi(a):
    return re.match(r"(?i)^https?://", a) is not None


def _secenekler_izinli(args, bayrak, degerli, kisa_degerli=""):
    """Her seçenek izin listesinde mi, değerler dosya okumuyor mu (@dosya), kalan bağımsız argümanlar http(s) adresi mi."""
    j = 0
    while j < len(args):
        a = args[j]
        if a.startswith("--"):
            ad, _, deger = a.partition("=")
            if ad in degerli:
                if not _:
                    j += 1
                    deger = args[j] if j < len(args) else ""
                if deger.startswith("@") or (ad in ("-X", "--request") and deger.upper() not in ("GET", "HEAD")):
                    return False
                if ad == "--url" and not _url_mi(deger):
                    return False
            elif ad not in bayrak:
                return False
        elif a.startswith("-") and len(a) > 1:
            if a in degerli:
                j += 1
                deger = args[j] if j < len(args) else ""
                if deger.startswith("@") or (a == "-X" and deger.upper() not in ("GET", "HEAD")):
                    return False
            elif a not in bayrak:
                harfler = a[1:]  # -fsSL, -sLo dosya
                for k, h in enumerate(harfler):
                    if "-" + h in bayrak:
                        continue
                    if h in kisa_degerli and k == len(harfler) - 1:
                        j += 1
                        if j < len(args) and args[j].startswith("@"):
                            return False
                        if h == "X" and (j >= len(args) or args[j].upper() not in ("GET", "HEAD")):
                            return False
                        continue
                    return False
        elif not _url_mi(a):
            return False
        j += 1
    return True


PIP_AD = re.compile(r"[A-Za-z0-9][\w.-]*(\[[\w,.-]+\])?([<>=!~]=?=?[\w.*+!,<>=~-]+)?")
PIP_BAYRAK = {"-q", "--quiet", "-v", "--verbose", "-U", "--upgrade", "--user", "--no-deps", "--pre", "--no-cache-dir", "--prefer-binary",
              "--break-system-packages", "--force-reinstall", "-I", "--ignore-installed", "--disable-pip-version-check", "--no-input",
              "--dry-run", "--system", "--no-cache"}
PIP_DEGERLI = {"-t", "--target", "-d", "--dest", "--timeout", "--retries", "--progress-bar", "--python", "-p"}


def _pip(argv):
    """pip / python -m pip / uv pip çağrısının argümanları (alt komuttan başlayarak); değilse None."""
    ad, args = os.path.basename(argv[0]), argv[1:]
    if re.fullmatch(r"pip[0-9.]*", ad):
        return args
    if re.fullmatch(r"python[0-9.]*", ad) and args[:2] == ["-m", "pip"] or ad == "uv" and args[:1] == ["pip"]:
        return args[2:] if ad != "uv" else args[1:]
    return None


def _pip_sinifi(pip):
    """ag: hazır (wheel) paket, kurulurken kodu çalışmaz · kaynak: kurulum betiği çalışabilir · opak: yerel ya da ağsız iş.
    --only-binary doğrudan verilen adresi korumaz (ölçüldü); bu yüzden yalnız düz paket adı ve bilinen seçenekler geçer."""
    if pip[:1] in (["index"], ["search"]):
        return "ag"
    # yerel yol / düzenlenebilir kurulum yerel setup.py'yi çalıştırır
    if pip[:1] not in (["install"], ["download"]) or any(
            a in ("-e", "--editable", "-r", "--requirement", "-c", "--constraint", "-f", "--find-links", "--no-index")
            or a.startswith((".", "/", "~", "file:", "-r", "-e", "--requirement=", "--find-links=", "-f")) for a in pip[1:]):
        return "opak"
    hazir, j = False, 1
    while j < len(pip):
        a, _, deger = pip[j].partition("=") if pip[j].startswith("--") else (pip[j], "", "")
        if a in PIP_DEGERLI or a == "--only-binary":
            if not _:
                j += 1
                deger = pip[j] if j < len(pip) else ""
            if a == "--only-binary":
                if deger != ":all:":
                    return "kaynak"
                hazir = True
        elif a == "--no-build" and not _:
            hazir = True
        elif a.startswith("-") and pip[j] not in PIP_BAYRAK or not a.startswith("-") and not PIP_AD.fullmatch(a):
            return "kaynak"
        j += 1
    return "ag" if hazir else "kaynak"


def _ag_sinifi(argv):
    """ag: ağa çıkabilir · yerel: ağsız zararsız süzgeç · opak: yerel kod çalıştırabilir ya da dosya içeriğini
    gönderebilir (ağ kapalı kalır)."""
    ad = os.path.basename(argv[0])
    args = argv[1:]
    if any(a in ("<", "<<", "<<<") for a in argv):
        return "opak"
    if (pip := _pip(argv)) is not None:
        return "ag" if _pip_sinifi(pip) == "ag" else "opak"
    if re.fullmatch(r"python[0-9.]*", ad):
        return "yerel" if args[:2] in (["-m", "venv"], ["-m", "json.tool"], ["-m", "ensurepip"]) else "opak"
    if ad in ("npm", "pnpm", "yarn", "bun"):
        alt = next((a for a in args if not a.startswith("-")), "")
        if alt in ("install", "i", "ci", "add") and "--ignore-scripts" in args:
            return "ag"  # betikler (preinstall…) çalışmaz
        return "ag" if alt in ("view", "info", "show", "search", "outdated", "ping") else "opak"
    if ad == "uv":
        return "ag" if args[:1] == ["venv"] or args[:2] == ["python", "install"] else "opak"
    if ad == "cargo":
        return "ag" if args[:1] in (["fetch"], ["search"]) else "opak"
    if ad == "go":
        return "ag" if args[:2] in (["mod", "download"],) or args[:1] == ["get"] else "opak"
    if ad == "git":
        # yalnız https'ten yeni klon: yerel ayar/kanca yok. pull/fetch yerel .git/config'deki komutları çalıştırabilir.
        if not args or args[0] != "clone":
            return "opak"
        j = 1
        while j < len(args) and args[j].startswith("-"):
            a = args[j]
            if a in ("--depth", "-b", "--branch", "--filter", "--origin", "-o"):
                j += 2
                continue
            if not (a in ("-q", "--quiet", "--single-branch", "--no-tags", "--bare") or a.startswith(("--depth=", "--branch=", "--filter="))):
                return "opak"
            j += 1
        return "ag" if j < len(args) and _url_mi(args[j]) else "opak"
    if ad == "curl":
        return "ag" if _secenekler_izinli(args, CURL_BAYRAK, CURL_DEGERLI, "oCmArHeXwzx") else "opak"
    if ad == "wget":
        return "ag" if _secenekler_izinli(args, WGET_BAYRAK, WGET_DEGERLI, "OPtTUlARw") else "opak"
    if ad == "yt-dlp":
        return "opak" if any(YTDLP_YASAK.match(a) for a in args) else "ag"
    if ad in ("ffmpeg", "ffprobe"):
        girdi = {args[j + 1] for j, a in enumerate(args[:-1]) if a == "-i"}
        return "opak" if any("://" in a and a not in girdi for a in args) or "-headers" in args else "ag"
    if ad == "brew":
        return "ag" if args[:1] in (["search"], ["info"], ["fetch"], ["outdated"], ["list"], ["deps"], ["desc"]) else "opak"
    if ad in ("gh",):
        return "ag" if args[:1] in (["repo"], ["release"], ["search"], ["browse"]) and len(args) > 1 and \
            args[1] in ("view", "clone", "list", "download", "repos", "issues", "prs", "code") else "opak"
    if ad in ("dig", "host", "nslookup", "ping", "traceroute", "whois"):
        return "opak" if any(a in ("-f", "-i") for a in args) else "ag"
    if ad == "mas":
        return "ag" if args[:1] in (["search"], ["lookup"], ["info"], ["list"], ["outdated"]) else "opak"
    if ad in ("rustup", "swiftly", "conda", "mamba", "pipx", "gem", "aria2c", "http", "xh", "uvx", "npx",
              "poetry", "bundle", "mise", "asdf", "deno"):
        return "opak"  # yerel betik/ayar çalıştırabilen ya da dosya gönderebilen araçlar: onaylı çalıştırılır
    if ad in YEREL_ARAC:
        return "yerel"
    return "opak"


def ag_izni(komut):
    """Onaysız bir komut ağa çıkabilir mi? Yalnız izin listesindeki biçimlerle çağrılan indirme araçları (https
    GET, yeni klon, betiksiz paket kurulumu) + ağsız süzgeçler; komut ikamesi, ortam ataması, girdi yönlendirmesi ve
    (HOME/PWD/USER dışında) değişken yok; ağ aracı borudan girdi almaz. Geri kalan her şey ağsız çalışır: yerel kod
    ya da yerel dosya içeriği ağa gidemesin. (Bilinen sınır: modelin URL'ye kendi yazdığı metin.)"""
    if re.search(r"\$\(|`|<\(|>\(|\beval\b|\bsource\b", komut):
        return False
    if re.search(r"\$(?!\{?(HOME|PWD|USER)\b)[A-Za-z_{]", komut):
        return False
    p = _parcala(_satir_hazirla(komut))
    if p is None:
        return False
    komutlar, borular = p
    gerek = False
    for i, argv in enumerate(komutlar):
        if _ortam_atamalari(argv):
            return False  # ortam ataması (GIT_CONFIG_*, CURL_HOME, PIP_CONFIG_FILE, export…)
        if _env_ozel_degerlendir(argv, ".")[0] != "serbest":
            return False
        if any(t in ("-S", "--split-string") or t.startswith("--split-string=") for t in argv):
            return False
        argv = _sadelestir(argv)
        if not argv:
            continue
        sinif = _ag_sinifi(argv)
        if sinif == "opak":
            return False
        if sinif == "ag" and i > 0 and i in borular:
            return False  # ağ aracı borudan yerel veri alıyor
        gerek |= sinif == "ag"
    return gerek


# Adresten başka bir yerde metin taşıyan indirme seçenekleri (başlık, vekil sunucu…) ve ada yazılan veri (DNS)
BASLIK_TASIYAN = {"curl": r"--(user-agent|header|referer|proxy|range|time-cond)(=|$)|-[A-Za-z#]*[AHexrz]", "wget": r"--(user-agent|header)(=|$)|-[A-Za-z]*U",
                  "yt-dlp": r"--(add|us|ref|pro?x|geo|xff|extractor|http|so)", "git": r"-b|--branch",
                  "ffmpeg": r"-(user.agent|refer|cookies|\w*proxy|post_data|method|content_type|rt[ms]p)",
                  "dig": "", "host": "", "nslookup": "", "ping": "", "traceroute": "", "whois": ""}


def ag_hedefleri(komut):
    """Onaysız komutun ağa çıkan adımlarının gideceği adresler. Adresle sınırlı kalmayan adımın tamamı döner."""
    out = []
    for adim in [komut] if ag_izni(komut) else [shlex.join(a) for a in _zincir(komut) or ()]:
        if not ag_izni(adim):
            continue
        for argv in _parcala(_satir_hazirla(adim))[0]:
            argv = _sadelestir(argv)
            if not argv or _ag_sinifi(argv) != "ag":
                continue
            ad, args = os.path.basename(argv[0]), argv[1:]
            if ad in BASLIK_TASIYAN and any(re.match(BASLIK_TASIYAN[ad], a) for a in args):
                out.append(shlex.join(argv))
                continue
            for a in args:
                m = re.search(r"(?i)[a-z][a-z0-9+.-]*://.*", a, re.S)
                if m:
                    out.append(m.group())
                elif ad in ("yt-dlp", "go") and not a.startswith("-") and "." in a and "/" in a:
                    out.append("https://" + a)  # bu ikisi şemasız adresi de açar
    return out


def _git_kok(p: Path):
    try:
        r = subprocess.run(["git", "-C", str(p), "rev-parse", "--show-toplevel"], capture_output=True, text=True, timeout=5)
        return Path(r.stdout.strip()) if r.returncode == 0 else None
    except Exception:
        return None


def _dal(kok):
    try:
        r = subprocess.run(["git", "-C", str(kok), "branch", "--show-current"], capture_output=True, text=True, timeout=5)
        return r.stdout.strip() if r.returncode == 0 else ""
    except Exception:
        return ""


def _q(p):
    return '"' + str(p).replace("\\", "\\\\").replace('"', '\\"') + '"'


def _r(p):
    try:
        return Path(p).resolve()
    except (OSError, ValueError):
        return Path(p)


def calisma_izni(dizin):
    """Onaysız komutun mevcut dosyaları değiştirebileceği yer: ajanın kendi dalındaki (ajan/…) git çalışma ağacı ve o
    deponun ortak .git klasörü (commit için). Kullanıcının kendi dalı/deposu değil."""
    kok = _git_kok(Path(dizin))
    if not kok or _r(kok) == _r(ayar.HOME) or not _dal(kok).startswith("ajan/"):
        return []
    try:
        kayitli = set(__import__("json").loads((ayar.EV / "calisma_alanlari.json").read_text()))
    except Exception:
        kayitli = set()
    if str(_r(kok)) not in kayitli:  # yalnız kod_calisma_alani'nın açtığı worktree (kendi kendine izin yok)
        return []
    out = [_r(kok)]
    try:
        r = subprocess.run(["git", "-C", str(kok), "rev-parse", "--path-format=absolute", "--git-common-dir"],
                           capture_output=True, text=True, timeout=5)
        if r.returncode == 0 and r.stdout.strip():
            out.append(_r(r.stdout.strip()))
    except Exception:
        pass
    return out


def klon_hedefleri(komut, dizin):
    """Komuttaki `git clone URL [hedef]` adımlarının henüz VAR OLMAYAN hedef klasörleri (komutun kendisi oluşturur;
    içinde kullanıcıya ait bir şey olamaz)."""
    p = _parcala(_satir_hazirla(komut))
    out = []
    for argv in (p[0] if p else []):
        argv = _sadelestir(argv)
        if len(argv) < 3 or os.path.basename(argv[0]) != "git" or argv[1] != "clone":
            continue
        konum, j = [], 2
        while j < len(argv):
            a = argv[j]
            if a in ("--depth", "-b", "--branch", "--filter", "--origin", "-o", "-c", "--config", "--template",
                     "--reference", "--separate-git-dir", "-u", "--upload-pack", "-j", "--jobs"):
                j += 2
                continue
            if not a.startswith("-"):
                konum.append(a)
            j += 1
        if not konum:
            continue
        ad = konum[1] if len(konum) > 1 else re.sub(r"\.git$", "", konum[0].rstrip("/").rsplit("/", 1)[-1].rsplit(":", 1)[-1])
        h = _yol(ad, dizin) if ad else None
        if not h or "\x00" in str(h):
            continue
        try:
            if not h.exists() and not h.is_symlink() and h.parent.is_dir():
                out.append(_r(h.parent) / h.name)
        except (OSError, ValueError):
            continue
    return out


def profil(dizin, onayli=False, ag=False, yeni=(), yerel=True):
    """sandbox-exec profili (son eşleşen kural geçerlidir).
    Onaysız: kullanıcı alanlarında mevcut dosya değiştirilemez/silinemez (yeni dosya serbest), kalıcılık noktaları
    yazılamaz, ağ yalnız `ag` ise açık; `yerel` değilse bu Mac'teki servisler de kapalı. Onaylı: bunlar kalkar; korunan klasörlerde silme yine yalnız Çöp yoluyla.
    Her iki durumda: sırlar okunamaz, ajanın kodu/ayarı/defteri/yedekleri yazılamaz."""
    S = ["(version 1)", "(allow default)"]
    if not onayli:
        S.append("(deny file-write-data file-write-unlink " + " ".join(
            f"(subpath {_q(_r(a))})" for a in ayar.kullanici_alanlari()) + ")")
        for y in yeni:  # bu komutun oluşturacağı yeni klon klasörü
            S.append(f"(allow file-write-data file-write-unlink (subpath {_q(y)}))")
        for a in calisma_izni(dizin):
            S.append(f"(allow file-write-data file-write-unlink (subpath {_q(a)}))")
            if _var_mi(a / "HEAD") and _dizin_mi(a / "objects"):  # deponun ortak .git klasörü: yalnız ajan/ dalları
                S.append("(deny file-write* " + " ".join(f"(subpath {_q(a / x)})" for x in (
                    "hooks", "config", "info", "packed-refs", "refs/heads", "refs/tags", "refs/remotes")) + ")")
                S.append(f"(allow file-write* (subpath {_q(a / 'refs/heads/ajan')}))")
        # git kilit dosyasını oluşturup yerine koyamayınca silebilmeli; yoksa .git/index.lock kalır ve depo kilitlenir
        S.append('(allow file-write-unlink (regex #"/\\.git/(.+/)?[^/]+\\.lock$"))')
        # kancalar kullanıcının sonraki git komutunda korumasız çalışır (yalnız örnek .sample dosyaları serbest)
        S.append('(deny file-write* (regex #"/\\.git/hooks/") (regex #"/\\.husky/"))')
        S.append('(allow file-write* (regex #"/\\.git/hooks/[^/]+\\.sample$"))')
        S.append("(deny file-write* " + " ".join(f"(subpath {_q(p)})" for p in ayar.kalicilik()) + ")")
        S.append("(deny lsopen)")  # açılan dosya ya da uygulama bu profilin dışında çalışır; alt süreçteki `open` da buraya takılır
        S.append('(deny network-outbound (remote unix-socket (path-regex #"/tmux-[0-9]+/")) '
                 '(remote unix-socket (path-regex #"(docker|orbstack|podman|colima|lima)[^/]*\\.sock$")) '
                 '(remote unix-socket (path-regex #"/\\.orbstack/")))')
        if not ag:
            S.append("(deny network-outbound (remote ip))")
            if yerel:
                S.append('(allow network-outbound (remote ip "localhost:*"))')
            else:  # unix soketi de yerel servistir; Python'un kendi süreçleri arasındakiler açık kalır
                S.append('(deny network-outbound (remote unix-socket))')
                S.append('(allow network-outbound (remote unix-socket (path-regex #"/pymp-[^/]+/")))')
            S.append('(deny network-outbound (remote unix-socket (path-literal "/private/var/run/mDNSResponder")))')
            S.append('(deny mach-lookup (global-name "com.apple.dnssd.service"))')  # DNS sorgusuyla sızdırma
    else:
        S.append("(deny file-write-unlink " + " ".join(f"(subpath {_q(_r(k))})" for k in ayar.KORUNAN) + ")")
        kok = _git_kok(Path(dizin))
        if kok and any(_r(k) in _r(kok).parents for k in ayar.KORUNAN):
            S.append(f"(allow file-write-unlink (subpath {_q(_r(kok))}))")
    S.append("(deny file-write* " + " ".join(f"(subpath {_q(_r(p))})" for p in ayar.DAIMA_KORUNAN) + ")")
    for x in ayar.SIRLAR:
        S.append(f"(deny file-read* file-write* (subpath {_q(_r(x))}))")
    for d in ayar.SIR_DESEN:
        S.append('(deny file-read* file-write* (regex #"' + d.replace('"', '\\"') + '"))')
    # Korunan yerlerin üst klasörleri yeniden adlandırılamaz (yol değişince kurallar boşa düşmesin)
    ust = set()
    for p in list(ayar.SIRLAR) + list(ayar.DAIMA_KORUNAN) + ayar.TARAYICI_KOKLERI:
        for u in _r(p).parents:
            if u == _r(ayar.HOME) or _r(ayar.HOME) not in u.parents:
                break
            ust.add(u)
    if ust:
        S.append("(deny file-write-unlink " + " ".join(f"(literal {_q(u)})" for u in sorted(ust)) + ")")
        S.append("(deny file-write-unlink " + " ".join(f"(literal {_q(_r(u))})" for u in ayar.TARAYICI_KOKLERI) + ")")
    return "".join(S)


GIZLI_ORTAM = re.compile(r"(?i)token|secret|passw|api_?key|credential|auth(?!_sock)|cookie|session|private")
AG_HATASI = re.compile(r"(?i)could not resolve host|nodename nor servname|failed to connect|network is unreachable|"
                       r"temporary failure in name resolution|getaddrinfo|name or service not known|connection refused|"
                       r"\[Errno 1\] Operation not permitted.*(socket|connect)|ENOTFOUND|EAI_AGAIN|ECONNREFUSED")

YEREL_HATASI = re.compile(r"(?i)errno 1\] operation not permitted(?!: ['\"b])|connect[^\n]{0,160}(?:operation not permitted|EPERM)|"
                          r"EPERM[^\n]{0,60}(?:127\.|::1|\.sock)|(?:failed to|couldn't|could not) connect")
YEREL_NOT = ("Bu Mac'teki yerel servislere bağlantı kapalı: bu sohbette posta ya da takvim okundu. Gerekiyorsa terminal'i onayli=true ile çağır "
             "(kullanıcıya sorulur).")


def _zincir(komut):
    """`a && b && c` biçiminde (boru/yönlendirme/; olmadan) basit bir zincirse adımları döndür, değilse None."""
    lex = shlex.shlex(komut, posix=True, punctuation_chars=";&|<>()")
    lex.whitespace_split = True
    lex.commenters = ""
    try:
        t = list(lex)
    except ValueError:
        return None
    if "&&" not in t or any(x in (";", "&", "|", "||", "<", ">", ">>", "(", ")", "\n") or x[:1] in ";&|<>()" and x != "&&"
                            for x in t) or re.search(r"[$`\n]", komut):
        return None
    adimlar, simdi = [], []
    for x in t + ["&&"]:
        if x == "&&":
            if not simdi:
                return None
            adimlar.append(simdi)
            simdi = []
        else:
            simdi.append(x)
    return adimlar if 2 <= len(adimlar) <= 8 else None


def calistir_adim_adim(komut, dizin, zaman_asimi=120, iptal=None, yerel=True):
    """Onaysız `kur && çalıştır` zinciri: tüm zincir ağsız kalacaksa ama bir adımı tek başına ağa çıkabiliyorsa
    adımlar sırayla, her biri kendi ağ izniyle çalışır (kod çalıştıran adım ağsız kalır). Uygun değilse None."""
    adimlar = _zincir(komut)
    if not adimlar or ag_izni(komut) or not any(ag_izni(shlex.join(a)) for a in adimlar):
        return None
    d, ciktilar, t0, son = str(dizin), [], time.monotonic(), None
    for a in adimlar:
        if a[0] == "cd" and len(a) <= 2:
            yeni = _yol(a[1] if len(a) > 1 else str(ayar.HOME), d)
            if not _dizin_mi(yeni):
                return None
            d = str(yeni)
            continue
        kalan = zaman_asimi - (time.monotonic() - t0)
        if kalan <= 1:
            break
        son = calistir(shlex.join(a), d, kalan, iptal, yerel=yerel)
        ciktilar.append(f"$ {shlex.join(a)}\n{son['cikti']}")
        if son.get("cikis_kodu") != 0:
            break
    if son is None:
        return None
    out = dict(son)
    out["cikti"] = _kes("\n".join(ciktilar))
    out["sure_sn"] = round(time.monotonic() - t0, 1)
    out["adim_adim"] = "zincir adım adım çalıştırıldı (indirme adımı ağlı, diğerleri ağsız)"
    return out


OKUYAN = {"grep", "egrep", "fgrep", "rg", "ls", "cat", "head", "tail", "wc", "stat", "find", "mdfind", "which", "diff", "cmp",
             "test", "[", "cut", "tr", "du", "df", "echo", "printf", "pwd", "pgrep"}
BULAMADI_1 = {"grep", "egrep", "fgrep", "rg", "diff", "cmp", "test", "[", "pgrep"}  # 1 = "eşleşme yok" ya da "farklı": hata değil


def salt_okur(komut):
    """Komut yalnız okuyorsa son programının adı, değilse ''. Yönlendirme, iç komut ve silen/çalıştıran seçenekler okuma sayılmaz."""
    try:
        x = shlex.shlex(re.sub(r"\d?>\s*/dev/null|2>&1", " ", komut).replace("\n", " ; "), posix=True, punctuation_chars=True)
        x.whitespace_split, x.commenters = True, ""  # "#" sonrası atılırsa alt satırdaki komut görülmez
        parcalar = list(x)
    except ValueError:
        return ""
    if "`" in komut or "$(" in komut or any(p.startswith(("-exec", "-ok", "-delete", "-fprint", "-fls", "--pre")) for p in parcalar):
        return ""
    ad, basta = "", True
    for p in parcalar:
        if p and set(p) <= set("|&;"):
            basta = True
        elif set(p) & set("<>()") and set(p) <= set("<>()&|"):
            return ""
        elif basta:
            ad, basta = p.rsplit("/", 1)[-1], False
            if ad not in OKUYAN:
                return ""
    return ad


def calistir(komut, dizin, zaman_asimi=120, iptal=None, onayli=False, yerel=True):
    """Sandbox içinde çalıştırır; çıktıyı (kısaltılmış) ve çıkış kodunu döndürür. Arka plana atılan (&) süreçler
    beklenmez: kabuk bitince en çok 1 sn daha çıktı toplanır."""
    if iptal and iptal.is_set():
        return {"cikis_kodu": None, "cikti": "", "not": "iptal edildi"}
    if not onayli:
        r = calistir_adim_adim(komut, dizin, zaman_asimi, iptal, yerel)
        if r is not None:
            return r
    t0 = time.monotonic()
    env = {k: v for k, v in os.environ.items() if not GIZLI_ORTAM.search(k)}  # anahtar/token/parola taşıyan değişkenler
    env.pop("OPENAI_COMPATIBLE_API_KEY", None)
    env["PATH"] = ":".join(x for x in dict.fromkeys(env.get("PATH", "").split(":") + [
        "/opt/homebrew/bin", "/usr/local/bin", "/usr/bin", "/bin", "/usr/sbin", "/sbin"]) if x)
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["PAGER"] = "cat"
    ag = onayli or ag_izni(komut)
    if ag and not onayli:
        env["PIP_CONFIG_FILE"] = os.devnull  # sanal ortama bırakılmış pip.conf (find-links → yerel setup.py) okunmasın
        if re.search(r"\byt-dlp\b", komut) and _var_mi(Path(dizin) / "yt-dlp.conf"):
            ag = False  # klasördeki yt-dlp.conf --exec ile komut çalıştırabilir
    koruma = profil(dizin, onayli=onayli, ag=ag, yeni=() if onayli else klon_hedefleri(komut, dizin), yerel=yerel)
    if iptal and iptal.is_set():
        return {"cikis_kodu": None, "cikti": "", "not": "iptal edildi"}
    p = subprocess.Popen(
        ["/usr/bin/sandbox-exec", "-p", koruma, "/bin/zsh", "-c", komut], cwd=dizin, env=env,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, start_new_session=True,
    )
    parcalar, boyut = [], [0]

    def oku():
        try:
            for parca in iter(lambda: p.stdout.read1(65536), b""):
                if boyut[0] < 2_000_000:
                    parcalar.append(parca)
                    boyut[0] += len(parca)
        except (ValueError, OSError):
            pass
    okuyucu = threading.Thread(target=oku, daemon=True)
    okuyucu.start()
    katildi = False
    try:
        while p.poll() is None:
            if (iptal and iptal.is_set()) or time.monotonic() - t0 > zaman_asimi:
                try:
                    os.killpg(p.pid, 9)
                except ProcessLookupError:
                    pass
                p.wait()
                okuyucu.join(1)
                katildi = True
                neden = "iptal edildi" if iptal and iptal.is_set() else f"{zaman_asimi} sn zaman aşımı"
                return {"cikis_kodu": None, "cikti": _kes(b"".join(parcalar).decode(errors="replace")), "not": neden}
            time.sleep(0.1)
    except BaseException:
        try:
            os.killpg(p.pid, 9)
        except ProcessLookupError:
            pass
        p.wait()
        raise
    finally:
        if not katildi:
            okuyucu.join(1)  # arka planda kalan süreç boruyu açık tutabilir; onu beklemeyiz
        try:
            p.stdout.close()
        except Exception:
            pass
    metin = b"".join(parcalar).decode(errors="replace")
    sonuc = {"cikis_kodu": p.returncode, "cikti": _kes(metin), "sure_sn": round(time.monotonic() - t0, 1)}
    if okuyucu.is_alive():
        sonuc["arka_plan"] = "komutun arka plana attığı süreç(ler) çalışmaya devam ediyor"
    if p.returncode and "(-10004)" in metin:
        sonuc["not"] = BETIK_GEREK
    elif not onayli and "operation not permitted" in metin.lower():
        sonuc["not"] = ("Çekirdek koruması bir işlemi engelledi. Onaysız komutlar kullanıcı klasörlerindeki (Belgeler, "
                        "Masaüstü, projeler…) MEVCUT dosyaları değiştiremez/silemez/üzerine taşıyamaz (yeni dosya "
                        "oluşturabilir), kabuk/git/oturum açılış ayarlarına yazamaz; sırlar okunamaz. Dosya düzenlemek için "
                        "dosya_duzenle/dosya_yaz (yedekli), taşımak için dosya_tasi, silmek için dosya_sil, kod için "
                        "kod_calisma_alani kullan. İş gerçekten bu komutla yapılmalıysa terminal'i onayli=true ile çağır "
                        "(kullanıcıya sorulur).")
    elif onayli and "operation not permitted" in metin.lower():
        sonuc["not"] = ("Çekirdek koruması engelledi: sırlar okunamaz, ajanın kendi dosyaları yazılamaz; Belgeler/Masaüstü/"
                        "İndirilenler/iCloud'da silme yalnız dosya_sil (Çöp) ile yapılır.")
    elif not ag and AG_HATASI.search(metin):
        sonuc["not"] = ("Bu komut ağa çıkamadı. Onaysız komutta ağ yalnız komutun TAMAMI indirme adımlarından oluşuyorsa açık: "
                        "`pip install --only-binary=:all: <paket>`, `npm install --ignore-scripts`, https'ten "
                        "`git clone`, `curl/wget` GET. Kurulumu tek başına ayrı bir terminal çağrısıyla yap, testi/betiği "
                        "sonra ayrı çağrıyla çalıştır (python, npm install, git pull ağa çıkamaz). Web için web_oku. "
                        "Gerçekten gerekiyorsa onayli=true ile çağır (kullanıcıya sorulur).")
    if not (onayli or yerel or ag) and YEREL_HATASI.search(metin):
        sonuc["not"] = YEREL_NOT
    if not onayli and "LSOpen" in metin and "error -54" in metin:
        sonuc["not"] = "Onaysız komut dosya, adres ya da uygulama açamaz. Açmak için uygulama_ac aracını kullan."
    return sonuc


def _kes(s, n=8000):
    if len(s) <= n:
        return s
    return s[: n // 2] + f"\n…[{len(s) - n} karakter kısaltıldı]…\n" + s[-n // 2:]
