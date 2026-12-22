import AppKit
import SwiftUI
import YerelAjanCore

enum SidebarSection: String, Hashable, Identifiable {
    case chat
    case memory

    var id: String { rawValue }

    var titleTR: String {
        switch self {
        case .chat: return "Sohbet"
        case .memory: return "Hafıza"
        }
    }

    var symbolName: String {
        switch self {
        case .chat: return "bubble.left"
        case .memory: return "books.vertical"
        }
    }
}

final class AppLifecycleDelegate: NSObject, NSApplicationDelegate {
    var onTerminate: (() -> Void)?
    var onOpenPrompt: ((String) -> Void)?

    func applicationDidFinishLaunching(_ notification: Notification) {
        NSApp.setActivationPolicy(.regular)
        applyRequestedAppearanceIfSpecified()
        NSApp.activate(ignoringOtherApps: true)
    }

    func applicationWillTerminate(_ notification: Notification) {
        onTerminate?()
    }

    func application(_ application: NSApplication, open urls: [URL]) {
        for url in urls where url.scheme?.lowercased() == "yerelajan" {
            if let comps = URLComponents(url: url, resolvingAgainstBaseURL: false),
               let metin = comps.queryItems?.first(where: { $0.name == "metin" })?.value,
               !metin.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
                onOpenPrompt?(metin)
                NSApp.activate(ignoringOtherApps: true)
            }
        }
    }

    @MainActor
    private func applyRequestedAppearanceIfSpecified() {
        let args = CommandLine.arguments
        if let idx = args.firstIndex(of: "--appearance"), idx + 1 < args.count {
            let value = args[idx + 1].lowercased()
            if value == "dark" {
                NSApp.appearance = NSAppearance(named: .darkAqua)
            } else if value == "light" {
                NSApp.appearance = NSAppearance(named: .aqua)
            }
        }
    }
}

@main
struct YerelAjanApp: App {
    @NSApplicationDelegateAdaptor(AppLifecycleDelegate.self) private var delegate
    @ViewState private var store: SessionStore
    @ViewState private var selectedSection: SidebarSection = .chat
    @ViewState private var draftInput: String
    @ViewState private var hasConnected = false

    init() {
        let session = SessionStore.makeDefault()
        _store = ViewState(initialValue: session)
        let initialPrompt = Self.parseInitialPromptArgument()
        _draftInput = ViewState(initialValue: initialPrompt)
    }

    var body: some Scene {
        WindowGroup("Yerel Ajan", id: "main") {
            WorkspaceView(
                store: store,
                selectedSection: $selectedSection,
                draftInput: $draftInput
            )
            .frame(minWidth: 760, minHeight: 520)
            .task {
                delegate.onTerminate = {
                    let s = store
                    let sem = DispatchSemaphore(value: 0)
                    Task.detached {
                        await s.shutdown()
                        sem.signal()
                    }
                    _ = sem.wait(timeout: .now() + 3.5)
                }
                delegate.onOpenPrompt = { prompt in
                    // Never auto-submit external URLs; place into composer for explicit user review.
                    draftInput = prompt
                    selectedSection = .chat
                }
                guard !hasConnected else { return }
                hasConnected = true
                await store.connect()
            }
        }
        .defaultSize(width: 960, height: 660)
        .commands {
            CommandGroup(replacing: .newItem) {
                Button("Yeni Sohbet") {
                    selectedSection = .chat
                    Task { await store.startNewSession() }
                }
                .keyboardShortcut("n", modifiers: .command)
                .disabled(!store.connectionState.isReady)
            }
            CommandMenu("Görev") {
                Button("Aktif Görevi Durdur") {
                    Task { await store.cancelActiveTask() }
                }
                .keyboardShortcut(".", modifiers: .command)
                .disabled(!store.isBusy)

                Divider()

                Button("Sohbet") {
                    selectedSection = .chat
                }
                .keyboardShortcut("1", modifiers: .command)

                Button("Hafıza") {
                    selectedSection = .memory
                }
                .keyboardShortcut("2", modifiers: .command)

                Divider()

                Button("Bağlantıyı Yenile") {
                    Task {
                        if store.connectionState.isReady {
                            await store.refreshSystemStatus()
                        } else {
                            await store.reconnect()
                        }
                    }
                }
                .keyboardShortcut("r", modifiers: .command)
            }
        }

        MenuBarExtra("Yerel Ajan", systemImage: "smallcircle.filled.circle") {
            QuickCompanionPopover(
                store: store,
                draftInput: $draftInput,
                selectedSection: $selectedSection
            )
        }
        .menuBarExtraStyle(.window)
    }

    private static func parseInitialPromptArgument() -> String {
        let args = CommandLine.arguments
        if let idx = args.firstIndex(of: "--sor"), idx + 1 < args.count {
            return args[idx + 1]
        }
        return ""
    }
}

