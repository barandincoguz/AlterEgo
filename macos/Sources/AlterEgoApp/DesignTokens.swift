import AppKit
import SwiftUI
import AlterEgoCore

enum Spacing {
    static let xs: CGFloat = 4
    static let sm: CGFloat = 8
    static let md: CGFloat = 12
    static let lg: CGFloat = 16
    static let xl: CGFloat = 24
    static let xxl: CGFloat = 32
}

enum Radius {
    static let control: CGFloat = 8
    static let card: CGFloat = 12
    static let floating: CGFloat = 14
}

enum Measure {
    static let readingMaxWidth: CGFloat = 720
    static let approvalMaxWidth: CGFloat = 560
}

struct AdaptiveFloatingSurface: ViewModifier {
    let cornerRadius: CGFloat
    let tintColor: Color?

    @Environment(\.accessibilityReduceTransparency) private var reduceTransparency
    @Environment(\.colorSchemeContrast) private var contrast

    func body(content: Content) -> some View {
        let useSolidFallback = reduceTransparency || contrast == .increased
        if useSolidFallback {
            content
                .background(
                    RoundedRectangle(cornerRadius: cornerRadius, style: .continuous)
                        .fill(Color(nsColor: .controlBackgroundColor))
                )
                .overlay(
                    RoundedRectangle(cornerRadius: cornerRadius, style: .continuous)
                        .strokeBorder(
                            Color(nsColor: .separatorColor).opacity(contrast == .increased ? 0.9 : 0.6),
                            lineWidth: contrast == .increased ? 1.5 : 1
                        )
                )
        } else {
            let glass: Glass = if let tintColor {
                .regular.tint(tintColor)
            } else {
                .regular
            }
            content
                .glassEffect(glass, in: .rect(cornerRadius: cornerRadius))
        }
    }
}

extension View {
    func adaptiveFloatingSurface(cornerRadius: CGFloat = Radius.floating, tint: Color? = nil) -> some View {
        modifier(AdaptiveFloatingSurface(cornerRadius: cornerRadius, tintColor: tint))
    }

    @ViewBuilder
    func subtleMotion<V: Equatable>(_ value: V, reduceMotion: Bool) -> some View {
        if reduceMotion {
            self.animation(nil, value: value)
        } else {
            self.animation(.easeOut(duration: 0.16), value: value)
        }
    }
}

struct OutcomeTone {
    let foreground: Color
    let background: Color
    let border: Color

    static func forStatus(_ status: TaskOutcomeStatus, highContrast: Bool) -> OutcomeTone {
        let bgOpacity = highContrast ? 0.22 : 0.12
        let borderOpacity = highContrast ? 0.75 : 0.28
        switch status {
        case .completedVerified, .completed, .answered:
            return OutcomeTone(
                foreground: Color(nsColor: .systemGreen),
                background: Color(nsColor: .systemGreen).opacity(bgOpacity),
                border: Color(nsColor: .systemGreen).opacity(borderOpacity)
            )
        case .running, .canceling:
            return OutcomeTone(
                foreground: Color.accentColor,
                background: Color.accentColor.opacity(bgOpacity),
                border: Color.accentColor.opacity(borderOpacity)
            )
        case .waitingApproval, .unverified, .ambiguous, .userTookControl, .stopped:
            return OutcomeTone(
                foreground: Color(nsColor: .systemOrange),
                background: Color(nsColor: .systemOrange).opacity(bgOpacity),
                border: Color(nsColor: .systemOrange).opacity(borderOpacity)
            )
        case .denied, .canceled:
            return OutcomeTone(
                foreground: Color.secondary,
                background: Color(nsColor: .quaternaryLabelColor).opacity(highContrast ? 0.35 : 0.2),
                border: Color(nsColor: .separatorColor).opacity(highContrast ? 0.9 : 0.45)
            )
        case .error:
            return OutcomeTone(
                foreground: Color(nsColor: .systemRed),
                background: Color(nsColor: .systemRed).opacity(bgOpacity),
                border: Color(nsColor: .systemRed).opacity(borderOpacity)
            )
        }
    }
}

struct TaskOutcomeBadge: View {
    let status: TaskOutcomeStatus
    let durationSeconds: Double?
    var files: [DeliveredFile] = []

    @Environment(\.colorSchemeContrast) private var contrast

    var body: some View {
        let tone = OutcomeTone.forStatus(status, highContrast: contrast == .increased)
        HStack(spacing: Spacing.xs + 2) {
            if status == .running || status == .canceling {
                ProgressView()
                    .controlSize(.mini)
                    .accessibilityHidden(true)
            } else {
                Image(systemName: status.symbolName)
                    .font(.caption.weight(.medium))
                    .foregroundStyle(tone.foreground)
                    .accessibilityHidden(true)
            }
            Text(status.label(files: files))
                .font(.caption.weight(.medium))
                .foregroundStyle(Color.primary)
            if let durationSeconds, status.isTerminal {
                Text(String(format: "%.1f sn", durationSeconds))
                    .font(.caption.monospacedDigit())
                    .foregroundStyle(Color.secondary)
            }
        }
        .padding(.horizontal, Spacing.sm)
        .padding(.vertical, Spacing.xs)
        .background(
            RoundedRectangle(cornerRadius: Radius.control, style: .continuous)
                .fill(tone.background)
        )
        .overlay(
            RoundedRectangle(cornerRadius: Radius.control, style: .continuous)
                .strokeBorder(tone.border, lineWidth: contrast == .increased ? 1.2 : 0.75)
        )
        .accessibilityElement(children: .combine)
        .accessibilityLabel(accessibilityDescription)
    }

    private var accessibilityDescription: String {
        if let durationSeconds, status.isTerminal {
            return "Görev durumu: \(status.label(files: files)), süre \(String(format: "%.1f", durationSeconds)) saniye"
        }
        return "Görev durumu: \(status.label(files: files))"
    }
}
