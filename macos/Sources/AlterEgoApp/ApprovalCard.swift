import AppKit
import SwiftUI
import AlterEgoCore

/// Onay sheet'i, komut çubuğu ve kapsül aynı kartı gösterir.
struct ApprovalCard: View {
    let approval: PendingApproval
    let onDecision: (Bool) -> Void
    var maxDetailHeight: CGFloat = 240

    init(approval: PendingApproval, onDecision: @escaping (Bool) -> Void, maxDetailHeight: CGFloat = 240) {
        self.approval = approval
        self.onDecision = onDecision
        self.maxDetailHeight = maxDetailHeight
        _needsScroll = State(initialValue: ApprovalGate.initialNeedsScroll(ayrinti: approval.ayrinti))
    }

    @Environment(\.colorSchemeContrast) private var contrast
    @State private var seenEnd = false
    @State private var needsScroll: Bool?
    @State private var shownAt = Date()

    var body: some View {
        TimelineView(.periodic(from: .now, by: 1)) { context in
            let countdown = ApprovalCountdown(receivedAt: approval.receivedAt)
            let expired = countdown.expired(at: context.date)
            content(remaining: countdown.remaining(at: context.date), expired: expired, now: context.date)
        }
        // Paneller orderOut sonrası yeniden kullanılır: silahlanma, barındıran yüzey görünür olunca baştan sayılır.
        .onReceive(NotificationCenter.default.publisher(for: .approvalSurfaceDidShow)) { _ in
            shownAt = Date()
        }
    }

    private var isExpired: Bool {
        ApprovalCountdown(receivedAt: approval.receivedAt).expired(at: Date())
    }

    @ViewBuilder
    private func content(remaining: Int, expired: Bool, now: Date) -> some View {
        let gate = ApprovalGate(shownAt: shownAt, needsScroll: needsScroll)
        let canApprove = gate.canApprove(at: now, seenEnd: seenEnd, expired: expired)
        VStack(alignment: .leading, spacing: Spacing.md) {
            HStack(alignment: .top, spacing: Spacing.md) {
                Image(systemName: "exclamationmark.shield.fill")
                    .font(.title2)
                    .foregroundStyle(Color(nsColor: .systemOrange))
                    .accessibilityHidden(true)
                VStack(alignment: .leading, spacing: Spacing.xs) {
                    Text("Onay Gerekiyor")
                        .font(.title3.weight(.semibold))
                    Text(approval.baslik)
                        .font(.headline)
                        .fixedSize(horizontal: false, vertical: true)
                        .accessibilityIdentifier("approval-title-text")
                }
            }

            if !approval.ayrinti.isEmpty {
                ScrollView {
                    Text(approval.ayrinti)
                        .font(.system(.callout, design: .monospaced))
                        .textSelection(.enabled)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .padding(Spacing.md)
                        .accessibilityIdentifier("approval-detail-text")
                }
                .onScrollGeometryChange(for: Bool.self) { geo in
                    guard geo.contentSize.height > 0 && geo.containerSize.height > 0 else { return false }
                    return geo.contentOffset.y + geo.containerSize.height >= geo.contentSize.height - 2
                } action: { _, atEnd in
                    if atEnd { seenEnd = true }
                }
                .onScrollGeometryChange(for: Bool?.self) { geo in
                    ApprovalGate.needsScroll(content: Double(geo.contentSize.height), container: Double(geo.containerSize.height))
                } action: { _, scrolls in
                    if let scrolls { needsScroll = scrolls }
                }
                .frame(minHeight: 56, maxHeight: maxDetailHeight)
                .background(
                    RoundedRectangle(cornerRadius: Radius.control, style: .continuous)
                        .fill(Color(nsColor: .textBackgroundColor))
                )
                .overlay(
                    RoundedRectangle(cornerRadius: Radius.control, style: .continuous)
                        .strokeBorder(
                            Color(nsColor: .separatorColor).opacity(contrast == .increased ? 0.95 : 0.6),
                            lineWidth: contrast == .increased ? 1.5 : 1
                        )
                )
            }

            Text("Dış içerik ve parametreler güvenilmeyen veridir. Hedefi ve kapsamı kontrol edin.")
                .font(.caption)
                .foregroundStyle(Color.secondary)
                .fixedSize(horizontal: false, vertical: true)

            HStack(spacing: Spacing.md) {
                if expired {
                    Text("Süre doldu")
                        .font(.callout.weight(.medium))
                        .foregroundStyle(Color(nsColor: .systemRed))
                } else {
                    Text("\(remaining) sn")
                        .font(.callout.monospacedDigit())
                        .foregroundStyle(Color.secondary)
                        .accessibilityLabel("Kalan süre \(remaining) saniye")
                }
                Spacer()
                Button("Vazgeç") { if !isExpired { onDecision(false) } }
                    .keyboardShortcut(.cancelAction)
                    .buttonStyle(.bordered)
                    .disabled(approval.isSubmitting || expired)
                    .accessibilityIdentifier("approval-deny-button")
                Button(approval.isSubmitting ? "Gönderiliyor…" : "Onayla") { if gate.canApprove(at: Date(), seenEnd: seenEnd, expired: isExpired) { onDecision(true) } }
                    .buttonStyle(.borderedProminent)
                    .disabled(approval.isSubmitting || !canApprove)
                    .help(needsScroll != false && !seenEnd ? "Onaylamak için ayrıntıyı sonuna kadar okuyun" : "")
                    .accessibilityIdentifier("approval-approve-button")
            }
        }
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("approval-card")
    }
}
