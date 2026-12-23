import AppKit
import SwiftUI
import AlterEgoCore

/// Görevin bıraktığı dosyalar: aç, Finder'da göster, geri al.
struct DeliveryCard: View {
    let store: SessionStore
    let turn: ConversationTurn
    var limit = 6

    @State private var expanded = false
    @State private var missing: String?

    private var shown: [DeliveredFile] { expanded ? turn.files : Array(turn.files.prefix(limit)) }

    var body: some View {
        VStack(alignment: .leading, spacing: Spacing.sm) {
            ForEach(shown) { file in
                row(file)
                if file.id != shown.last?.id { Divider() }
            }
            if turn.files.count > limit {
                Button(expanded ? "Daha az göster" : "\(turn.files.count - limit) dosya daha") { expanded.toggle() }
                    .buttonStyle(.borderless)
                    .font(.caption)
            }
        }
        .padding(Spacing.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(
            RoundedRectangle(cornerRadius: Radius.control, style: .continuous)
                .fill(Color(nsColor: .controlBackgroundColor))
        )
        .overlay(
            RoundedRectangle(cornerRadius: Radius.control, style: .continuous)
                .strokeBorder(Color(nsColor: .separatorColor).opacity(0.5), lineWidth: 1)
        )
        .accessibilityIdentifier("delivery-card")
    }

    private func row(_ file: DeliveredFile) -> some View {
        HStack(alignment: .center, spacing: Spacing.sm) {
            Image(nsImage: NSWorkspace.shared.icon(forFile: file.path))
                .resizable()
                .frame(width: 28, height: 28)
                .accessibilityHidden(true)
            VStack(alignment: .leading, spacing: 1) {
                Text(file.name)
                    .font(.callout.weight(.medium))
                    .strikethrough(file.undoState == .done)
                    .lineLimit(1)
                    .truncationMode(.middle)
                Text(detail(file))
                    .font(.caption)
                    .foregroundStyle(isProblem(file) ? Color(nsColor: .systemOrange) : Color.secondary)
                    .lineLimit(2)
            }
            .help(file.path)
            Spacer(minLength: Spacing.sm)
            if file.opensSafely {
                Button("Aç") { open(file) }
                    .accessibilityLabel("\(file.name) dosyasını aç")
            }
            if file.change != .trashed && file.undoState != .done {
                Button("Finder'da göster") { reveal(file) }
                    .accessibilityLabel("\(file.name) dosyasını Finder'da göster")
            }
            if file.canUndo && file.undoState != .done {
                Button("Geri al") { Task { await store.undo(turnID: turn.id, path: file.path) } }
                    .disabled(file.undoState == .pending || store.isBusy || !store.connectionState.isReady)
                    .help("Bu dosyayı görevden önceki hâline döndürür")
                    .accessibilityLabel("\(file.name) dosyasındaki değişikliği geri al")
            }
        }
        .controlSize(.small)
    }

    private func detail(_ file: DeliveredFile) -> String {
        switch file.undoState {
        case .done: return "Geri alındı"
        case .pending: return "Geri alınıyor…"
        case .failed(let reason): return "Geri alınamadı: \(reason)"
        case .none: break
        }
        if missing == file.path { return "Dosya artık bu yerde değil." }
        return "\(file.change.labelTR) · \(file.folder)"
    }

    private func isProblem(_ file: DeliveredFile) -> Bool {
        if case .failed = file.undoState { return true }
        return missing == file.path
    }

    private func open(_ file: DeliveredFile) {
        guard exists(file) else { return }
        if !NSWorkspace.shared.open(URL(fileURLWithPath: file.path)) { reveal(file) }
    }

    private func reveal(_ file: DeliveredFile) {
        guard exists(file) else { return }
        NSWorkspace.shared.activateFileViewerSelecting([URL(fileURLWithPath: file.path)])
    }

    private func exists(_ file: DeliveredFile) -> Bool {
        let ok = FileManager.default.fileExists(atPath: file.path)
        missing = ok ? nil : file.path
        return ok
    }
}

/// Yarım kalan son görev için tek tıkla "devam et".
struct ResumeButton: View {
    let store: SessionStore
    let turn: ConversationTurn

    var body: some View {
        if store.canResume(turn) {
            Button {
                Task { await store.resumeLastTask() }
            } label: {
                Label("Kaldığı yerden sürdür", systemImage: "arrow.clockwise")
            }
            .controlSize(.small)
            .accessibilityIdentifier("resume-button")
        }
    }
}
