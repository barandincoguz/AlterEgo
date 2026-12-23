import AppKit
import Observation
import SwiftUI
import AlterEgoCore

enum SidebarSection: String, Hashable, Identifiable {
    case today
    case chat
    case memory
    case model

    var id: String { rawValue }

    var titleTR: String {
        switch self {
        case .today: return "Bugün"
        case .chat: return "Sohbet"
        case .memory: return "Hafıza"
        case .model: return "Model"
        }
    }

    var symbolName: String {
        switch self {
        case .today: return "sun.max"
        case .chat: return "bubble.left"
        case .memory: return "books.vertical"
        case .model: return "cpu"
        }
    }
}

/// Onay kartının hangi yüzeyde görüneceğine karar veren pencere durumu (kapsül denetçisi günceller).
@MainActor
@Observable
final class SurfaceState {
    var mainWindowKey = false
    var commandBarVisible = false

    var approvalSurface: ApprovalSurface {
        CapsuleLogic.approvalSurface(mainWindowKey: mainWindowKey, commandBarVisible: commandBarVisible)
    }
}

@MainActor
enum AppModel {
    static let store = SessionStore.makeDefault()
    static let surface = SurfaceState()
    /// Ana pencereyi açan eylem; SwiftUI sahnesi kurulunca doldurulur.
    static var openMainWindow: (() -> Void)?
}

@MainActor
final class AppLifecycleDelegate: NSObject, NSApplicationDelegate {
    var onOpenPrompt: ((String) -> Void)?

    private let hotKey = GlobalHotKey()
    private var commandBar: CommandBarController?
    private var capsule: CapsuleController?
    private var holdDetector = HoldDetector()
    private var holdTimer: Timer?
    private let holdClock = ProcessInfo.processInfo
    private let recorder = VoiceRecorder()
    private var seenRunning: Set<String> = []
    private var spokenTurnID: String?
    private var pendingPrompt: String?
    private var purgeTimer: Timer?
    private static let showWindowNotification = Notification.Name("tr.alterego.app.pencereAc")

    /// Aynı paket kimliğiyle başka bir kopya çalışıyorsa onu öne alır ve bu süreç backend başlatmadan çıkar.
    private func yieldToRunningInstance() -> Bool {
        let me = ProcessInfo.processInfo.processIdentifier
        let id = Bundle.main.bundleIdentifier ?? "tr.alterego.app"
        guard let other = NSRunningApplication.runningApplications(withBundleIdentifier: id)
            .first(where: { $0.processIdentifier != me }) else { return false }
        if !CommandLine.arguments.contains("--arkaplan") {
            DistributedNotificationCenter.default().postNotificationName(
                Self.showWindowNotification, object: nil, userInfo: nil, deliverImmediately: true)
            other.activate()
        }
        return true
    }

    func applicationDidFinishLaunching(_ notification: Notification) {
        signal(SIGPIPE, SIG_IGN)
        if yieldToRunningInstance() {
            DispatchQueue.main.async { NSApp.terminate(nil) }
            return
        }
        DistributedNotificationCenter.default().addObserver(
            forName: Self.showWindowNotification, object: nil, queue: .main
        ) { _ in
            MainActor.assumeIsolated { Self.focusMainWindow() }
        }
        Housekeeping.purgeStaleVoiceFiles(in: Housekeeping.defaultTempDirectory)
        // Arşiv 30 günlük ömrünü uygulama açıkken de uygular (açılışta init'te bir kez, sonra günlük).
        purgeTimer = Timer.scheduledTimer(withTimeInterval: 86_400, repeats: true) { _ in
            MainActor.assumeIsolated { AppModel.store.purgeArchive() }
        }
        NSApp.setActivationPolicy(.regular)
        applyRequestedAppearanceIfSpecified()
        if !CommandLine.arguments.contains("--arkaplan") {
            NSApp.activate(ignoringOtherApps: true)
        }
        setUpCommandBar()
        trackSpokenReplies()
        // Bağlantı pencereden bağımsızdır: pencere açılmasa da arka plan süreci kurulur.
        Task { @MainActor in
            await AppModel.store.connect()
        }
    }

