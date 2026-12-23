import AppKit
import SwiftUI
import AlterEgoCore

/// Hangi modelin çalışacağını seçtirir. Seçim yalnız "Dene ve kullan" başarılıysa kaydedilir.
struct ModelSettingsView: View {
    let store: SessionStore

    @ViewState private var provider = ""
    @ViewState private var model = ""
    @ViewState private var address = ""
    @ViewState private var key = ""
    @ViewState private var query = ""
    @ViewState private var editingKey = false
    @ViewState private var noRetention = true
    @ViewState private var fallback = true
    @ViewState private var confirmDeleteKey = false

    private var settings: ModelSettings? { store.modelSettings }
    private var current: ModelProvider? { settings?.providers.first { $0.id == provider } }
    private var isLocal: Bool { provider == "yerel" }
    private var locked: Bool { store.isBusy || store.isChoosingModel || !store.connectionState.isReady }
    /// Özel adreste kayıtlı anahtar yalnız kaydedildiği adres için geçerlidir.
    private var hasKey: Bool {
        (current?.hasKey ?? false) && (current?.needsAddress != true || address == settings?.selection.address)
    }

    private var canTry: Bool {
        guard let current, !locked else { return false }
        if isLocal { return settings?.selection.cloud == true }
        return !trimmed(model).isEmpty && (!current.needsAddress || !trimmed(address).isEmpty)
            && (!current.needsKey || hasKey || !trimmed(key).isEmpty)
    }

