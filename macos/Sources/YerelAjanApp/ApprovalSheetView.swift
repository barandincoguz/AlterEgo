import SwiftUI
import YerelAjanCore

struct ApprovalSheetView: View {
    let approval: PendingApproval
    let onDecision: (Bool) -> Void

    var body: some View {
        ApprovalCard(approval: approval, onDecision: onDecision)
            .id(approval.soru)
            .padding(Spacing.xl)
            .frame(width: Measure.approvalMaxWidth)
            .accessibilityIdentifier("approval-sheet")
    }
}
