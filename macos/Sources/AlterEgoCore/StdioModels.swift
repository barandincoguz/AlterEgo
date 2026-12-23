import Foundation

public enum ClientCommand: Sendable, Equatable {
    case sohbet(istek: String, metin: String)
    case iptal(istek: String)
    case onay(istek: String, soru: String, kabul: Bool)
    case gecmis(istek: String)
    case hafiza(istek: String, sorgu: String, gecmis: Bool)
    case hafizaUnut(istek: String, konu: String, bilgi: String)
    case hafizaGuncelle(istek: String, konu: String, kategori: String, eskiBilgi: String, yeniBilgi: String)
    case yeni(istek: String)
    case sistemDurumu(istek: String)
    case modelBaslat(istek: String)
    case ses(istek: String, dosya: String)
    case bugun(istek: String)
    case gecmisYukle(istek: String, turlar: [HistoryTurn])
    case modelAyar(istek: String)
    case modelListesi(istek: String, sorgu: ModelChoice)
    case modelSec(istek: String, secim: ModelChoice)
    case modelAnahtarSil(istek: String, saglayici: String)
    case geriAl(istek: String, gorev: String, yol: String)

    public var requestID: String {
        switch self {
        case .sohbet(let istek, _),
             .iptal(let istek),
             .onay(let istek, _, _),
             .gecmis(let istek),
             .hafiza(let istek, _, _),
             .hafizaUnut(let istek, _, _),
             .hafizaGuncelle(let istek, _, _, _, _),
             .yeni(let istek),
             .sistemDurumu(let istek),
             .modelBaslat(let istek),
             .ses(let istek, _),
             .bugun(let istek),
             .gecmisYukle(let istek, _),
             .modelAyar(let istek),
             .modelListesi(let istek, _),
             .modelSec(let istek, _),
             .modelAnahtarSil(let istek, _),
             .geriAl(let istek, _, _):
            return istek
        }
    }

    public var typeLabel: String {
        switch self {
        case .sohbet: return "sohbet"
        case .iptal: return "iptal"
        case .onay: return "onay"
        case .gecmis: return "gecmis"
        case .hafiza: return "hafiza"
        case .hafizaUnut: return "hafiza_unut"
        case .hafizaGuncelle: return "hafiza_guncelle"
        case .yeni: return "yeni"
        case .sistemDurumu: return "sistem_durumu"
        case .modelBaslat: return "model_baslat"
        case .ses: return "ses"
        case .bugun: return "bugun"
        case .gecmisYukle: return "gecmis_yukle"
        case .modelAyar: return "model_ayar"
        case .modelListesi: return "model_listesi"
        case .modelSec: return "model_sec"
        case .modelAnahtarSil: return "model_anahtar_sil"
        case .geriAl: return "geri_al"
        }
    }

