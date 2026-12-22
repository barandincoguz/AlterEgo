import AppKit
import SwiftUI
@preconcurrency import UserNotifications
import YerelAjanCore

final class CapsulePanel: NSPanel {
    override var canBecomeKey: Bool { true }
    override var canBecomeMain: Bool { false }
}

/// Görev sürerken ve ana pencere ya da komut çubuğu önde değilken sağ üstte duran kapsül.
@MainActor
final class CapsuleController: NSObject, UNUserNotificationCenterDelegate {
    private let store: SessionStore
    private let commandBar: CommandBarController
    private var panel: CapsulePanel?
    private var host: NSHostingController<CapsuleView>?
    private var mode: CapsuleMode = .hidden
    private var lastApprovalSoru: String?

    init(store: SessionStore, commandBar: CommandBarController) {
        self.store = store
        self.commandBar = commandBar
        super.init()
        UNUserNotificationCenter.current().delegate = self
        let nc = NotificationCenter.default
        for name in [NSWindow.didBecomeKeyNotification, NSWindow.didResignKeyNotification,
                     NSApplication.didBecomeActiveNotification, NSApplication.didResignActiveNotification] {
            nc.addObserver(forName: name, object: nil, queue: .main) { [weak self] _ in
                MainActor.assumeIsolated { self?.refresh() }
            }
        }
        commandBar.onVisibilityChange = { [weak self] in self?.refresh() }
        track()
        refresh()
    }

    private func track() {
        withObservationTracking {
            _ = store.isBusy
            _ = store.pendingApproval
            _ = store.turns.last?.toolSteps
        } onChange: { [weak self] in
            Task { @MainActor in
                self?.refresh()
                self?.track()
            }
        }
    }

    private var mainWindowKey: Bool {
        guard let key = NSApp.keyWindow else { return false }
        let ana = key.sheetParent ?? key
        return ana.title == "Yerel Ajan"
    }

    private func refresh() {
        let yeni = CapsuleLogic.mode(
            isBusy: store.isBusy,
            hasApproval: store.pendingApproval != nil,
            mainWindowKey: mainWindowKey,
            commandBarVisible: commandBar.isVisible
        )
        notifyIfNeeded()
        guard yeni != mode || panel == nil else { return }
        mode = yeni
        switch yeni {
        case .hidden:
            panel?.orderOut(nil)
        case .compact, .approval:
            let panel = self.panel ?? makePanel()
            self.panel = panel
            panel.setContentSize(yeni == .approval ? NSSize(width: 420, height: 320) : NSSize(width: 360, height: 44))
            position(panel)
            panel.orderFrontRegardless()
        }
    }

    private func position(_ panel: CapsulePanel) {
        guard let screen = NSScreen.main ?? NSScreen.screens.first else { return }
        let vf = screen.visibleFrame
        let size = panel.frame.size
        panel.setFrameOrigin(NSPoint(x: vf.maxX - size.width - 12, y: vf.maxY - size.height - 8))
    }

    private func makePanel() -> CapsulePanel {
        let view = CapsuleView(store: store) { [weak self] kabul, soru in
            Task { @MainActor in _ = await self?.store.respondToApproval(soru: soru, kabul: kabul) }
        }
        let host = NSHostingController(rootView: view)
        self.host = host
        let panel = CapsulePanel(
            contentRect: NSRect(x: 0, y: 0, width: 360, height: 44),
            styleMask: [.borderless, .nonactivatingPanel],
            backing: .buffered,
            defer: false
        )
        panel.contentViewController = host
        panel.isOpaque = false
        panel.backgroundColor = .clear
        panel.hasShadow = true
        panel.level = .statusBar
        panel.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary, .stationary]
        panel.isReleasedWhenClosed = false
        panel.hidesOnDeactivate = false
        return panel
    }

    // MARK: - Bildirim

    private func notifyIfNeeded() {
        let soru = store.pendingApproval?.soru
        guard soru != lastApprovalSoru else { return }
        lastApprovalSoru = soru
        guard let approval = store.pendingApproval else { return }
        guard !NSApp.isActive else { return }
        let content = UNMutableNotificationContent()
        content.title = "Onay bekleniyor: \(approval.baslik)"
        content.sound = .default
        let request = UNNotificationRequest(identifier: "onay-\(approval.soru)", content: content, trigger: nil)
        let center = UNUserNotificationCenter.current()
        // İzin ilk onayda istenir; verilmediyse bildirim atlanır.
        center.requestAuthorization(options: [.alert, .sound]) { granted, _ in
            guard granted else { return }
            center.add(request) { _ in }
        }
    }

    nonisolated func userNotificationCenter(
        _ center: UNUserNotificationCenter,
        didReceive response: UNNotificationResponse,
        withCompletionHandler completionHandler: @escaping () -> Void
    ) {
        Task { @MainActor in self.panel?.orderFrontRegardless() }
        completionHandler()
    }
}

struct CapsuleView: View {
    let store: SessionStore
    let onDecision: (Bool, String) -> Void

    var body: some View {
        Group {
            if let approval = store.pendingApproval {
                ApprovalCard(approval: approval, onDecision: { onDecision($0, approval.soru) }, maxDetailHeight: 140)
                    .id(approval.soru)
                    .padding(Spacing.lg)
                    .frame(width: 420, height: 320, alignment: .top)
            } else {
                HStack(spacing: Spacing.sm) {
                    ProgressView().controlSize(.small)
                    Text(stepText)
                        .font(.callout)
                        .lineLimit(1)
                        .truncationMode(.tail)
                    Spacer(minLength: Spacing.sm)
                    Button("Durdur") { Task { await store.cancelActiveTask() } }
                        .controlSize(.small)
                        .disabled(store.isCanceling)
                        .accessibilityIdentifier("capsule-stop-button")
                }
                .padding(.horizontal, Spacing.md)
                .frame(width: 360, height: 44)
            }
        }
        .background(
            RoundedRectangle(cornerRadius: Radius.floating, style: .continuous)
                .fill(Color(nsColor: .windowBackgroundColor))
        )
        .overlay(
            RoundedRectangle(cornerRadius: Radius.floating, style: .continuous)
                .strokeBorder(Color(nsColor: .separatorColor).opacity(0.6), lineWidth: 1)
        )
    }

    private var stepText: String {
        guard let turn = store.turns.last, let step = turn.toolSteps.last else { return "Çalışıyor…" }
        let hedef = step.targetApp.map { " · \($0)" } ?? ""
        return "\(step.name)\(hedef) · adım \(turn.toolSteps.count)"
    }
}
