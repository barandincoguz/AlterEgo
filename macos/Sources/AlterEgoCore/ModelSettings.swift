import Foundation

public struct ModelProvider: Sendable, Equatable, Identifiable {
    public let id: String
    public let title: String
    public let needsKey: Bool
    public let needsAddress: Bool
    public let hasKey: Bool
    public let suggestion: String
    public let note: String

    init?(json: Any?) {
        guard let o = json as? [String: Any], let ad = o["ad"] as? String else { return nil }
        id = ad
        title = (o["baslik"] as? String) ?? ad
        needsKey = (o["anahtar_gerek"] as? Bool) ?? false
        needsAddress = (o["adres_gerek"] as? Bool) ?? false
        hasKey = (o["anahtar_var"] as? Bool) ?? false
        suggestion = (o["oneri"] as? String) ?? ""
        note = (o["not"] as? String) ?? ""
    }
}

/// Şu an seçili model.
public struct ModelSelection: Sendable, Equatable {
    public let provider: String
    public let title: String
    public let model: String
    public let address: String
    public let noRetention: Bool
    public let fallback: Bool
    public let cloud: Bool
    public let drivesScreen: Bool
    public let summary: String

    public init(provider: String, title: String, model: String, address: String, noRetention: Bool, fallback: Bool,
                cloud: Bool, drivesScreen: Bool, summary: String) {
        self.provider = provider
        self.title = title
        self.model = model
        self.address = address
        self.noRetention = noRetention
        self.fallback = fallback
        self.cloud = cloud
        self.drivesScreen = drivesScreen
        self.summary = summary
    }

    /// Yazılanlar bu Mac'ten çıkıyor mu? Ollama'nın "…cloud" modelleri yerel adresten kendi sunucularına gider.
    public static func sendsData(provider: String, model: String) -> Bool {
        switch provider {
        case "yerel", "lmstudio": return false
        case "ollama": return model.hasSuffix("cloud")
        default: return true
        }
    }

    init?(json: Any?) {
        guard let o = json as? [String: Any], let saglayici = o["saglayici"] as? String, let model = o["model"] as? String else { return nil }
        self.init(provider: saglayici, title: (o["baslik"] as? String) ?? saglayici, model: model, address: (o["adres"] as? String) ?? "",
                  noRetention: (o["saklamasin"] as? Bool) ?? true, fallback: (o["yedek"] as? Bool) ?? true,
                  cloud: (o["bulut"] as? Bool) ?? false, drivesScreen: (o["ekran"] as? Bool) ?? true, summary: (o["ozet"] as? String) ?? "")
    }
}

public struct ModelSettings: Sendable, Equatable {
    public let selection: ModelSelection
    public let providers: [ModelProvider]
}

/// "Dene ve kullan" ve liste isteği. Anahtar hata ayıklama çıktısına düşmesin diye açıklama elle yazılır.
public struct ModelChoice: Sendable, Equatable, CustomStringConvertible, CustomDebugStringConvertible, CustomReflectable {
    public let provider: String
    public let model: String
    public let address: String
    public let noRetention: Bool
    public let fallback: Bool
    public let key: String?

    public init(provider: String, model: String, address: String, noRetention: Bool, fallback: Bool, key: String?) {
        self.provider = provider
        self.model = model
        self.address = address
        self.noRetention = noRetention
        self.fallback = fallback
        self.key = key
    }

    public var description: String { "ModelChoice(\(provider), \(model), anahtar: \(key == nil ? "yok" : "var"))" }
    public var debugDescription: String { description }
    public var customMirror: Mirror { Mirror(self, children: ["provider": provider, "model": model]) }
}

public struct ModelInfo: Sendable, Equatable, Identifiable {
    public let id: String
    public let name: String
    /// nil: sağlayıcı bildirmiyor, "Dene" öğrenir.
    public let tools: Bool?
    public let image: Bool?
    public let context: Int?
    /// 1M token için [giriş, çıkış] dolar.
    public let price: [Double]?
    public let noRetention: Bool?

    public init(id: String, name: String, tools: Bool?, image: Bool?, context: Int?, price: [Double]?, noRetention: Bool?) {
        self.id = id
        self.name = name
        self.tools = tools
        self.image = image
        self.context = context
        self.price = price
        self.noRetention = noRetention
    }

    init?(json: Any?) {
        guard let o = json as? [String: Any], let id = o["id"] as? String else { return nil }
        let fiyat = (o["fiyat"] as? [Any])?.compactMap { ($0 as? NSNumber)?.doubleValue }
        self.init(id: id, name: (o["ad"] as? String) ?? id, tools: o["arac"] as? Bool, image: o["goruntu"] as? Bool,
                  context: o["baglam"] as? Int, price: fiyat?.count == 2 ? fiyat : nil, noRetention: o["saklamasiz"] as? Bool)
    }

    public var detail: String {
        var parcalar: [String] = []
        if let image { parcalar.append(image ? "görüntü okur" : "yalnız metin") }
        if let context { parcalar.append((context >= 1_000_000 ? "\(context / 1_000_000)M" : "\(context / 1000)K") + " bağlam") }
        if let price {
            parcalar.append(String(format: "1M token: $%.2f giriş, $%.2f çıkış", locale: Locale(identifier: "en_US_POSIX"), price[0], price[1]))
        }
        return parcalar.joined(separator: " · ")
    }

    /// Seçilemeyecek modelleri gizler; önerilen model başa gelir, sıra bunun dışında korunur.
    public static func filter(_ all: [ModelInfo], query: String, noRetention: Bool, suggestion: String) -> [ModelInfo] {
        let sozcukler = query.lowercased().split(separator: " ")
        let uygun = all.filter { m in
            let metin = (m.id + " " + m.name).lowercased()
            return m.tools != false && !(noRetention && m.noRetention == false) && sozcukler.allSatisfy { metin.contains($0) }
        }
        return uygun.filter { $0.id == suggestion } + uygun.filter { $0.id != suggestion }
    }
}

public struct ModelFeedback: Sendable, Equatable {
    public let text: String
    public let isError: Bool

    public init(text: String, isError: Bool) {
        self.text = text
        self.isError = isError
    }
}

/// Bulut bağlantısının son gerçek isteğe göre durumu.
public enum ModelLink: String, Sendable, Equatable {
    case ready = "hazir"
    case badKey = "anahtar"
    case noCredit = "kredi"
    case offline = "internet"
    case serverDown = "kapali"

    var labelTR: String {
        switch self {
        case .ready: return "Bağlı"
        case .badKey: return "Anahtar geçersiz"
        case .noCredit: return "Kredi bitti"
        case .offline: return "İnternet yok"
        case .serverDown: return "Sunucu kapalı"
        }
    }
}

extension SystemHealthStatus {
    public var modelOK: Bool { cloud ? link == .ready : omlx }

    /// Kenar çubuğundaki "Model" satırı.
    public var modelLabel: String {
        guard cloud else { return omlx ? model : "oMLX kapalı" }
        return link == .ready ? String(model.split(separator: "/").last ?? "") : link.labelTR
    }
}