    public func encodedLine() throws -> Data {
        var payload: [String: Any]
        switch self {
        case .sohbet(let istek, let metin):
            payload = ["tur": "sohbet", "istek": istek, "metin": metin]
        case .iptal(let istek):
            payload = ["tur": "iptal", "istek": istek]
        case .onay(let istek, let soru, let kabul):
            payload = ["tur": "onay", "istek": istek, "soru": soru, "kabul": kabul]
        case .gecmis(let istek):
            payload = ["tur": "gecmis", "istek": istek]
        case .hafiza(let istek, let sorgu, let gecmis):
            payload = ["tur": "hafiza", "istek": istek, "sorgu": sorgu, "gecmis": gecmis]
        case .hafizaUnut(let istek, let konu, let bilgi):
            payload = ["tur": "hafiza_unut", "istek": istek, "konu": konu, "bilgi": bilgi]
        case .hafizaGuncelle(let istek, let konu, let kategori, let eskiBilgi, let yeniBilgi):
            payload = [
                "tur": "hafiza_guncelle",
                "istek": istek,
                "konu": konu,
                "kategori": kategori,
                "eski_bilgi": eskiBilgi,
                "yeni_bilgi": yeniBilgi,
            ]
        case .yeni(let istek):
            payload = ["tur": "yeni", "istek": istek]
        case .sistemDurumu(let istek):
            payload = ["tur": "sistem_durumu", "istek": istek]
        case .modelBaslat(let istek):
            payload = ["tur": "model_baslat", "istek": istek]
        case .ses(let istek, let dosya):
            payload = ["tur": "ses", "istek": istek, "dosya": dosya]
        case .bugun(let istek):
            payload = ["tur": "bugun", "istek": istek]
        case .gecmisYukle(let istek, let turlar):
            payload = [
                "tur": "gecmis_yukle",
                "istek": istek,
                "turlar": turlar.map { t in
                    var o = ["kullanici": t.kullanici, "asistan": t.asistan]
                    if let gorev = t.gorev { o["gorev"] = gorev }
                    return o
                },
            ]
        case .modelAyar(let istek):
            payload = ["tur": "model_ayar", "istek": istek]
        case .modelListesi(let istek, let sorgu):
            payload = ["tur": "model_listesi", "istek": istek, "saglayici": sorgu.provider, "adres": sorgu.address]
            if let key = sorgu.key, !key.isEmpty { payload["anahtar"] = key }
        case .modelSec(let istek, let secim):
            payload = ["tur": "model_sec", "istek": istek, "saglayici": secim.provider, "model": secim.model, "adres": secim.address,
                       "saklamasin": secim.noRetention, "yedek": secim.fallback]
            if let key = secim.key, !key.isEmpty { payload["anahtar"] = key }
        case .modelAnahtarSil(let istek, let saglayici):
            payload = ["tur": "model_anahtar_sil", "istek": istek, "saglayici": saglayici]
        case .geriAl(let istek, let gorev, let yol):
            payload = ["tur": "geri_al", "istek": istek, "gorev": gorev, "yol": yol]
        }
        var data = try JSONSerialization.data(withJSONObject: payload, options: [.sortedKeys])
        data.append(0x0A)
        return data
    }
}

public struct HistoryTurn: Sendable, Equatable {
    public let kullanici: String
    public let asistan: String
    /// Görev kimliği: açılan sohbette "geri al" doğru görevi bulur.
    public let gorev: String?

    public init(kullanici: String, asistan: String, gorev: String? = nil) {
        self.kullanici = kullanici
        self.asistan = asistan
        self.gorev = gorev
    }
}

public struct CalendarEventItem: Sendable, Equatable, Identifiable {
    public var id: String { "\(saat)|\(baslik)|\(yer)" }
    public let saat: String
    public let baslik: String
    public let yer: String

    public init(saat: String, baslik: String, yer: String) {
        self.saat = saat
        self.baslik = baslik
        self.yer = yer
    }
}

public struct MailItem: Sendable, Equatable, Identifiable {
    public var id: String { "\(gonderen)|\(konu)" }
    public let gonderen: String
    public let konu: String

    public init(gonderen: String, konu: String) {
        self.gonderen = gonderen
        self.konu = konu
    }
}

public struct MailSection: Sendable, Equatable {
    public let sayi: Int
    public let ilk: [MailItem]

    public init(sayi: Int, ilk: [MailItem]) {
        self.sayi = sayi
        self.ilk = ilk
    }
}

public struct ReminderItem: Sendable, Equatable, Identifiable {
    public var id: String { "\(baslik)|\(tarih)" }
    public let baslik: String
    public let tarih: String

    public init(baslik: String, tarih: String) {
        self.baslik = baslik
        self.tarih = tarih
    }
}

public enum TodayPart<Value: Sendable & Equatable>: Sendable, Equatable {
    case ok(Value)
    case error
    case closed
}

public struct TodaySummary: Sendable, Equatable {
    public let takvim: TodayPart<[CalendarEventItem]>
    public let posta: TodayPart<MailSection>
    public let hatirlatici: TodayPart<[ReminderItem]>

    public init(takvim: TodayPart<[CalendarEventItem]>, posta: TodayPart<MailSection>, hatirlatici: TodayPart<[ReminderItem]>) {
        self.takvim = takvim
        self.posta = posta
        self.hatirlatici = hatirlatici
    }
}

