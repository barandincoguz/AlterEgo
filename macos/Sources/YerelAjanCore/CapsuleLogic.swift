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
