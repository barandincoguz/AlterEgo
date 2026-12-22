import SwiftUI
import YerelAjanCore

struct TodayView: View {
    let store: SessionStore
    @Binding var draftInput: String
    @Binding var selectedSection: SidebarSection

    static let summaryPrompt = "Bugünkü takvimimi, önemli maillerimi ve hatırlatıcılarımı kısaca özetle."

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: Spacing.lg) {
                header
                if store.todayFailed {
                    note("Bugün özeti alınamadı. Birazdan yeniden denenecek.")
                }
                calendarCard
                mailCard
                reminderCard
            }
            .padding(Spacing.xl)
            .frame(maxWidth: 720, alignment: .leading)
            .frame(maxWidth: .infinity)
        }
        .accessibilityIdentifier("today-view")
        // Yalnızca görünürken: açılışta ve 10 dakikada bir; görünüm kapanınca görev iptal olur.
        .task {
            while !Task.isCancelled {
                if store.connectionState.isReady {
                    await store.refreshToday()
                    try? await Task.sleep(for: .seconds(600))
                } else {
                    try? await Task.sleep(for: .seconds(2))
                }
            }
        }
    }

    private var header: some View {
        HStack(alignment: .firstTextBaseline) {
            VStack(alignment: .leading, spacing: 2) {
                Text("Bugün")
                    .font(.title2.weight(.semibold))
                Text(Date.now.formatted(.dateTime.weekday(.wide).day().month(.wide)))
                    .font(.callout)
                    .foregroundStyle(Color.secondary)
            }
            Spacer()
            if store.isLoadingToday {
                ProgressView().controlSize(.small)
            } else {
                Button {
                    Task { await store.refreshToday() }
                } label: {
                    Label("Yenile", systemImage: "arrow.clockwise")
                }
                .buttonStyle(.borderless)
                .disabled(!store.connectionState.isReady)
            }
            Button {
                selectedSection = .chat
                Task { await store.sendMessage(Self.summaryPrompt) }
            } label: {
                Label("Günümü özetle", systemImage: "sparkles")
            }
            .buttonStyle(.borderedProminent)
            .disabled(!store.canSendMessage)
            .accessibilityIdentifier("today-summarize-button")
        }
    }

    // MARK: - Cards
    @ViewBuilder
    private var calendarCard: some View {
        card("Takvim", symbol: "calendar") {
            switch store.todaySummary?.takvim {
            case .none: loading
            case .closed: note("Google bağlı değil")
            case .error: note("Takvim okunamadı")
            case .ok(let events):
                if events.isEmpty { note("Bugün etkinlik yok") }
                ForEach(events) { e in
                    row(lead: e.saat, title: e.baslik, detail: e.yer, prompt: "\(e.baslik) etkinliği için hazırlık notu çıkar")
                }
            }
        }
    }

    @ViewBuilder
    private var mailCard: some View {
        card("Önemli posta", symbol: "envelope") {
            switch store.todaySummary?.posta {
            case .none: loading
            case .closed: note("Google bağlı değil")
            case .error: note("Posta okunamadı")
            case .ok(let mail):
                if mail.sayi == 0 { note("Okunmamış önemli posta yok") } else {
                    note("\(mail.sayi) okunmamış önemli posta")
                }
                ForEach(mail.ilk) { m in
                    row(lead: nil, title: m.konu, detail: m.gonderen, prompt: "\(m.konu) mailine yanıt taslağı hazırla")
                }
            }
        }
    }

    @ViewBuilder
    private var reminderCard: some View {
        card("Hatırlatıcılar", symbol: "checklist") {
            switch store.todaySummary?.hatirlatici {
            case .none: loading
            case .closed: note("Hatırlatıcılar kapalı")
            case .error: note("Hatırlatıcılar okunamadı")
            case .ok(let items):
                if items.isEmpty { note("Bugün için hatırlatıcı yok") }
                ForEach(items) { r in
                    row(lead: nil, title: r.baslik, detail: r.tarih, prompt: "\(r.baslik) hatırlatıcısı için ne yapmam gerektiğini planla")
                }
            }
        }
    }

    // MARK: - Pieces
    private func card<Content: View>(_ title: String, symbol: String, @ViewBuilder content: () -> Content) -> some View {
        VStack(alignment: .leading, spacing: Spacing.sm) {
            Label(title, systemImage: symbol)
                .font(.headline)
            content()
        }
        .padding(Spacing.lg)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(
            RoundedRectangle(cornerRadius: Radius.card, style: .continuous)
                .fill(Color(nsColor: .controlBackgroundColor))
        )
        .overlay(
            RoundedRectangle(cornerRadius: Radius.card, style: .continuous)
                .strokeBorder(Color(nsColor: .separatorColor).opacity(0.45), lineWidth: 1)
        )
    }

    private var loading: some View {
        HStack(spacing: Spacing.sm) {
            ProgressView().controlSize(.small)
            Text("Yükleniyor…").font(.callout).foregroundStyle(Color.secondary)
        }
    }

    private func note(_ text: String) -> some View {
        Text(text).font(.callout).foregroundStyle(Color.secondary)
    }

    private func row(lead: String?, title: String, detail: String, prompt: String) -> some View {
        Button {
            draftInput = prompt
            selectedSection = .chat
        } label: {
            HStack(alignment: .firstTextBaseline, spacing: Spacing.md) {
                if let lead {
                    Text(lead)
                        .font(.callout.monospacedDigit())
                        .foregroundStyle(Color.secondary)
                        .frame(width: 64, alignment: .leading)
                }
                VStack(alignment: .leading, spacing: 1) {
                    Text(title.isEmpty ? "(başlıksız)" : title)
                        .font(.callout)
                        .foregroundStyle(Color.primary)
                        .lineLimit(2)
                    if !detail.isEmpty {
                        Text(detail)
                            .font(.caption)
                            .foregroundStyle(Color.secondary)
                            .lineLimit(1)
                    }
                }
                Spacer(minLength: 0)
            }
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .help("Giriş kutusuna yaz: \(prompt)")
    }
}