public struct HistoryEntry: Sendable, Equatable, Identifiable {
    public let id: String
    public let role: String
    public let content: String

    public init(id: String = UUID().uuidString, role: String, content: String) {
        self.id = id
        self.role = role
        self.content = content
    }
}

public struct MemoryRecord: Sendable, Equatable, Identifiable {
    public var id: String { "\(konu)|\(kategori)|\(tarih)|\(bilgi)" }
    public let konu: String
    public let kategori: String
    public let bilgi: String
    public let tarih: String
    public let gecerli: Bool

    public init(konu: String, kategori: String, bilgi: String, tarih: String, gecerli: Bool) {
        self.konu = konu
        self.kategori = kategori
        self.bilgi = bilgi
        self.tarih = tarih
        self.gecerli = gecerli
    }
}

public struct MemoryMutationResult: Sendable, Equatable {
    public let islem: String
    public let durum: String
    public let dogrulandi: Bool?
    public let bilgi: String?
    public let neden: String?
    public let hata: String?

    public init(islem: String, durum: String, dogrulandi: Bool? = nil, bilgi: String? = nil, neden: String? = nil, hata: String? = nil) {
        self.islem = islem
        self.durum = durum
        self.dogrulandi = dogrulandi
        self.bilgi = bilgi
        self.neden = neden
        self.hata = hata
    }
}

public enum GoogleConnectionMode: String, Sendable, Equatable {
    case kapali
    case okuma
    case yazma

    public var labelTR: String {
        switch self {
        case .kapali: return "Bağlı değil"
        case .okuma: return "Salt okuma"
        case .yazma: return "Kontrollü yazma"
        }
    }
}

public enum ModelState: Sendable, Equatable {
    case hazir
    case baslatiliyor
    case kapali
}

/// Computer use için gereken macOS izinleri. Arka uç bunları Freefall `doctor` ile, her seferinde yeni bir
/// süreçte okur; böylece uygulama açıkken verilen izin de hemen görünür.
public struct MacPermissions: Sendable, Equatable {
    public enum Kind: String, Sendable, CaseIterable, Identifiable {
        case screenRecording = "ekran_kaydi"
        case accessibility = "erisilebilirlik"

        public var id: String { rawValue }

        public var titleTR: String {
            switch self {
            case .screenRecording: return "Ekran ve Sistem Ses Kaydı"
            case .accessibility: return "Erişilebilirlik"
            }
        }

        public var reasonTR: String {
            switch self {
            case .screenRecording: return "Ekranda ne olduğunu görmem için."
            case .accessibility: return "Tıklayıp yazabilmem ve parola alanlarını gizleyebilmem için."
            }
        }

        /// Onarım yalnız seçilen servisin bu uygulamaya ait kaydını yeniler.
        public var resetArguments: [String] {
            let service = self == .screenRecording ? "ScreenCapture" : "Accessibility"
            return ["reset", service, "tr.alterego.app"]
        }

        public var settingsURL: String {
            let pane = self == .screenRecording ? "Privacy_ScreenCapture" : "Privacy_Accessibility"
            return "x-apple.systempreferences:com.apple.preference.security?\(pane)"
        }
    }

    public let granted: [Kind: Bool]

    public init(granted: [Kind: Bool]) { self.granted = granted }

    /// `izinler` alanı yoksa ya da okunamadıysa nil: bilinmeyen izin eksik sayılmaz.
    public init?(json: Any?) {
        guard let ham = json as? [String: Any] else { return nil }
        var g: [Kind: Bool] = [:]
        for k in Kind.allCases { if let v = ham[k.rawValue] as? Bool { g[k] = v } }
        guard !g.isEmpty else { return nil }
        granted = g
    }

    public var missing: [Kind] { Kind.allCases.filter { granted[$0] == false } }
}

/// Yerel izleme panosunun adresleri. Yığın kapalıysa sunucu göndermez, bağlantılar gösterilmez.
public struct MonitoringLinks: Sendable, Equatable {
    public let panel: URL
    private let traceTemplate: String

