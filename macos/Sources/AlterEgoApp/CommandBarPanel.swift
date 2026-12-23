import AppKit
import Observation
import SwiftUI
import AlterEgoCore

final class CommandBarPanel: NSPanel {
    var onResign: (() -> Void)?

    override var canBecomeKey: Bool { true }
    override var canBecomeMain: Bool { false }

    override func resignKey() {
        super.resignKey()
        onResign?()
    }

    override func cancelOperation(_ sender: Any?) {
        onResign?()
    }
}

/// Panel anahtar pencere olunca artan sayaç; SwiftUI alanı buna bakıp odağı alır.
@MainActor
@Observable
final class CommandBarFocus {
    var tick = 0
}

@MainActor
final class CommandBarController {
    private let store: SessionStore
    private var panel: CommandBarPanel?
    private let panelWidth: CGFloat = 640
    private let focus = CommandBarFocus()
    private var keyObserver: NSObjectProtocol?

    var openMainWindow: () -> Void = {}
    var onVisibilityChange: () -> Void = {}

    init(store: SessionStore) {
        self.store = store
        // Panel açılışta (gizli) kurulur: görünüm ilk ⌃Space'ten önce hazır olur.
        let panel = makePanel()
        self.panel = panel
        keyObserver = NotificationCenter.default.addObserver(
            forName: NSWindow.didBecomeKeyNotification, object: panel, queue: .main
        ) { [weak self] _ in
            MainActor.assumeIsolated {
                self?.focus.tick += 1
                // SwiftUI alanı anahtar olma sonrası bir tur geç hazır olabilir.
                Task { @MainActor in
                    try? await Task.sleep(for: .milliseconds(120))
                    self?.focus.tick += 1
                }
            }
        }
    }

    var isVisible: Bool { panel?.isVisible ?? false }

    func toggle() {
        isVisible ? hide() : show()
    }

    func show() {
        let panel = self.panel ?? makePanel()
        self.panel = panel
        // Çubuk etkinleştirici değildir; ⌃Space uygulamayı öne alır ki ilk yazı alana düşsün.
        NSApp.activate(ignoringOtherApps: true)
        Task { await store.refreshSystemStatus() }
        let screen = NSScreen.screens.first(where: { NSMouseInRect(NSEvent.mouseLocation, $0.frame, false) }) ?? NSScreen.main
        if let vf = screen?.visibleFrame {
            let size = panel.frame.size
            panel.setFrameOrigin(NSPoint(
                x: vf.midX - size.width / 2,
                y: vf.maxY - vf.height / 3 - size.height / 2 + 40
            ))
        }
        panel.makeKeyAndOrderFront(nil)
        focus.tick += 1
        NotificationCenter.default.post(name: .commandBarDidShow, object: nil)
        NotificationCenter.default.post(name: .approvalSurfaceDidShow, object: nil)
        onVisibilityChange()
    }

    func hide() {
        panel?.orderOut(nil)
        onVisibilityChange()
    }

    private func makePanel() -> CommandBarPanel {
        let view = CommandBarView(
            store: store,
            focus: focus,
            onOpenMainWindow: { [weak self] in
                self?.hide()
                self?.openMainWindow()
            },
            onClose: { [weak self] in self?.hide() }
        )
        let host = NSHostingController(rootView: view)
        host.sizingOptions = [.preferredContentSize]
        let panel = CommandBarPanel(
            contentRect: NSRect(x: 0, y: 0, width: panelWidth, height: 120),
            styleMask: [.borderless],
            backing: .buffered,
            defer: false
        )
        panel.contentViewController = host
        panel.isOpaque = false
        panel.backgroundColor = .clear
        panel.hasShadow = true
        panel.level = .floating
        panel.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary]
        panel.isReleasedWhenClosed = false
        panel.hidesOnDeactivate = false
        panel.onResign = { [weak self] in self?.hide() }
        panel.setContentSize(NSSize(width: panelWidth, height: 120))
        return panel
    }
}

extension Notification.Name {
    static let commandBarDidShow = Notification.Name("tr.alterego.commandBarDidShow")
    /// Onay kartını barındıran panel görünür olduğunda gönderilir; kartın 1 sn silahlanması baştan sayılır.
    static let approvalSurfaceDidShow = Notification.Name("tr.alterego.approvalSurfaceDidShow")
}

struct CommandBarView: View {
    let store: SessionStore
    let focus: CommandBarFocus
    let onOpenMainWindow: () -> Void
    let onClose: () -> Void

    @ViewState private var input = ""
    @FocusState private var focused: Bool
    private let meter = VoiceMeter.shared

