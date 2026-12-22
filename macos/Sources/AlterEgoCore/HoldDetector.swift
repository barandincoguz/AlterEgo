import Foundation

public enum HotKeyGesture: Equatable, Sendable {
    case tap, holdBegan, holdEnded
}

/// Kısa basış ile basılı tutmayı ayırır. Zamanı dışarıdan alır, saf mantıktır.
public struct HoldDetector: Sendable {
    public let threshold: TimeInterval
    private var pressedAt: TimeInterval?
    private var holding = false

    public init(threshold: TimeInterval = 0.3) {
        self.threshold = threshold
    }

    public mutating func press(at time: TimeInterval) {
        pressedAt = time
        holding = false
    }

    public mutating func tick(at time: TimeInterval) -> HotKeyGesture? {
        guard let start = pressedAt, !holding, time - start >= threshold else { return nil }
        holding = true
        return .holdBegan
    }

    public mutating func release(at time: TimeInterval) -> HotKeyGesture {
        let wasHolding = holding
        pressedAt = nil
        holding = false
        return wasHolding ? .holdEnded : .tap
    }
}