    public init?(json: Any?) {
        guard let o = json as? [String: Any], let pano = o["pano"] as? String, let url = URL(string: pano),
              url.host == "127.0.0.1", let iz = o["iz"] as? String, iz.hasPrefix("http://127.0.0.1:") else { return nil }
        panel = url
        traceTemplate = iz
    }

    /// Görev kimliği iz kimliğiyle aynıdır (32 onaltılık hane).
    public func trace(_ gorev: String?) -> URL? {
        guard let gorev, gorev.count == 32, gorev.allSatisfy(\.isHexDigit) else { return nil }
        return URL(string: traceTemplate.replacingOccurrences(of: "{gorev}", with: gorev))
    }
}

public struct SystemHealthStatus: Sendable, Equatable {
    public let omlx: Bool
    public let omlxSurec: Bool
    public let model: String
    public let freefall: Bool
    public let ocr: Bool
    public let whisper: Bool
    public let google: GoogleConnectionMode
    public let permissions: MacPermissions?
    public let monitoring: MonitoringLinks?
    /// Qwen4 dışında bir model seçili; `model` ve `link` ona aittir.
    public let cloud: Bool
    public let link: ModelLink

    public init(omlx: Bool, model: String, freefall: Bool, ocr: Bool, whisper: Bool, google: GoogleConnectionMode,
                omlxSurec: Bool = false, permissions: MacPermissions? = nil, monitoring: MonitoringLinks? = nil,
                cloud: Bool = false, link: ModelLink = .ready) {
        self.cloud = cloud
        self.link = link
        self.monitoring = monitoring
        self.permissions = permissions
        self.omlx = omlx
        self.omlxSurec = omlxSurec
        self.model = model
        self.freefall = freefall
        self.ocr = ocr
        self.whisper = whisper
        self.google = google
    }
}

public enum ServerEvent: Sendable, Equatable {
    case basladi(istek: String)
    case durum(istek: String, olay: String, adim: Int?, profil: String?, ekranSonucu: String?)
    case adimNotu(istek: String, ekran: Bool)
    case arac(istek: String, ad: String, uygulama: String?, sadeceOku: Bool, surus: Bool)
    case aracSonuc(istek: String, ad: String, ok: Bool, dogrulandi: Bool?, sure: Double?)
    case taslak(istek: String, gorev: String?, adim: Int, metin: String)
    case onay(istek: String, soru: String, baslik: String, ayrinti: String)
    case sonuc(istek: String, gorev: String?, durum: String, yanit: String, kanit: String?, sure: Double?, ekranSonucu: String?, hassas: Bool = false, teslim: [DeliveredFile] = [], devam: Bool = false)
    case geriAlindi(istek: String, gorev: String, veriler: [UndoResult])
    case gecmis(istek: String, veriler: [HistoryEntry], ozel: Bool)
    case hafiza(istek: String, veriler: [MemoryRecord])
    case hafizaSonuc(istek: String, result: MemoryMutationResult)
    case yeni(istek: String)
    case sistemDurumu(istek: String, status: SystemHealthStatus)
    case modelBaslat(istek: String)
    case sesMetin(istek: String, metin: String)
    case bugun(istek: String, ozet: TodaySummary)
    case gecmisYuklendi(istek: String, adet: Int)
    case modelAyar(istek: String, ayar: ModelSettings)
    case modelListesi(istek: String, saglayici: String, modeller: [ModelInfo])
    case modelSecildi(istek: String, secim: ModelSelection)
    case hata(istek: String, kod: String, neden: String? = nil)