    var body: some View {
        VStack(alignment: .leading, spacing: Spacing.md) {
            if meter.isRecording {
                HStack(spacing: 3) {
                    Image(systemName: "mic.fill").foregroundStyle(Color(nsColor: .systemRed))
                    ForEach(Array(meter.levels.enumerated()), id: \.offset) { _, level in
                        Capsule()
                            .fill(Color.accentColor)
                            .frame(width: 4, height: 4 + CGFloat(level) * 24)
                    }
                    Spacer()
                    Text("Dinleniyor…").font(.caption).foregroundStyle(Color.secondary)
                }
                .frame(height: 32)
                .accessibilityLabel("Ses kaydı sürüyor")
            }
            HStack(spacing: Spacing.sm) {
                Image(systemName: "sparkle")
                    .foregroundStyle(Color.secondary)
                TextField("AlterEgo'ya sorun…", text: $input)
                    .textFieldStyle(.plain)
                    .font(.title3)
                    .focused($focused)
                    .onSubmit(submit)
                    .accessibilityLabel("Komut çubuğu girişi")
                if store.isBusy {
                    Button("Durdur") { Task { await store.cancelActiveTask() } }
                        .controlSize(.small)
                }
            }

            readinessLine

            if let notice = store.statusNotice {
                Text(notice)
                    .font(.caption)
                    .foregroundStyle(Color(nsColor: .systemOrange))
                    .accessibilityIdentifier("command-bar-notice")
            }

            if let approval = store.pendingApproval {
                Divider()
                ApprovalCard(approval: approval, onDecision: { kabul in
                    Task { _ = await store.respondToApproval(soru: approval.soru, kabul: kabul) }
                }, maxDetailHeight: 160)
                .id(approval.soru)
            } else if let turn = store.turns.last {
                Divider()
                VStack(alignment: .leading, spacing: Spacing.sm) {
                    ForEach(turn.toolSteps) { step in
                        ToolStepRowView(step: step)
                    }
                    let body = turn.finalResponse.isEmpty ? turn.draftText : turn.finalResponse
                    if !body.isEmpty {
                        ScrollView {
                            MarkdownText(text: body, font: .callout)
                        }
                        .frame(maxHeight: 8 * 18)
                        .fixedSize(horizontal: false, vertical: true)
                    } else if turn.status == .running {
                        Text(turn.activity ?? "Yanıt bekleniyor…")
                            .font(.callout)
                            .foregroundStyle(Color.secondary)
                    }
                    if !turn.files.isEmpty { DeliveryCard(store: store, turn: turn, limit: 3) }
                    ResumeButton(store: store, turn: turn)
                }
            }

            HStack {
                Spacer()
                Button(action: onOpenMainWindow) {
                    Text("Pencerede aç ⌘O")
                        .font(.caption)
                }
                .buttonStyle(.borderless)
                .keyboardShortcut("o", modifiers: .command)
            }
        }
        .padding(Spacing.lg)
        .frame(width: 640)
        .background(
            RoundedRectangle(cornerRadius: Radius.floating, style: .continuous)
                .fill(Color(nsColor: .windowBackgroundColor))
        )
        .overlay(
            RoundedRectangle(cornerRadius: Radius.floating, style: .continuous)
                .strokeBorder(Color(nsColor: .separatorColor).opacity(0.6), lineWidth: 1)
        )
        .onExitCommand(perform: onClose)
        .onAppear { focused = true; takeDraft() }
        .onChange(of: store.voiceDraft) { _, _ in takeDraft() }
        .onChange(of: focus.tick) { _, _ in focused = true }
        .onChange(of: store.modelState) { _, durum in
            if durum == .hazir { store.statusNotice = nil }
        }
        .onReceive(NotificationCenter.default.publisher(for: .commandBarDidShow)) { _ in
            focused = true
        }
    }

    @ViewBuilder
    private var readinessLine: some View {
        if case .disconnected = store.connectionState {
            HStack(spacing: Spacing.sm) {
                Text("Arka plan bağlantısı yok")
                Button("Yeniden bağlan") { Task { await store.reconnect() } }
                    .controlSize(.small)
            }
            .font(.caption)
            .foregroundStyle(Color(nsColor: .systemOrange))
        } else if case .connecting = store.connectionState {
            Text("Bağlanıyor…").font(.caption).foregroundStyle(Color.secondary)
        } else if store.modelState == .baslatiliyor {
            HStack(spacing: Spacing.sm) {
                ProgressView().controlSize(.small)
                Text("Model başlatılıyor…")
            }
            .font(.caption)
            .foregroundStyle(Color.secondary)
            .accessibilityIdentifier("command-bar-model-status")
        } else if store.modelState == .kapali {
            HStack(spacing: Spacing.sm) {
                Text("Model kapalı")
                Button("Başlat") { Task { await store.startModel() } }
                    .controlSize(.small)
                    .accessibilityIdentifier("command-bar-model-start")
            }
            .font(.caption)
            .foregroundStyle(Color(nsColor: .systemOrange))
            .accessibilityIdentifier("command-bar-model-status")
        }
    }

    private func takeDraft() {
        if let draft = store.voiceDraft {
            input = draft
            store.voiceDraft = nil
        }
    }

    private func submit() {
        let text = input.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !text.isEmpty else { return }
        guard store.canSendMessage else {
            store.statusNotice = refusalNotice  // Girdi sessizce yutulmaz; metin kutuda kalır.
            return
        }
        input = ""
        Task {
            if await !store.sendMessage(text) { input = text }
        }
    }

    private var refusalNotice: String {
        if !store.connectionState.isReady { return "Arka plan bağlantısı hazır değil." }
        if store.modelState == .baslatiliyor { return "Model başlatılıyor; hazır olunca tekrar Enter'a basın." }
        if store.modelState == .kapali { return "Model kapalı; Başlat'a basın." }
        if store.pendingApproval != nil { return "Önce bekleyen onayı yanıtlayın." }
        return "Görev sürüyor; bitmesini bekleyin ya da Durdur'a basın."
    }
}
