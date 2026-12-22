import Foundation

public enum CapsuleMode: Equatable {
    case hidden, compact, approval
}

/// Onay kartını aynı anda yalnız tek yüzey gösterir.
public enum ApprovalSurface: Equatable {
    case commandBar, sheet, capsule
}

public enum CapsuleLogic {
    public static func approvalSurface(mainWindowKey: Bool, commandBarVisible: Bool) -> ApprovalSurface {
        if commandBarVisible { return .commandBar }
        return mainWindowKey ? .sheet : .capsule
    }

    public static func mode(isBusy: Bool, hasApproval: Bool, mainWindowKey: Bool, commandBarVisible: Bool) -> CapsuleMode {
        if mainWindowKey || commandBarVisible { return .hidden }
        if hasApproval { return .approval }
        return isBusy ? .compact : .hidden
    }
}

public struct ApprovalCountdown {
    public let receivedAt: Date
    public let seconds: Int

    public init(receivedAt: Date, seconds: Int = 120) {
        self.receivedAt = receivedAt
        self.seconds = seconds
    }

    public func remaining(at now: Date) -> Int {
        max(0, seconds - Int(now.timeIntervalSince(receivedAt)))
    }

    public func expired(at now: Date) -> Bool {
        remaining(at: now) == 0
    }
}

/// Onayla düğmesinin ne zaman etkin olacağı: 1 sn silahlanma, gerekirse sonuna kaydırma, süre dolmamış.
public struct ApprovalGate {
    public static let armingDelay: TimeInterval = 1.0
    public let shownAt: Date
    public let needsScroll: Bool?

    public init(shownAt: Date, needsScroll: Bool?) {
        self.shownAt = shownAt
        self.needsScroll = needsScroll
    }

    /// Kesinlikle kısa metin (tek satır, en çok 80 karakter) en küçük yüksekliğe sığar; diğerleri ölçülene dek bilinmez (nil).
    public static func initialNeedsScroll(ayrinti: String) -> Bool? {
        if ayrinti.isEmpty { return false }
        if !ayrinti.contains("\n") && ayrinti.count <= 80 { return false }
        return nil
    }

    /// Yalnız gerçek ölçüm (iki boyut da > 0) karar verir.
    public static func needsScroll(content: Double, container: Double) -> Bool? {
        guard content > 0, container > 0 else { return nil }
        return content > container + 2
    }

    public func canApprove(at now: Date, seenEnd: Bool, expired: Bool) -> Bool {
        if expired { return false }
        if now.timeIntervalSince(shownAt) < Self.armingDelay { return false }
        return needsScroll == false || seenEnd
    }
}
