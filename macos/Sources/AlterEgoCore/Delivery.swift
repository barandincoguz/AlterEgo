import Foundation
import UniformTypeIdentifiers

/// Görevin bıraktığı dosya. Kayıt Python'daki iş defterindedir; burada yalnız gösterilir.
public struct DeliveredFile: Codable, Sendable, Equatable, Identifiable {
    public enum Change: String, Codable, Sendable {
        case created = "yeni", changed = "degisti", moved = "tasindi", trashed = "silindi"

        public var labelTR: String {
            switch self {
            case .created: return "Yeni"
            case .changed: return "Güncellendi"
            case .moved: return "Taşındı"
            case .trashed: return "Çöp Sepeti'nde"
            }
        }
    }

    public enum UndoState: Codable, Sendable, Equatable {
        case none, pending, done, failed(String)
    }

    public let path: String
    public let change: Change
    public var canUndo: Bool
    public var undoState: UndoState = .none

    private enum CodingKeys: String, CodingKey {
        case path = "yol", change = "islem", canUndo = "geri_alinabilir", undoState = "geri_alma"
    }

    public init(path: String, change: Change, canUndo: Bool) {
        self.path = path
        self.change = change
        self.canUndo = canUndo
    }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        path = try c.decode(String.self, forKey: .path)
        change = try c.decode(Change.self, forKey: .change)
        canUndo = try c.decodeIfPresent(Bool.self, forKey: .canUndo) ?? false
        undoState = try c.decodeIfPresent(UndoState.self, forKey: .undoState) ?? .none
        if undoState == .pending { undoState = .none }  // yanıt gelmeden kapanmış: yeniden denenebilir
    }

    init?(json: Any?) {
        guard let o = json as? [String: Any], let path = o["yol"] as? String, !path.isEmpty,
              let change = (o["islem"] as? String).flatMap(Change.init) else { return nil }
        self.init(path: path, change: change, canUndo: (o["geri_alinabilir"] as? Bool) ?? false)
    }

    public var id: String { path }
    public var name: String { (path as NSString).lastPathComponent }
    public var folder: String { ((path as NSString).deletingLastPathComponent as NSString).abbreviatingWithTildeInPath }

    private static let runnable: Set<String> = [
        "app", "command", "tool", "sh", "zsh", "bash", "fish", "csh", "ksh", "terminal", "workflow", "action", "scpt", "scptd",
        "applescript", "pkg", "mpkg", "dmg", "py", "pyw", "rb", "pl", "php", "jar", "webloc", "inetloc", "fileloc", "url",
        "prefpane", "kext", "plugin", "mobileconfig", "shortcut", "osax", "xpc", "service", "saver", "ipa",
    ]

    /// Tek tıkla açmak bir programı çalıştırmamalı: betik ve programlar yalnız Finder'da gösterilir.
    /// Uzantı yetmez: uzantısız çalıştırılabilir dosyayı ve "şununla aç" bağı olan dosyayı Terminal açabilir.
    public var opensSafely: Bool {
        guard change != .trashed, undoState != .done else { return false }
        let target = URL(fileURLWithPath: path).resolvingSymlinksInPath()
        guard !Self.runnable.contains((path as NSString).pathExtension.lowercased()),
              !Self.runnable.contains(target.pathExtension.lowercased()) else { return false }
        let type = try? target.resourceValues(forKeys: [.contentTypeKey]).contentType
        return type?.conforms(to: .unixExecutable) != true
            && getxattr(target.path, "com.apple.LaunchServices.OpenWith", nil, 0, 0, 0) < 0
    }
}

public struct UndoResult: Sendable, Equatable {
    public let path: String
    public let ok: Bool
    public let reason: String?

    public init(path: String, ok: Bool, reason: String? = nil) {
        self.path = path
        self.ok = ok
        self.reason = reason
    }

    init?(json: Any?) {
        guard let o = json as? [String: Any], let path = o["yol"] as? String, let durum = o["durum"] as? String else { return nil }
        self.init(path: path, ok: durum == "geri_alindi", reason: o["neden"] as? String)
    }
}

extension TaskOutcomeStatus {
    /// Dosya bırakan işte rozet yalnız bilineni söyler: dosya kaydedildi. İçeriğin doğruluğunu kimse denetlemedi.
    public func label(files: [DeliveredFile]) -> String {
        guard self == .completed || self == .completedVerified, !files.isEmpty else { return labelTR }
        let saved = files.filter { ($0.change == .created || $0.change == .changed) && $0.undoState != .done }
        switch saved.count {
        case 0: return Self.completed.labelTR
        case 1: return "Kaydedildi: " + Self.shorten(saved[0].name)
        default: return "\(saved.count) dosya kaydedildi"
        }
    }

    private static func shorten(_ name: String, to limit: Int = 36) -> String {
        name.count <= limit ? name : "\(name.prefix(limit / 2 - 1))…\(name.suffix(limit / 2))"
    }
}

/// Uygulama önde değilken biten iş için bildirim. Bildirim merkezine istek, yanıt ya da dosya adı yazılmaz.
public struct FinishNotice: Equatable, Sendable {
    public let title: String
    public let body: String

    public static func make(for turn: ConversationTurn, appActive: Bool, commandBarVisible: Bool) -> FinishNotice? {
        guard turn.status.isTerminal, turn.status != .canceled, !appActive, !commandBarVisible else { return nil }
        switch turn.status {
        case .completed, .completedVerified, .answered:
            let n = turn.files.filter { $0.change != .trashed }.count
            return FinishNotice(title: "AlterEgo işi bitirdi", body: (n > 0 ? "\(n) dosya hazır. " : "") + "Görmek için tıklayın.")
        default:
            let label = turn.status.labelTR
            return FinishNotice(title: "AlterEgo durdu: " + label.prefix(1).lowercased(with: Locale(identifier: "tr_TR")) + label.dropFirst(),
                                body: "Ne yapıldığını görmek için tıklayın.")
        }
    }
}