    private var visibleModels: [ModelInfo] {
        ModelInfo.filter(store.modelList, query: query, noRetention: provider == "openrouter" && noRetention, suggestion: current?.suggestion ?? "")
    }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: Spacing.xl) {
                VStack(alignment: .leading, spacing: Spacing.xs) {
                    Text("Model")
                        .font(.title2.weight(.semibold))
                    if let ozet = settings?.selection.summary {
                        Text(ozet)
                            .font(.callout)
                            .foregroundStyle(Color.secondary)
                            .accessibilityIdentifier("model-summary")
                    }
                }

                if settings == nil {
                    ProgressView().controlSize(.small)
                } else {
                    form
                    feedback
                    actions
                }
            }
            .frame(maxWidth: Measure.readingMaxWidth, alignment: .leading)
            .frame(maxWidth: .infinity)
            .padding(Spacing.xl)
        }
        .task(id: store.connectionState.isReady) {
            if store.connectionState.isReady {
                await store.loadModelSettings()
            }
        }
        .onChange(of: settings, initial: true) { eski, yeni in
            guard let yeni, provider.isEmpty || eski?.selection != yeni.selection else { return }
            show(yeni.selection)
        }
        .onChange(of: store.modelFeedback) { _, yeni in
            if yeni?.isError == false { clearKey() }  // anahtar kaydedildi; alanda açık kalmasın
        }
        .confirmationDialog("Kayıtlı anahtar silinsin mi?", isPresented: $confirmDeleteKey) {
            Button("Anahtarı sil", role: .destructive) { Task { await store.deleteModelKey(provider: provider) } }
            Button("Vazgeç", role: .cancel) {}
        } message: {
            Text("Anahtar bu Mac'in Anahtar Zinciri'nden silinir. Sağlayıcının sitesindeki anahtar açık kalır.")
        }
    }

    private var form: some View {
        VStack(alignment: .leading, spacing: Spacing.lg) {
            row("Sağlayıcı") {
                Picker("Sağlayıcı", selection: Binding(get: { provider }, set: { select($0) })) {
                    ForEach(settings?.providers ?? []) { Text($0.title).tag($0.id) }
                }
                .labelsHidden()
                .fixedSize()
                .accessibilityIdentifier("model-provider")
            }

            if let current, !isLocal {
                if current.needsAddress {
                    row("Adres") {
                        TextField("https://ornek.com/v1", text: $address)
                            .textFieldStyle(.roundedBorder)
                            .onSubmit { reload() }
                            .accessibilityIdentifier("model-address")
                    }
                }
                if current.needsKey || current.needsAddress {
                    row("Anahtar") { keyField }
                }
                row("Model") { modelPicker }
                VStack(alignment: .leading, spacing: Spacing.sm) {
                    if provider == "openrouter" {
                        Toggle("Yalnız veri saklamayan şirketler", isOn: $noRetention)
                            .accessibilityIdentifier("model-no-retention")
                    }
                    Toggle("Bağlantı olmazsa Qwen4'e geç", isOn: $fallback)
                        .accessibilityIdentifier("model-fallback")
                    if unsavedToggles {
                        Text("Bu değişiklik “Dene ve kullan” ile kaydedilir.")
                            .font(.caption)
                            .foregroundStyle(Color(nsColor: .systemOrange))
                            .accessibilityIdentifier("model-unsaved")
                    }
                }
                .padding(.leading, labelWidth + Spacing.md)
            }

            if let note = current?.note, !note.isEmpty {
                VStack(alignment: .leading, spacing: Spacing.xs) {
                    if sendsData {
                        Text("Mesajların, e-postaların, dosyaların ve ekran görüntülerin bu sağlayıcıya gider. Ekran görüntüsündeki yazılar gizlenemez.")
                    }
                    Text(note)
                }
                .font(.caption)
                .foregroundStyle(Color.secondary)
                .fixedSize(horizontal: false, vertical: true)
                .padding(.leading, labelWidth + Spacing.md)
                .accessibilityIdentifier("model-data-note")
            }
        }
        .disabled(locked)
    }

    private var sendsData: Bool { ModelSelection.sendsData(provider: provider, model: trimmed(model)) }

    /// Seçili modelin anahtarları değiştirildi ama henüz kaydedilmedi.
    private var unsavedToggles: Bool {
        guard let s = settings?.selection, s.provider == provider else { return false }
        return s.fallback != fallback || (provider == "openrouter" && s.noRetention != noRetention)
    }

    @ViewBuilder
    private var keyField: some View {
        if hasKey && !editingKey {
            HStack(spacing: Spacing.sm) {
                Label("Anahtar Zinciri'nde kayıtlı", systemImage: "checkmark.circle")
                    .font(.callout)
                    .foregroundStyle(Color.secondary)
                Button("Değiştir") { editingKey = true }
                Button("Sil", role: .destructive) { confirmDeleteKey = true }
                    .accessibilityIdentifier("model-key-delete")
            }
        } else {
            VStack(alignment: .leading, spacing: Spacing.xs) {
                SecureField(current?.needsKey == true ? "Anahtarı yapıştır" : "Anahtar (gerekmiyorsa boş bırak)", text: $key)
                    .textFieldStyle(.roundedBorder)
                    .onSubmit { reload() }
                    .accessibilityIdentifier("model-key")
                if provider == "openrouter" {
                    Text("OpenRouter'da anahtar oluştururken harcama sınırı koyabilirsin.")
                        .font(.caption)
                        .foregroundStyle(Color.secondary)
                }
            }
        }
    }

    private var modelPicker: some View {
        VStack(alignment: .leading, spacing: Spacing.sm) {
            TextField("Model adı", text: $model)
                .textFieldStyle(.roundedBorder)
                .accessibilityIdentifier("model-name")

            if store.isLoadingModels {
                HStack(spacing: Spacing.sm) {
                    ProgressView().controlSize(.small)
                    Text("Modeller alınıyor…").font(.caption).foregroundStyle(Color.secondary)
                }
            } else if store.modelList.isEmpty {
                HStack(spacing: Spacing.sm) {
                    Button("Modelleri listele") { reload() }
                        .controlSize(.small)
                        .disabled(!canList)
                        .accessibilityIdentifier("model-list-load")
                    if !canList {
                        Text(current?.needsAddress == true ? "Önce adresi yaz." : "Önce anahtarı yapıştır.")
                            .font(.caption)
                            .foregroundStyle(Color.secondary)
                    }
                }
            } else {
                TextField("Listede ara", text: $query)
                    .textFieldStyle(.roundedBorder)
                    .accessibilityIdentifier("model-search")
                ScrollView {
                    LazyVStack(alignment: .leading, spacing: 0) {
                        ForEach(visibleModels) { modelRow($0) }
                        if visibleModels.isEmpty {
                            Text("Uygun model bulunamadı.")
                                .font(.caption)
                                .foregroundStyle(Color.secondary)
                                .padding(Spacing.sm)
                        }
                    }
                }
                .frame(height: 220)
                .clipShape(RoundedRectangle(cornerRadius: Radius.control, style: .continuous))
                .overlay(RoundedRectangle(cornerRadius: Radius.control, style: .continuous).strokeBorder(Color(nsColor: .separatorColor)))
            }
        }
    }

    private func modelRow(_ m: ModelInfo) -> some View {
        Button {
            model = m.id
        } label: {
            HStack(spacing: Spacing.sm) {
                VStack(alignment: .leading, spacing: 2) {
                    HStack(spacing: Spacing.xs) {
                        Text(m.id).font(.callout).lineLimit(1).truncationMode(.middle)
                        if m.id == current?.suggestion {
                            Text("Önerilen").font(.caption2).foregroundStyle(Color.accentColor)
                        }
                    }
                    if !m.detail.isEmpty {
                        Text(m.detail).font(.caption).foregroundStyle(Color.secondary).lineLimit(1)
                    }
                }
                Spacer(minLength: Spacing.sm)
                if m.id == model {
                    Image(systemName: "checkmark").foregroundStyle(Color.accentColor)
                }
            }
            .padding(.horizontal, Spacing.sm)
            .padding(.vertical, Spacing.xs + 2)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityAddTraits(m.id == model ? .isSelected : [])
        .accessibilityIdentifier("model-row-\(m.id)")
    }

    @ViewBuilder
    private var feedback: some View {
        if store.isChoosingModel {
            HStack(spacing: Spacing.sm) {
                ProgressView().controlSize(.small)
                Text("Model deneniyor: araç kullanımı, görüntü ve risk sınavı. Yarım dakika kadar sürebilir.")
                    .font(.callout)
                    .foregroundStyle(Color.secondary)
            }
            .accessibilityIdentifier("model-trying")
        } else if store.isBusy {
            Text("Görev sürerken model değiştirilemez.")
                .font(.callout)
                .foregroundStyle(Color.secondary)
        } else if let f = store.modelFeedback {
            Label(f.text, systemImage: f.isError ? "exclamationmark.triangle" : "checkmark.circle")
                .font(.callout)
                .foregroundStyle(f.isError ? Color(nsColor: .systemRed) : Color.primary)
                .fixedSize(horizontal: false, vertical: true)
                .textSelection(.enabled)
                .accessibilityIdentifier("model-feedback")
        }
    }

    @ViewBuilder
    private var actions: some View {
        if isLocal && settings?.selection.cloud == false {
            Text("Daha güçlü bir model kullanmak için sağlayıcıyı değiştir.")
                .font(.callout)
                .foregroundStyle(Color.secondary)
                .padding(.leading, labelWidth + Spacing.md)
        } else {
            actionButtons
        }
    }

    private var actionButtons: some View {
        HStack(spacing: Spacing.sm) {
            Button(isLocal ? "Qwen4'ü kullan" : "Dene ve kullan") { choose(provider) }
                .buttonStyle(.borderedProminent)
                .keyboardShortcut(.defaultAction)
                .disabled(!canTry)
                .accessibilityIdentifier("model-choose")
            if settings?.selection.cloud == true, !isLocal {
                Button("Qwen4'e dön") { choose("yerel") }
                    .disabled(locked)
                    .accessibilityIdentifier("model-back-to-local")
            }
        }
        .padding(.leading, labelWidth + Spacing.md)
    }

    private let labelWidth: CGFloat = 84

    private func row(_ title: String, @ViewBuilder content: () -> some View) -> some View {
        HStack(alignment: .firstTextBaseline, spacing: Spacing.md) {
            Text(title)
                .font(.callout)
                .foregroundStyle(Color.secondary)
                .frame(width: labelWidth, alignment: .trailing)
            content()
                .frame(maxWidth: .infinity, alignment: .leading)
        }
    }

    // MARK: - İşlemler
    private func trimmed(_ s: String) -> String { s.trimmingCharacters(in: .whitespacesAndNewlines) }

    private func show(_ s: ModelSelection) {
        provider = s.provider
        model = s.cloud ? s.model : ""
        address = s.address
        noRetention = s.noRetention
        fallback = s.fallback
        clearKey()
        query = ""
        reload()
    }

    private func select(_ id: String) {
        guard id != provider else { return }
        if let s = settings?.selection, s.provider == id { return show(s) }
        provider = id
        model = current?.suggestion ?? ""
        address = ""
        query = ""
        store.modelFeedback = nil
        clearKey()
        reload()
    }

    private func clearKey() {
        key = ""
        editingKey = false
    }

    /// OpenRouter'ın listesi herkese açık; diğerleri kayıtlı ya da az önce yapıştırılmış anahtar ister.
    private var canList: Bool {
        guard let current, !isLocal else { return false }
        if current.needsAddress { return !trimmed(address).isEmpty }
        return provider == "openrouter" || !current.needsKey || hasKey || !trimmed(key).isEmpty
    }

    private func reload() {
        guard canList else { return store.clearModelList() }
        let yeniAnahtar = trimmed(key)
        Task { await store.loadModels(provider: provider, address: trimmed(address), key: yeniAnahtar.isEmpty ? nil : yeniAnahtar) }
    }

    private func choose(_ id: String) {
        let yeniAnahtar = trimmed(key)
        let secim = ModelChoice(provider: id, model: id == "yerel" ? "" : trimmed(model), address: id == "yerel" ? "" : trimmed(address),
                                noRetention: noRetention, fallback: fallback, key: id == "yerel" || yeniAnahtar.isEmpty ? nil : yeniAnahtar)
        Task { await store.chooseModel(secim) }
    }
}
