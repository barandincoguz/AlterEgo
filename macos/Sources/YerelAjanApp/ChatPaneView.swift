import AppKit
import SwiftUI
import YerelAjanCore

struct ChatPaneView: View {
    let store: SessionStore
    @Binding var draftInput: String

    @FocusState private var isComposerFocused: Bool
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.colorSchemeContrast) private var contrast

    private let starterPrompts: [String] = [
        "Çalışma klasöründeki son dosyaları özetle",
        "Bu oturumda kayıtlı tercihlerimi kontrol et",
        "Summarize the local tools available in one short paragraph",
    ]

    var body: some View {
        ScrollViewReader { proxy in
            ScrollView {
                LazyVStack(alignment: .leading, spacing: Spacing.xl) {
                    if store.turns.isEmpty {
                        emptySessionView
                    } else {
                        ForEach(store.turns) { turn in
                            ConversationTurnView(turn: turn)
                                .id(turn.id)
                        }
                    }
                    Color.clear
                        .frame(height: Spacing.lg)
                        .id("transcript-bottom")
                }
                .frame(maxWidth: Measure.readingMaxWidth, alignment: .leading)
                .frame(maxWidth: .infinity)
                .padding(.horizontal, Spacing.xl)
                .padding(.top, Spacing.xl)
                .padding(.bottom, Spacing.md)
            }
            .onChange(of: store.turns.count) { _, _ in
                scrollToBottom(proxy)
            }
            .onChange(of: store.turns.last?.draftText.count ?? 0) { _, _ in
                scrollToBottom(proxy)
            }
            .onChange(of: store.turns.last?.finalResponse.count ?? 0) { _, _ in
                scrollToBottom(proxy)
            }
        }
        .safeAreaInset(edge: .bottom, spacing: 0) {
            composerContainer
        }
        .onAppear {
            isComposerFocused = true
        }
    }

    private func scrollToBottom(_ proxy: ScrollViewProxy) {
        if reduceMotion {
            proxy.scrollTo("transcript-bottom", anchor: .bottom)
        } else {
            withAnimation(.easeOut(duration: 0.14)) {
                proxy.scrollTo("transcript-bottom", anchor: .bottom)
            }
        }
    }

    private var emptySessionView: some View {
        VStack(alignment: .leading, spacing: Spacing.lg) {
            VStack(alignment: .leading, spacing: Spacing.sm) {
                Text("Yeni oturum")
                    .font(.title2.weight(.semibold))
                    .foregroundStyle(Color.primary)
                Text("Türkçe veya İngilizce görev yazın. Tüm kritik işlemler ve Google yazmaları açık onayınızla yürütülür.")
                    .font(.body)
                    .foregroundStyle(Color.secondary)
                    .fixedSize(horizontal: false, vertical: true)
            }

            if case .connecting = store.connectionState {
                HStack(spacing: Spacing.sm) {
                    ProgressView()
                        .controlSize(.small)
                    Text("Yerel ajan sürecine bağlanılıyor…")
                        .font(.callout)
                        .foregroundStyle(Color.secondary)
                }
                .accessibilityIdentifier("connecting-indicator")
            }

            VStack(alignment: .leading, spacing: Spacing.sm) {
                Text("Örnek istekler")
                    .font(.subheadline.weight(.medium))
                    .foregroundStyle(Color.secondary)

                ForEach(starterPrompts, id: \.self) { prompt in
                    Button {
                        draftInput = prompt
                        isComposerFocused = true
                    } label: {
                        HStack(spacing: Spacing.sm) {
                            Image(systemName: "arrow.up.left")
                                .font(.caption)
                                .foregroundStyle(Color.secondary)
                                .accessibilityHidden(true)
                            Text(prompt)
                                .font(.callout)
                                .foregroundStyle(Color.primary)
                                .multilineTextAlignment(.leading)
                            Spacer()
                        }
                        .padding(.horizontal, Spacing.md)
                        .padding(.vertical, Spacing.sm + 2)
                        .background(
                            RoundedRectangle(cornerRadius: Radius.control, style: .continuous)
                                .fill(Color(nsColor: .controlBackgroundColor))
                        )
                        .overlay(
                            RoundedRectangle(cornerRadius: Radius.control, style: .continuous)
                                .strokeBorder(
                                    Color(nsColor: .separatorColor).opacity(contrast == .increased ? 0.85 : 0.45),
                                    lineWidth: 1
                                )
                        )
                    }
                    .buttonStyle(.plain)
                    .disabled(!store.canSendMessage)
                }
            }
        }
        .padding(.top, Spacing.xxl)
        .accessibilityIdentifier("empty-session-view")
    }

    private var composerContainer: some View {
        GlassEffectContainer(spacing: Spacing.md) {
            VStack(alignment: .leading, spacing: Spacing.xs) {
                HStack(alignment: .bottom, spacing: Spacing.sm) {
                    TextField(
                        "Görev veya soru yazın…",
                        text: $draftInput,
                        axis: .vertical
                    )
                    .textFieldStyle(.plain)
                    .font(.body)
                    .lineLimit(1...6)
                    .focused($isComposerFocused)
                    .disabled(!store.canSendMessage)
                    .onSubmit {
                        submitMessage()
                    }
                    .padding(.vertical, Spacing.sm)
                    .padding(.horizontal, Spacing.xs)
                    .accessibilityIdentifier("chat-composer-input")
                    .accessibilityLabel("Mesaj giriş alanı")
                    .accessibilityHint("Göndermek için Return, yeni satır için Option veya Shift Return kullanın.")

                    if store.isBusy {
                        Button {
                            Task { await store.cancelActiveTask() }
                        } label: {
                            Label(store.isCanceling ? "Durduruluyor" : "Durdur", systemImage: "stop.fill")
                                .labelStyle(.titleAndIcon)
                        }
                        .buttonStyle(.glassProminent)
                        .tint(Color(nsColor: .systemRed))
                        .disabled(store.isCanceling)
                        .accessibilityIdentifier("composer-stop-button")
                    } else {
                        Button {
                            submitMessage()
                        } label: {
                            Label("Gönder", systemImage: "arrow.up")
                                .labelStyle(.iconOnly)
                                .frame(width: 28, height: 28)
                        }
                        .buttonStyle(.glassProminent)
                        .disabled(!canSubmitCurrentDraft)
                        .accessibilityIdentifier("composer-send-button")
                        .accessibilityLabel("Gönder")
                    }
                }
                .padding(.horizontal, Spacing.md)
                .padding(.vertical, Spacing.sm)
                .adaptiveFloatingSurface(cornerRadius: Radius.floating)

                HStack {
                    Text(composerFooterHint)
                        .font(.caption)
                        .foregroundStyle(Color.secondary)
                    Spacer()
                }
                .padding(.horizontal, Spacing.xs)
            }
            .frame(maxWidth: Measure.readingMaxWidth)
            .frame(maxWidth: .infinity)
            .padding(.horizontal, Spacing.xl)
            .padding(.top, Spacing.sm)
            .padding(.bottom, Spacing.lg)
        }
    }

    private var canSubmitCurrentDraft: Bool {
        store.canSendMessage && !draftInput.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
    }

    private var composerFooterHint: String {
        if !store.connectionState.isReady {
            return "Arka plan bağlantısı bekleniyor"
        }
        if store.pendingApproval != nil {
            return "Devam etmek için açık onay penceresini yanıtlayın"
        }
        if store.isCanceling {
            return "İptal isteği backend sürecine iletildi…"
        }
        if store.isBusy {
            return "Tek görev kuralı etkin · Durdurmak için ⌘."
        }
        return "Göndermek için Return · Yeni sohbet ⌘N"
    }

    private func submitMessage() {
        let text = draftInput.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !text.isEmpty, store.canSendMessage else { return }
        draftInput = ""
        Task {
            let sent = await store.sendMessage(text)
            if !sent {
                draftInput = text
            }
        }
    }
}