    public var requestID: String {
        switch self {
        case .basladi(let istek),
             .durum(let istek, _, _, _, _),
             .adimNotu(let istek, _),
             .arac(let istek, _, _, _, _),
             .aracSonuc(let istek, _, _, _, _),
             .taslak(let istek, _, _, _),
             .onay(let istek, _, _, _),
             .sonuc(let istek, _, _, _, _, _, _, _, _, _),
             .geriAlindi(let istek, _, _),
             .gecmis(let istek, _, _),
             .hafiza(let istek, _),
             .hafizaSonuc(let istek, _),
             .yeni(let istek),
             .sistemDurumu(let istek, _),
             .modelBaslat(let istek),
             .sesMetin(let istek, _),
             .bugun(let istek, _),
             .gecmisYuklendi(let istek, _),
             .modelAyar(let istek, _),
             .modelListesi(let istek, _, _),
             .modelSecildi(let istek, _),
             .hata(let istek, _, _):
            return istek
        }
    }

    public var typeLabel: String {
        switch self {
        case .basladi: return "basladi"
        case .durum: return "durum"
        case .adimNotu: return "adim_notu"
        case .arac: return "arac"
        case .aracSonuc: return "arac_sonuc"
        case .taslak: return "taslak"
        case .onay: return "onay"
        case .sonuc: return "sonuc"
        case .gecmis: return "gecmis"
        case .hafiza: return "hafiza"
        case .hafizaSonuc: return "hafiza_sonuc"
        case .yeni: return "yeni"
        case .sistemDurumu: return "sistem_durumu"
        case .modelBaslat: return "model_baslat"
        case .sesMetin: return "ses_metin"
        case .bugun: return "bugun"
        case .geriAlindi: return "geri_alindi"
        case .gecmisYuklendi: return "gecmis_yuklendi"
        case .modelAyar: return "model_ayar"
        case .modelListesi: return "model_listesi"
        case .modelSecildi: return "model_secildi"
        case .hata: return "hata"
        }
    }
}

public enum TaskOutcomeStatus: Sendable, Equatable {
    case running
    case waitingApproval
    case canceling
    case completedVerified
    case completed
    case answered
    case unverified
    case ambiguous
    case denied
    case canceled
    case userTookControl
    case stopped
    case error

    public static func fromBackend(durum: String, kanit: String?, ekranSonucu: String?) -> TaskOutcomeStatus {
        switch durum {
        case "tamam":
            switch kanit {
            case "dogrulandi":
                return .completedVerified
            case "eksik":
                return .unverified
            default:
                return .completed
            }
        case "yanit":
            return .answered
        case "dogrulanamadi":
            return .unverified
        case "belirsiz":
            return .ambiguous
        case "reddedildi":
            return .denied
        case "iptal":
            return .canceled
        case "durduruldu":
            if ekranSonucu == "kullanici_devraldi" {
                return .userTookControl
            }
            return .stopped
        default:
            return .error
        }
    }

    public var isTerminal: Bool {
        switch self {
        case .running, .waitingApproval, .canceling:
            return false
        default:
            return true
        }
    }

    public var labelTR: String {
        switch self {
        case .running: return "Çalışıyor"
        case .waitingApproval: return "Onay bekleniyor"
        case .canceling: return "Durduruluyor"
        case .completedVerified: return "Tamamlandı · Doğrulandı"
        case .completed: return "Tamamlandı"
        case .answered: return "Yanıtlandı"
        case .unverified: return "Doğrulanamadı"
        case .ambiguous: return "Sonuç belirsiz"
        case .denied: return "Onay verilmedi"
        case .canceled: return "İptal edildi"
        case .userTookControl: return "Kontrol kullanıcıya geçti"
        case .stopped: return "Durduruldu"
        case .error: return "Hata"
        }
    }

    public var symbolName: String {
        switch self {
        case .running: return "arrow.trianglehead.2.clockwise"
        case .waitingApproval: return "exclamationmark.shield"
        case .canceling: return "stop.circle"
        case .completedVerified: return "checkmark.seal.fill"
        case .completed, .answered: return "checkmark.circle.fill"
        case .unverified, .ambiguous: return "questionmark.diamond.fill"
        case .denied: return "nosign"
        case .canceled: return "stop.circle.fill"
        case .userTookControl: return "hand.raised.fill"
        case .stopped: return "pause.circle.fill"
        case .error: return "exclamationmark.triangle.fill"
        }
    }
}