    @MainActor
    private func setUpCommandBar() {
        let bar = CommandBarController(store: AppModel.store)
        bar.openMainWindow = { Self.focusMainWindow() }
        commandBar = bar
        capsule = CapsuleController(store: AppModel.store, commandBar: bar)
        hotKey.onPress = { [weak self] in self?.hotKeyPressed() }
        hotKey.onRelease = { [weak self] in self?.hotKeyReleased() }
        if !hotKey.register() {
            AppModel.store.statusNotice = "⌃Space kısayolu alınamadı"
        }
    }

    @MainActor
    private func hotKeyPressed() {
        Speaker.shared.stop()
        holdDetector.press(at: holdClock.systemUptime)
        holdTimer?.invalidate()
        holdTimer = Timer.scheduledTimer(withTimeInterval: 0.05, repeats: true) { [weak self] _ in
            MainActor.assumeIsolated {
                guard let self else { return }
                if let gesture = self.holdDetector.tick(at: self.holdClock.systemUptime) {
                    self.handle(gesture)
                }
            }
        }
    }

    @MainActor
    private func hotKeyReleased() {
        holdTimer?.invalidate()
        holdTimer = nil
        handle(holdDetector.release(at: holdClock.systemUptime))
    }

    @MainActor
    private func handle(_ gesture: HotKeyGesture) {
        switch gesture {
        case .tap: commandBar?.toggle()
        case .holdBegan:
            holdTimer?.invalidate()
            holdTimer = nil
            commandBar?.show()
            do {
                try recorder.start()
            } catch {
                AppModel.store.recordingFailed(error)
            }
        case .holdEnded:
            if let url = recorder.stop() {
                Task { @MainActor in await AppModel.store.submitVoice(fileURL: url) }
            }
        }
    }

    @MainActor
    private func trackSpokenReplies() {
        let store = AppModel.store
        withObservationTracking {
            _ = store.turns.last?.status
            _ = store.turns.last?.finalResponse
        } onChange: { [weak self] in
            Task { @MainActor in
                self?.speakLatestIfNeeded()
                self?.trackSpokenReplies()
            }
        }
    }

    @MainActor
    private func speakLatestIfNeeded() {
        guard let turn = AppModel.store.turns.last else { return }
        if turn.status == .running || turn.status == .waitingApproval || turn.status == .canceling {
            seenRunning.insert(turn.id)
            return
        }
        guard seenRunning.contains(turn.id), spokenTurnID != turn.id, !turn.finalResponse.isEmpty else { return }
        spokenTurnID = turn.id
        if Speaker.isEnabled { Speaker.shared.speak(markdown: turn.finalResponse) }
    }

    @MainActor
    static func focusMainWindow() {
        NSApp.unhide(nil)
        NSApp.activate(ignoringOtherApps: true)
        if let w = NSApp.windows.first(where: { $0.title == "AlterEgo" && !($0 is NSPanel) && ($0.isVisible || $0.isMiniaturized) }) {
            if w.isMiniaturized { w.deminiaturize(nil) }
            w.makeKeyAndOrderFront(nil)
        } else {
            AppModel.openMainWindow?()
        }
    }