struct ConversationTurnView: View {
    let turn: ConversationTurn

    @Environment(\.colorSchemeContrast) private var contrast

    var body: some View {
        VStack(alignment: .leading, spacing: Spacing.md) {
            if !turn.userPrompt.isEmpty {
                VStack(alignment: .leading, spacing: Spacing.xs) {
                    Text("Siz")
                        .font(.caption.weight(.medium))
                        .foregroundStyle(Color.secondary)
                    Text(turn.userPrompt)
                        .font(.body)
                        .foregroundStyle(Color.primary)
                        .textSelection(.enabled)
                        .fixedSize(horizontal: false, vertical: true)
                }
                .padding(Spacing.md)
                .frame(maxWidth: .infinity, alignment: .leading)
                .background(
                    RoundedRectangle(cornerRadius: Radius.card, style: .continuous)
                        .fill(Color(nsColor: .controlBackgroundColor))
                )
                .overlay(
                    RoundedRectangle(cornerRadius: Radius.card, style: .continuous)
                        .strokeBorder(
                            Color(nsColor: .separatorColor).opacity(contrast == .increased ? 0.85 : 0.35),
                            lineWidth: 1
                        )
                )
            }

            VStack(alignment: .leading, spacing: Spacing.sm) {
                HStack(spacing: Spacing.sm) {
                    Text("Yerel Ajan")
                        .font(.caption.weight(.medium))
                        .foregroundStyle(Color.secondary)
                    TaskOutcomeBadge(status: turn.status, durationSeconds: turn.durationSeconds)
                    if let step = turn.currentStepNumber, !turn.status.isTerminal {
                        Text("Adım \(step)")
                            .font(.caption.monospacedDigit())
                            .foregroundStyle(Color.secondary)
                    }
                    Spacer()
                }

                if !turn.toolSteps.isEmpty {
                    VStack(alignment: .leading, spacing: Spacing.xs) {
                        ForEach(turn.toolSteps) { step in
                            ToolStepRowView(step: step)
                        }
                    }
                    .padding(.vertical, Spacing.xs)
                }

                if !turn.status.isTerminal && !turn.draftText.isEmpty {
                    VStack(alignment: .leading, spacing: Spacing.xs) {
                        Text("Taslak akışı\(turn.draftStep.map { " · adım \($0)" } ?? "")")
                            .font(.caption)
                            .foregroundStyle(Color.secondary)
                        Text(turn.draftText)
                            .font(.body)
                            .foregroundStyle(Color.primary.opacity(0.88))
                            .textSelection(.enabled)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    .padding(Spacing.md)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .background(
                        RoundedRectangle(cornerRadius: Radius.control, style: .continuous)
                            .fill(Color(nsColor: .textBackgroundColor))
                    )
                    .overlay(
                        RoundedRectangle(cornerRadius: Radius.control, style: .continuous)
                            .strokeBorder(Color(nsColor: .separatorColor).opacity(0.5), lineWidth: 1)
                    )
                    .accessibilityIdentifier("draft-stream-block")
                }

                if !turn.finalResponse.isEmpty {
                    Text(turn.finalResponse)
                        .font(.body)
                        .foregroundStyle(Color.primary)
                        .textSelection(.enabled)
                        .fixedSize(horizontal: false, vertical: true)
                        .accessibilityIdentifier("final-response-text")
                } else if turn.status == .running && turn.draftText.isEmpty && turn.toolSteps.isEmpty {
                    Text("Yanıt bekleniyor…")
                        .font(.callout)
                        .foregroundStyle(Color.secondary)
                }

                if turn.status == .unverified || turn.status == .ambiguous {
                    HStack(spacing: Spacing.xs + 2) {
                        Image(systemName: "info.circle")
                            .font(.caption)
                            .foregroundStyle(Color(nsColor: .systemOrange))
                            .accessibilityHidden(true)
                        Text("Sonuç bağımsız olarak doğrulanamadı. Yeniden denemeden önce hedef dosya veya hesabı kontrol edin.")
                            .font(.caption)
                            .foregroundStyle(Color.secondary)
                    }
                    .padding(.top, Spacing.xs)
                }
            }
            .padding(.horizontal, Spacing.xs)

            Divider()
                .opacity(0.6)
        }
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("conversation-turn-\(turn.requestID)")
    }
}

struct ToolStepRowView: View {
    let step: ToolStepItem

