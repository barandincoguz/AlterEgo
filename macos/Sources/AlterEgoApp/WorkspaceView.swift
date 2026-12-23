import AppKit
import SwiftUI
import AlterEgoCore

struct WorkspaceView: View {
    let store: SessionStore
    @Binding var selectedSection: SidebarSection
    @Binding var draftInput: String

    @State private var confirmClearHistory = false
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.colorSchemeContrast) private var contrast

    var body: some View {
        NavigationSplitView {
            sidebarContent
                .navigationSplitViewColumnWidth(min: 200, ideal: 224, max: 260)
        } detail: {
            detailContent
                .background(Color(nsColor: .windowBackgroundColor))
                .safeAreaInset(edge: .top, spacing: 0) {
                    topStatusOverlays
                }
        }
        .task {
            // Durum yenileme yalnız pencere görünürken döner; pencere kapanınca görev iptal olur.
            while !Task.isCancelled {
                try? await Task.sleep(for: .seconds(30))
                if Task.isCancelled { break }
                await store.refreshSystemStatus()
            }
        }
        .toolbar {
            ToolbarItem(placement: .primaryAction) {
                Button {
                    selectedSection = .chat
                    Task { await store.startNewSession() }
                } label: {
                    Label("Yeni Sohbet", systemImage: "square.and.pencil")
                }
                .disabled(!store.connectionState.isReady)
                .help("Yeni oturum başlat (⌘N)")
                .accessibilityIdentifier("toolbar-new-chat-button")
            }

            if store.isBusy {
                ToolbarItem(placement: .automatic) {
                    Button {
                        Task { await store.cancelActiveTask() }
                    } label: {
                        Label(store.isCanceling ? "Durduruluyor" : "Durdur", systemImage: "stop.fill")
                    }
                    .disabled(store.isCanceling)
                    .help("Çalışan görevi durdur (⌘.)")
                    .accessibilityIdentifier("toolbar-stop-button")
                }
            }
        }
        .confirmationDialog("Sohbet geçmişi silinsin mi?", isPresented: $confirmClearHistory) {
            Button("Geçmişi temizle", role: .destructive) { store.clearHistory() }
            Button("Vazgeç", role: .cancel) {}
        } message: {
            Text("Kayıtlı tüm sohbetler bu Mac'ten silinir. Hafıza etkilenmez.")
        }
        .sheet(item: Binding(
            get: { AppModel.surface.approvalSurface == .sheet ? store.pendingApproval : nil },
            set: { _ in /* Dismissed strictly via explicit Vazgeç / Onayla actions */ }
        )) { approval in
            ApprovalSheetView(approval: approval) { kabul in
                Task {
                    _ = await store.respondToApproval(soru: approval.soru, kabul: kabul)
                }
            }
            .interactiveDismissDisabled(true)
        }
    }

    private var sidebarContent: some View {
        VStack(alignment: .leading, spacing: 0) {
            List(selection: Binding(
                get: { Optional(selectedSection) },
                set: { if let v = $0 { selectedSection = v } }
            )) {
                Section("Çalışma Alanı") {
                    NavigationLink(value: SidebarSection.today) {
                        Label(SidebarSection.today.titleTR, systemImage: SidebarSection.today.symbolName)
                    }
                    .accessibilityIdentifier("sidebar-today")

                    NavigationLink(value: SidebarSection.chat) {
                        Label(SidebarSection.chat.titleTR, systemImage: SidebarSection.chat.symbolName)
                    }
                    .accessibilityIdentifier("sidebar-chat")

                    NavigationLink(value: SidebarSection.memory) {
                        Label(SidebarSection.memory.titleTR, systemImage: SidebarSection.memory.symbolName)
                    }
                    .accessibilityIdentifier("sidebar-memory")

                    NavigationLink(value: SidebarSection.model) {
                        Label(SidebarSection.model.titleTR, systemImage: SidebarSection.model.symbolName)
                    }
                    .accessibilityIdentifier("sidebar-model")
                }

                Section("Sohbetler") {
                    if store.conversations.isEmpty {
                        Text("Kayıtlı sohbet yok")
                            .font(.caption)
                            .foregroundStyle(Color.secondary)
                    }
                    ForEach(store.conversations) { conv in
                        Button {
                            selectedSection = .chat
                            Task { await store.openConversation(id: conv.id) }
                        } label: {
                            VStack(alignment: .leading, spacing: 2) {
                                Text(conv.title)
                                    .font(.callout)
                                    .lineLimit(1)
                                    .fontWeight(conv.id == store.currentConversationID ? .semibold : .regular)
                                Text(conv.updatedAt.formatted(.relative(presentation: .named)))
                                    .font(.caption2)
                                    .foregroundStyle(Color.secondary)
                            }
                            .frame(maxWidth: .infinity, alignment: .leading)
                            .contentShape(Rectangle())
                        }
                        .buttonStyle(.plain)
                        .disabled(store.isBusy)
                        .accessibilityIdentifier("sidebar-conversation-\(conv.id.uuidString.lowercased())")
                    }
                    if !store.conversations.isEmpty {
                        Button("Geçmişi temizle", role: .destructive) {
                            confirmClearHistory = true
                        }
                        .buttonStyle(.borderless)
                        .font(.caption)
                        .accessibilityIdentifier("sidebar-clear-history")
                    }
                }
            }
            .listStyle(.sidebar)

            Divider()

            systemStatusFooter
                .padding(Spacing.md)
        }
    }

    private var systemStatusFooter: some View {
        VStack(alignment: .leading, spacing: Spacing.sm) {
            HStack(spacing: Spacing.xs + 2) {
                connectionSymbol
                Text(connectionLabel)
                    .font(.callout.weight(.medium))
                    .foregroundStyle(Color.primary)
                Spacer()
                if case .disconnected = store.connectionState {
                    Button("Bağlan") {
                        Task { await store.reconnect() }
                    }
                    .buttonStyle(.borderless)
                    .font(.caption.weight(.medium))
                    .accessibilityIdentifier("sidebar-reconnect-button")
                }
            }

            if store.connectionState.isReady, store.modelState != .hazir {
                HStack(spacing: Spacing.xs + 2) {
                    if store.modelState == .baslatiliyor {
                        ProgressView().controlSize(.small)
                        Text("Model başlatılıyor…")
                            .font(.callout)
                    } else {
                        Image(systemName: "exclamationmark.circle")
                            .foregroundStyle(Color(nsColor: .systemOrange))
                        Text("Model kapalı")
                            .font(.callout)
                        Spacer()
                        Button("Başlat") {
                            Task { await store.startModel() }
                        }
                        .buttonStyle(.borderedProminent)
                        .controlSize(.small)
                        .accessibilityIdentifier("sidebar-model-start-button")
                    }
                }
            }

            if let health = store.systemHealth {
                VStack(alignment: .leading, spacing: Spacing.xs) {
                    Button {
                        selectedSection = .model
                    } label: {
                        statusRow(label: "Model", value: health.modelLabel, ok: health.modelOK)
                            .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                    .help("Modeli değiştir (⌘4)")
                    .accessibilityIdentifier("sidebar-model-link")
                    let izinEksik = !(health.permissions?.missing.isEmpty ?? true)
                    statusRow(label: "Freefall", value: !health.freefall ? "Derlenmemiş" : izinEksik ? "İzin gerekli" : "Hazır",
                              ok: health.freefall && !izinEksik)
                    statusRow(label: "Google", value: health.google.labelTR, ok: health.google != .kapali)
                    if let izleme = health.monitoring {
                        Link(destination: izleme.panel) {
                            statusRow(label: "İzleme", value: "Paneli aç", ok: true)
                        }
                        .buttonStyle(.plain)
                        .help("Hatalar, süreler ve token kullanımı (tarayıcıda açılır)")
                        .accessibilityIdentifier("sidebar-monitoring-link")
                    }
                }
            }

            if store.isPrivateSession {
                Label("Özel oturum · yalnız bellekte", systemImage: "lock")
                    .font(.caption)
                    .foregroundStyle(Color.secondary)
                    .padding(.top, Spacing.xs)
                    .accessibilityIdentifier("private-session-badge")
            }
        }
        .accessibilityElement(children: .contain)
        .accessibilityLabel("Sistem bağlantısı")
    }

    private func statusRow(label: String, value: String, ok: Bool) -> some View {
        HStack(spacing: Spacing.xs) {
            Image(systemName: ok ? "checkmark.circle" : "minus.circle")
                .font(.caption2)
                .foregroundStyle(ok ? Color(nsColor: .systemGreen) : Color.secondary)
                .accessibilityHidden(true)
            Text(label)
                .font(.caption)
                .foregroundStyle(Color.secondary)
            Spacer(minLength: Spacing.xs)
            Text(value)
                .font(.caption)
                .foregroundStyle(Color.primary)
                .lineLimit(1)
                .truncationMode(.middle)
        }
        .accessibilityElement(children: .combine)
        .accessibilityLabel("\(label): \(value)")
    }

    @ViewBuilder
    private var connectionSymbol: some View {
        switch store.connectionState {
        case .connecting:
            ProgressView()
                .controlSize(.mini)
                .accessibilityHidden(true)
        case .ready:
            Image(systemName: "checkmark.circle.fill")
                .font(.callout)
                .foregroundStyle(Color(nsColor: .systemGreen))
                .accessibilityHidden(true)
        case .disconnected:
            Image(systemName: "exclamationmark.triangle.fill")
                .font(.callout)
                .foregroundStyle(Color(nsColor: .systemRed))
                .accessibilityHidden(true)
        }
    }

    private var connectionLabel: String {
        switch store.connectionState {
        case .connecting: return "Bağlanıyor…"
        case .ready: return "Bağlı"
        case .disconnected: return "Bağlantı kesildi"
        }
    }

    @ViewBuilder
    private var detailContent: some View {
        switch selectedSection {
        case .today:
            TodayView(store: store, draftInput: $draftInput, selectedSection: $selectedSection)
        case .chat:
            ChatPaneView(store: store, draftInput: $draftInput)
        case .memory:
            MemoryPaneView(store: store)
        case .model:
            ModelSettingsView(store: store)
        }
    }

    @ViewBuilder
    private var topStatusOverlays: some View {
        VStack(spacing: Spacing.sm) {
            if case .disconnected(let reason) = store.connectionState {
                HStack(spacing: Spacing.md) {
                    Image(systemName: "exclamationmark.triangle.fill")
                        .foregroundStyle(Color(nsColor: .systemRed))
                        .accessibilityHidden(true)
                    Text(reason)
                        .font(.callout)
                        .foregroundStyle(Color.primary)
                        .fixedSize(horizontal: false, vertical: true)
                    Spacer()
                    Button("Yeniden Bağlan") {
                        Task { await store.reconnect() }
                    }
                    .buttonStyle(.borderedProminent)
                    .controlSize(.small)
                    .accessibilityIdentifier("reconnect-button")
                }
                .padding(.horizontal, Spacing.lg)
                .padding(.vertical, Spacing.md)
                .background(Color(nsColor: .systemRed).opacity(contrast == .increased ? 0.22 : 0.10))
                .overlay(alignment: .bottom) {
                    Divider()
                }
                .accessibilityIdentifier("disconnected-banner")
            }

            if let missing = store.systemHealth?.permissions?.missing, !missing.isEmpty {
                PermissionCard(store: store, missing: missing)
            }

            if store.freefallState != .idle {
                GlassEffectContainer(spacing: Spacing.md) {
                    freefallBanner
                }
                .padding(.horizontal, Spacing.lg)
                .padding(.top, Spacing.sm)
                .subtleMotion(store.freefallState, reduceMotion: reduceMotion)
            }

            if let notice = store.statusNotice {
                HStack(spacing: Spacing.sm) {
                    Image(systemName: "info.circle")
                        .foregroundStyle(Color.secondary)
                        .accessibilityHidden(true)
                    Text(notice)
                        .font(.callout)
                        .foregroundStyle(Color.primary)
                    Spacer()
                    Button("Kapat") {
                        store.statusNotice = nil
                    }
                    .buttonStyle(.borderless)
                    .font(.caption)
                }
                .padding(.horizontal, Spacing.lg)
                .padding(.vertical, Spacing.sm)
                .background(Color(nsColor: .controlBackgroundColor))
                .overlay(alignment: .bottom) {
                    Divider()
                }
                .accessibilityIdentifier("status-notice-banner")
            }
        }
    }

    @ViewBuilder
    private var freefallBanner: some View {
        switch store.freefallState {
        case .idle:
            EmptyView()

        case .active(let app, let readOnly, let driveMode):
            HStack(spacing: Spacing.md) {
                Image(systemName: "display")
                    .font(.headline)
                    .foregroundStyle(Color(nsColor: .systemOrange))
                    .accessibilityHidden(true)

                VStack(alignment: .leading, spacing: 2) {
                    let target = app.map { " · \($0)" } ?? ""
                    let modeText = readOnly ? "Salt okunur gözlem" : (driveMode ? "Sürüş modu" : "Arka plan modu")
                    Text("Ekran kontrolü etkin\(target) (\(modeText))")
                        .font(.callout.weight(.semibold))
                        .foregroundStyle(Color.primary)
                    Text("Fare veya klavyeye dokunursanız kontrol size geçer. Çift Esc her şeyi durdurur.")
                        .font(.caption)
                        .foregroundStyle(Color.secondary)
                }

                Spacer()

                Button {
                    Task { await store.cancelActiveTask() }
                } label: {
                    Label(store.isCanceling ? "Durduruluyor…" : "Durdur", systemImage: "stop.fill")
                }
                .buttonStyle(.glassProminent)
                .tint(Color(nsColor: .systemOrange))
                .disabled(store.isCanceling)
                .accessibilityIdentifier("freefall-stop-button")
            }
            .padding(.horizontal, Spacing.lg)
            .padding(.vertical, Spacing.md)
            .adaptiveFloatingSurface(cornerRadius: Radius.card, tint: Color.orange.opacity(0.16))
            .accessibilityIdentifier("freefall-active-banner")
            .accessibilityElement(children: .contain)

        case .userTookControl:
            HStack(spacing: Spacing.md) {
                Image(systemName: "hand.raised.fill")
                    .font(.headline)
                    .foregroundStyle(Color(nsColor: .systemOrange))
                    .accessibilityHidden(true)

                VStack(alignment: .leading, spacing: 2) {
                    Text("Kontrol kullanıcıya geçti")
                        .font(.callout.weight(.semibold))
                        .foregroundStyle(Color.primary)
                    Text("Ekran işlemi durduruldu. Devam etmek isterseniz yeni bir talimat verebilirsiniz.")
                        .font(.caption)
                        .foregroundStyle(Color.secondary)
                }

                Spacer()

                Button("Tamam") {
                    store.freefallState = .idle
                }
                .buttonStyle(.glass)
                #if os(macOS)
                .tint(.clear)
                #endif
                .accessibilityIdentifier("freefall-handoff-dismiss")
            }
            .padding(.horizontal, Spacing.lg)
            .padding(.vertical, Spacing.md)
            .adaptiveFloatingSurface(cornerRadius: Radius.card, tint: Color.orange.opacity(0.14))
            .accessibilityIdentifier("freefall-user-control-banner")
        }
    }
}