public enum ToolStepState: Sendable, Equatable {
    case running
    case verified
    case completed
    case unverified
    case failed

    public var labelTR: String {
        switch self {
        case .running: return "Çalışıyor"
        case .verified: return "Doğrulandı"
        case .completed: return "Tamamlandı"
        case .unverified: return "Doğrulanamadı"
        case .failed: return "Başarısız"
        }
    }

    public var symbolName: String {
        switch self {
        case .running: return "ellipsis.circle"
        case .verified: return "checkmark.seal"
        case .completed: return "checkmark.circle"
        case .unverified: return "questionmark.diamond"
        case .failed: return "xmark.circle"
        }
    }
}

public struct ToolStepItem: Sendable, Equatable, Identifiable {
    public let id: String
    public let name: String
    public var targetApp: String?
    public var readOnly: Bool
    public var state: ToolStepState
    public var durationSeconds: Double?

    public init(
        id: String = UUID().uuidString,
        name: String,
        targetApp: String? = nil,
        readOnly: Bool = false,
        state: ToolStepState = .running,
        durationSeconds: Double? = nil
    ) {
        self.id = id
        self.name = name
        self.targetApp = targetApp
        self.readOnly = readOnly
        self.state = state
        self.durationSeconds = durationSeconds
    }
}

public struct PendingApproval: Sendable, Equatable, Identifiable {
    public var id: String { soru }
    public let istek: String
    public let soru: String
    public let baslik: String
    public let ayrinti: String
    public let receivedAt: Date
    public var isSubmitting: Bool = false

    public init(istek: String, soru: String, baslik: String, ayrinti: String, receivedAt: Date = Date()) {
        self.istek = istek
        self.soru = soru
        self.baslik = baslik
        self.ayrinti = ayrinti
        self.receivedAt = receivedAt
    }
}

public enum FreefallIndicatorState: Sendable, Equatable {
    case idle
    case active(app: String?, readOnly: Bool, driveMode: Bool)
    case userTookControl
}

public enum ConnectionState: Sendable, Equatable {
    case connecting
    case ready
    case disconnected(reason: String)

    public var isReady: Bool {
        if case .ready = self { return true }
        return false
    }
}

public struct ConversationTurn: Sendable, Equatable, Identifiable {
    public let id: String
    public let requestID: String
    public let userPrompt: String
    public var draftStep: Int?
    public var draftText: String
    public var finalResponse: String
    public var status: TaskOutcomeStatus
    public var rawDurum: String?
    public var gorev: String?  // iz kimliği
    public var kanit: String?
    public var files: [DeliveredFile]
    /// Arka plan bu işin kaydını tutuyor: "devam et" kaldığı yerden sürdürür.
    public var resumable = false
    public var durationSeconds: Double?
    public var currentStepNumber: Int?
    public var activeProfile: String?
    public var toolSteps: [ToolStepItem]
    /// Uzun süren hazırlık ("Qwen4 başlatılıyor…"); görev ilerleyince kalkar.
    public var activity: String?
    public let createdAt: Date

    public init(
        id: String = UUID().uuidString,
        requestID: String,
        userPrompt: String,
        draftStep: Int? = nil,
        draftText: String = "",
        finalResponse: String = "",
        status: TaskOutcomeStatus = .running,
        rawDurum: String? = nil,
        kanit: String? = nil,
        durationSeconds: Double? = nil,
        currentStepNumber: Int? = nil,
        activeProfile: String? = nil,
        toolSteps: [ToolStepItem] = [],
        files: [DeliveredFile] = [],
        createdAt: Date = Date()
    ) {
        self.id = id
        self.requestID = requestID
        self.userPrompt = userPrompt
        self.draftStep = draftStep
        self.draftText = draftText
        self.finalResponse = finalResponse
        self.status = status
        self.rawDurum = rawDurum
        self.kanit = kanit
        self.durationSeconds = durationSeconds
        self.currentStepNumber = currentStepNumber
        self.activeProfile = activeProfile
        self.toolSteps = toolSteps
        self.files = files
        self.createdAt = createdAt
    }
}