    var body: some View {
        HStack(spacing: Spacing.sm) {
            if step.state == .running {
                ProgressView()
                    .controlSize(.mini)
                    .accessibilityHidden(true)
            } else {
                Image(systemName: step.state.symbolName)
                    .font(.caption)
                    .foregroundStyle(iconColor)
                    .accessibilityHidden(true)
            }

            Text(step.name)
                .font(.system(.callout, design: .monospaced))
                .foregroundStyle(Color.primary)

            if let targetApp = step.targetApp {
                Text(step.readOnly ? "\(targetApp) (okuma)" : targetApp)
                    .font(.caption)
                    .foregroundStyle(Color.secondary)
            }

            Spacer()

            Text(step.state.labelTR)
                .font(.caption)
                .foregroundStyle(Color.secondary)

            if let dur = step.durationSeconds {
                Text(String(format: "%.1f sn", dur))
                    .font(.caption.monospacedDigit())
                    .foregroundStyle(Color.secondary)
            }
        }
        .padding(.horizontal, Spacing.sm + 2)
        .padding(.vertical, Spacing.xs + 2)
        .background(
            RoundedRectangle(cornerRadius: Radius.control, style: .continuous)
                .fill(Color(nsColor: .controlBackgroundColor).opacity(0.65))
        )
        .accessibilityElement(children: .combine)
        .accessibilityLabel("Araç \(step.name), durum \(step.state.labelTR)")
    }

    private var iconColor: Color {
        switch step.state {
        case .running: return Color.accentColor
        case .verified, .completed: return Color(nsColor: .systemGreen)
        case .unverified: return Color(nsColor: .systemOrange)
        case .failed: return Color(nsColor: .systemRed)
        }
    }
}
