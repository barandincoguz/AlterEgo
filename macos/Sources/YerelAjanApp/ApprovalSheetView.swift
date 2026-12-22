import AppKit
import SwiftUI
import YerelAjanCore

struct ApprovalSheetView: View {
    let approval: PendingApproval
    let onDecision: (Bool) -> Void

    @Environment(\.colorSchemeContrast) private var contrast

    var body: some View {
        VStack(alignment: .leading, spacing: Spacing.lg) {
            HStack(alignment: .top, spacing: Spacing.md) {
                Image(systemName: "exclamationmark.shield.fill")
                    .font(.title2)
                    .foregroundStyle(Color(nsColor: .systemOrange))
                    .accessibilityHidden(true)

                VStack(alignment: .leading, spacing: Spacing.xs) {
                    Text("Onay Gerekiyor")
                        .font(.title3.weight(.semibold))
                        .foregroundStyle(Color.primary)
                    Text(approval.baslik)
                        .font(.headline)
                        .foregroundStyle(Color.primary)
                        .fixedSize(horizontal: false, vertical: true)
                        .accessibilityIdentifier("approval-title-text")
                }
            }

            if !approval.ayrinti.isEmpty {
                VStack(alignment: .leading, spacing: Spacing.xs) {
                    Text("İşlem ayrıntıları (birebir backend verisi)")
                        .font(.caption.weight(.medium))
                        .foregroundStyle(Color.secondary)

                    ScrollView {
                        Text(approval.ayrinti)
                            .font(.system(.callout, design: .monospaced))
                            .foregroundStyle(Color.primary)
                            .textSelection(.enabled)
                            .frame(maxWidth: .infinity, alignment: .leading)
                            .padding(Spacing.md)
                            .accessibilityIdentifier("approval-detail-text")
                    }
                    .frame(minHeight: 96, maxHeight: 240)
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
            }

            VStack(alignment: .leading, spacing: Spacing.xs) {
                Text("Dış içerik, e-posta metni ve parametreler güvenilmeyen veridir. Hedefi, alıcıyı ve kapsamı kontrol edin.")
                    .font(.caption)
                    .foregroundStyle(Color.secondary)
                Text("Bu onay tek kullanımlıktır ve 120 saniye içinde yanıtlanmazsa otomatik olarak reddedilir.")
                    .font(.caption)
                    .foregroundStyle(Color.secondary)
            }

            Divider()

            HStack(spacing: Spacing.md) {
                Spacer()
                Button("Vazgeç") {
                    onDecision(false)
                }
                .keyboardShortcut(.cancelAction)
                .buttonStyle(.bordered)
                .disabled(approval.isSubmitting)
                .accessibilityIdentifier("approval-deny-button")

                Button(approval.isSubmitting ? "Gönderiliyor…" : "Onayla") {
                    onDecision(true)
                }
                .buttonStyle(.borderedProminent)
                .disabled(approval.isSubmitting)
                .accessibilityIdentifier("approval-approve-button")
            }
        }
        .padding(Spacing.xl)
        .frame(width: Measure.approvalMaxWidth)
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("approval-sheet")
    }
}
