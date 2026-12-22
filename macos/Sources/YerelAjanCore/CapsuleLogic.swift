import Foundation

public enum CapsuleMode: Equatable {
    case hidden, compact, approval
}

public enum CapsuleLogic {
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
    public let needsScroll: Bool

    public init(shownAt: Date, needsScroll: Bool) {
        self.shownAt = shownAt
        self.needsScroll = needsScroll
    }

    public func canApprove(at now: Date, seenEnd: Bool, expired: Bool) -> Bool {
        if expired { return false }
        if now.timeIntervalSince(shownAt) < Self.armingDelay { return false }
        return !needsScroll || seenEnd
    }
}