struct QuickCompanionPopover: View {
    let store: SessionStore
    @Binding var draftInput: String
    @Binding var selectedSection: SidebarSection

    @Environment(\.openWindow) private var openWindow
    @ViewState private var quickText: String = ""

    var body: some View {
        VStack(alignment: .leading, spacing: Spacing.md) {
            HStack(spacing: Spacing.sm) {
                Text("Yerel Ajan")
                    .font(.headline)
                Spacer()
                connectionIndicator
            }

            if case .active(let app, let readOnly, _) = store.freefallState {
                HStack(spacing: Spacing.sm) {
                    Image(systemName: "display")
                        .foregroundStyle(Color(nsColor: .systemOrange))
                    Text(readOnly ? "Ekran okunuyor\(app.map { " · \($0)" } ?? "")" : "Ekran kontrolü etkin\(app.map { " · \($0)" } ?? "")")
                        .font(.callout.weight(.medium))
                    Spacer()
                    Button("Durdur") {
                        Task { await store.cancelActiveTask() }
                    }
                    .buttonStyle(.borderedProminent)
                    .tint(Color(nsColor: .systemOrange))
                    .controlSize(.small)
                }
                .padding(Spacing.sm)
                .background(
                    RoundedRectangle(cornerRadius: Radius.control, style: .continuous)
                        .fill(Color(nsColor: .systemOrange).opacity(0.12))
                )
            }

            if let approval = store.pendingApproval {
                VStack(alignment: .leading, spacing: Spacing.xs) {
                    Label("Onay bekleniyor", systemImage: "exclamationmark.shield")
                        .font(.callout.weight(.medium))
                        .foregroundStyle(Color(nsColor: .systemOrange))
                    Text(approval.baslik)
                        .font(.caption)
                        .lineLimit(2)
                    Button("Ana pencerede incele") {
                        openWindow(id: "main")
                        NSApp.activate(ignoringOtherApps: true)
                    }
                    .controlSize(.small)
                }
            }

            HStack(spacing: Spacing.sm) {
                TextField("Hızlı görev veya soru yazın…", text: $quickText)
                    .textFieldStyle(.roundedBorder)
                    .disabled(!store.canSendMessage)
                    .onSubmit {
                        submitQuick()
                    }
                    .accessibilityLabel("Hızlı komut girişi")

                if store.isBusy {
                    Button("Durdur") {
                        Task { await store.cancelActiveTask() }
                    }
                    .buttonStyle(.borderedProminent)
                    .controlSize(.regular)
                } else {
                    Button("Gönder") {
                        submitQuick()
                    }
                    .buttonStyle(.borderedProminent)
                    .disabled(!store.canSendMessage || quickText.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
                }
            }

            if let latest = store.turns.last {
                Divider()
                VStack(alignment: .leading, spacing: Spacing.xs) {
                    TaskOutcomeBadge(status: latest.status, durationSeconds: latest.durationSeconds)
                    let preview = latest.finalResponse.isEmpty ? latest.draftText : latest.finalResponse
                    if !preview.isEmpty {
                        Text(preview)
                            .font(.callout)
                            .foregroundStyle(Color.primary)
                            .lineLimit(4)
                    }
                }
            }

            Divider()

            HStack {
                Button("Ana Pencereyi Aç") {
                    openWindow(id: "main")
                    NSApp.activate(ignoringOtherApps: true)
                }
                .buttonStyle(.borderless)
                .font(.callout)

                Spacer()

                if !store.connectionState.isReady {
                    Button("Yeniden Bağlan") {
                        Task { await store.reconnect() }
                    }
                    .buttonStyle(.borderless)
                    .font(.callout)
                } else {
                    Button("Yeni Sohbet") {
                        selectedSection = .chat
                        Task { await store.startNewSession() }
                    }
                    .buttonStyle(.borderless)
                    .font(.callout)
                }
            }
        }
        .padding(Spacing.lg)
        .frame(width: 360)
    }

    @ViewBuilder
    private var connectionIndicator: some View {
        switch store.connectionState {
        case .connecting:
            Label("Bağlanıyor", systemImage: "circle.dotted")
                .font(.caption)
                .foregroundStyle(Color.secondary)
        case .ready:
            Label("Hazır", systemImage: "checkmark.circle")
                .font(.caption)
                .foregroundStyle(Color(nsColor: .systemGreen))
        case .disconnected:
            Label("Bağlı değil", systemImage: "exclamationmark.triangle")
                .font(.caption)
                .foregroundStyle(Color(nsColor: .systemRed))
        }
    }

    private func submitQuick() {
        let text = quickText.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !text.isEmpty, store.canSendMessage else { return }
        quickText = ""
        selectedSection = .chat
        openWindow(id: "main")
        NSApp.activate(ignoringOtherApps: true)
        Task {
            _ = await store.sendMessage(text)
        }
    }
}