    /// Dock tıklaması. Uygulama açılışta penceresiz (`--arkaplan`) başladığında SwiftUI bu olaya pencere açmıyor;
    /// kapsül gibi paneller de "görünür pencere" sayılabiliyor. Bu yüzden ana pencereyi her zaman kendimiz getiririz.
    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        Self.focusMainWindow()
        return false
    }

    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        hotKey.unregister()
        Task { @MainActor in
            await AppModel.store.shutdown()
            NSApp.reply(toApplicationShouldTerminate: true)
        }
        return .terminateLater
    }

    func application(_ application: NSApplication, open urls: [URL]) {
        for url in urls where url.scheme?.lowercased() == "alterego" {
            if let comps = URLComponents(url: url, resolvingAgainstBaseURL: false),
               let metin = comps.queryItems?.first(where: { $0.name == "metin" })?.value,
               !metin.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
                if let handler = onOpenPrompt {
                    handler(metin)
                } else {
                    // --arkaplan: pencere yok. Metni sıraya al, pencereyi aç; sahne kurulunca teslim edilir.
                    pendingPrompt = metin
                }
                Self.focusMainWindow()
            }
        }
    }

    /// Pencere sahnesi kurulunca sıradaki `alterego://` metnini teslim eder.
    func deliverPendingPrompt() {
        guard let metin = pendingPrompt, let handler = onOpenPrompt else { return }
        pendingPrompt = nil
        handler(metin)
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
struct AlterEgoApp: App {
    @NSApplicationDelegateAdaptor(AppLifecycleDelegate.self) private var delegate
    private let store = AppModel.store
    @Environment(\.openWindow) private var openWindow
    @ViewState private var selectedSection: SidebarSection = .today
    @ViewState private var draftInput: String

    init() {
        let initialPrompt = Self.parseInitialPromptArgument()
        _draftInput = ViewState(initialValue: initialPrompt)
    }

    var body: some Scene {
        Window("AlterEgo", id: "main") {
            WorkspaceView(
                store: store,
                selectedSection: $selectedSection,
                draftInput: $draftInput
            )
            .frame(minWidth: 760, minHeight: 520)
            .task {
                AppModel.openMainWindow = { [openWindow] in openWindow(id: "main") }
                delegate.onOpenPrompt = { prompt in
                    // Never auto-submit external URLs; place into composer for explicit user review.
                    draftInput = prompt
                    selectedSection = .chat
                }
                delegate.deliverPendingPrompt()
            }
        }
        .defaultLaunchBehavior(CommandLine.arguments.contains("--arkaplan") ? .suppressed : .automatic)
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

                Button("Bugün") {
                    selectedSection = .today
                }
                .keyboardShortcut("1", modifiers: .command)

                Button("Sohbet") {
                    selectedSection = .chat
                }
                .keyboardShortcut("2", modifiers: .command)

                Button("Hafıza") {
                    selectedSection = .memory
                }
                .keyboardShortcut("3", modifiers: .command)

                Button("Model") {
                    selectedSection = .model
                }
                .keyboardShortcut("4", modifiers: .command)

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

                if let izleme = store.systemHealth?.monitoring {
                    Link("İzleme Panelini Aç", destination: izleme.panel)
                }
            }
        }

        MenuBarExtra {
            QuickCompanionPopover(
                store: store,
                draftInput: $draftInput,
                selectedSection: $selectedSection
            )
        }
        label: {
            MenuBarLabel()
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

/// Menü çubuğu simgesi başlangıçta kurulur; pencere hiç açılmasa da `openWindow` eylemi buradan alınır.
struct MenuBarLabel: View {
    @Environment(\.openWindow) private var openWindow

    var body: some View {
        Image(nsImage: AlterEgoMark.menuBar)
            .onAppear {
                AppModel.openMainWindow = { [openWindow] in openWindow(id: "main") }
            }
    }
}

struct QuickCompanionPopover: View {
    let store: SessionStore
    @Binding var draftInput: String
    @Binding var selectedSection: SidebarSection

    @Environment(\.openWindow) private var openWindow
    @ViewState private var quickText: String = ""
    @AppStorage(Speaker.defaultsKey) private var spokenReplies = false

    var body: some View {
        VStack(alignment: .leading, spacing: Spacing.md) {
            HStack(spacing: Spacing.sm) {
                Text("AlterEgo")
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
                    TaskOutcomeBadge(status: latest.status, durationSeconds: latest.durationSeconds, files: latest.files)
                    let preview = latest.finalResponse.isEmpty ? latest.draftText : latest.finalResponse
                    if !preview.isEmpty {
                        Text(preview)
                            .font(.callout)
                            .foregroundStyle(Color.primary)
                            .lineLimit(4)
                    }
                    if !latest.files.isEmpty { DeliveryCard(store: store, turn: latest, limit: 2) }
                    ResumeButton(store: store, turn: latest)
                }
            }

            Divider()

            Toggle("Sesli yanıt", isOn: $spokenReplies)
                .toggleStyle(.switch)
                .controlSize(.small)
                .onChange(of: spokenReplies) { _, on in
                    if !on { Speaker.shared.stop() }
                }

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
