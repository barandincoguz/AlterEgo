import AppKit
import SwiftUI
import AlterEgoCore

struct MemoryPaneView: View {
    let store: SessionStore

    @ViewState private var searchInput: String = ""
    @ViewState private var includeRetired: Bool = false
    @ViewState private var editingRecord: MemoryRecord?
    @ViewState private var editText: String = ""
    @ViewState private var pendingRetireRecord: MemoryRecord?

    @FocusState private var isSearchFocused: Bool
    @Environment(\.colorSchemeContrast) private var contrast

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            VStack(alignment: .leading, spacing: Spacing.md) {
                HStack(spacing: Spacing.sm) {
                    Text("Kalıcı Hafıza")
                        .font(.title2.weight(.semibold))
                    Spacer()
                    Toggle("Geçmiş kayıtları dahil et", isOn: $includeRetired)
                        .toggleStyle(.checkbox)
                        .font(.callout)
                        .onChange(of: includeRetired) { _, newValue in
                            if newValue != store.includeRetiredMemories,
                               !searchInput.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
                                Task { await store.searchMemory(query: searchInput, includeRetired: newValue) }
                            }
                        }
                        .accessibilityIdentifier("memory-include-retired-toggle")
                }

                HStack(spacing: Spacing.sm) {
                    TextField("Hafızada ara (tercih, proje, kişi, karar)…", text: $searchInput)
                        .textFieldStyle(.roundedBorder)
                        .focused($isSearchFocused)
                        .onSubmit {
                            runSearch()
                        }
                        .accessibilityIdentifier("memory-search-input")
                        .accessibilityLabel("Hafıza arama alanı")

                    Button("Ara") {
                        runSearch()
                    }
                    .buttonStyle(.borderedProminent)
                    .disabled(store.isSearchingMemory || store.isBusy || !store.connectionState.isReady || searchInput.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
                    .accessibilityIdentifier("memory-search-button")
                }

                Text("Yeni kalıcı kayıtlar arayüzden tek başına oluşturulmaz; yalnızca sohbet içinde açıkça “hatırla” dediğinizde kaydedilir.")
                    .font(.caption)
                    .foregroundStyle(Color.secondary)

                if let feedback = store.memoryFeedback {
                    HStack(spacing: Spacing.xs + 2) {
                        Image(systemName: "info.circle")
                            .font(.caption)
                            .foregroundStyle(Color.secondary)
                            .accessibilityHidden(true)
                        Text(feedback)
                            .font(.callout)
                            .foregroundStyle(Color.primary)
                        Spacer()
                        Button("Kapat") {
                            store.memoryFeedback = nil
                        }
                        .buttonStyle(.borderless)
                        .font(.caption)
                    }
                    .padding(Spacing.sm + 2)
                    .background(
                        RoundedRectangle(cornerRadius: Radius.control, style: .continuous)
                            .fill(Color(nsColor: .controlBackgroundColor))
                    )
                    .accessibilityIdentifier("memory-feedback-banner")
                }
            }
            .frame(maxWidth: Measure.readingMaxWidth, alignment: .leading)
            .frame(maxWidth: .infinity)
            .padding(.horizontal, Spacing.xl)
            .padding(.top, Spacing.xl)
            .padding(.bottom, Spacing.md)

            Divider()

            ScrollView {
                VStack(alignment: .leading, spacing: Spacing.md) {
                    if store.isSearchingMemory {
                        HStack(spacing: Spacing.sm) {
                            ProgressView()
                                .controlSize(.small)
                            Text("Hafıza taranıyor…")
                                .font(.callout)
                                .foregroundStyle(Color.secondary)
                        }
                        .padding(.top, Spacing.xl)
                    } else if !store.hasSearchedMemory {
                        VStack(alignment: .leading, spacing: Spacing.xs) {
                            Text("Arama yapmak için bir konu veya anahtar kelime yazın")
                                .font(.headline)
                                .foregroundStyle(Color.primary)
                            Text("Sonuçları okuyabilir, aktif kayıtları düzenleyebilir veya geçmişe alabilirsiniz.")
                                .font(.callout)
                                .foregroundStyle(Color.secondary)
                        }
                        .padding(.top, Spacing.xl)
                        .accessibilityIdentifier("memory-initial-state")
                    } else if store.memoryResults.isEmpty {
                        VStack(alignment: .leading, spacing: Spacing.xs) {
                            Label("Eşleşen hafıza kaydı bulunamadı", systemImage: "magnifyingglass")
                                .font(.headline)
                                .foregroundStyle(Color.primary)
                            Text("Farklı bir terim deneyebilir veya geçmiş kayıtları dahil edebilirsiniz.")
                                .font(.callout)
                                .foregroundStyle(Color.secondary)
                        }
                        .padding(.top, Spacing.xl)
                        .accessibilityIdentifier("memory-empty-results")
                    } else {
                        LazyVStack(alignment: .leading, spacing: Spacing.md) {
                            ForEach(store.memoryResults) { record in
                                memoryRow(record)
                            }
                        }
                        .padding(.top, Spacing.md)
                    }
                }
                .frame(maxWidth: Measure.readingMaxWidth, alignment: .leading)
                .frame(maxWidth: .infinity)
                .padding(.horizontal, Spacing.xl)
                .padding(.bottom, Spacing.xl)
            }
        }
        .onAppear {
            searchInput = store.memoryQuery
            includeRetired = store.includeRetiredMemories
            isSearchFocused = true
        }
        .sheet(item: $editingRecord) { record in
            VStack(alignment: .leading, spacing: Spacing.md) {
                Text("Hafıza Kaydını Güncelle")
                    .font(.title3.weight(.semibold))
                Text("\(record.konu) · \(record.kategori)")
                    .font(.callout)
                    .foregroundStyle(Color.secondary)

                TextEditor(text: $editText)
                    .font(.body)
                    .frame(minHeight: 96)
                    .overlay(
                        RoundedRectangle(cornerRadius: Radius.control, style: .continuous)
                            .strokeBorder(Color(nsColor: .separatorColor), lineWidth: 1)
                    )
                    .accessibilityIdentifier("memory-edit-textarea")

                Text("Eski bilgi silinmez; Markdown kasasında üstü çizilerek geçmişe alınır ve yeni olgu eklenir.")
                    .font(.caption)
                    .foregroundStyle(Color.secondary)

                HStack {
                    Spacer()
                    Button("Vazgeç") {
                        editingRecord = nil
                    }
                    .keyboardShortcut(.cancelAction)

                    Button("Kaydet") {
                        let updated = editText
                        editingRecord = nil
                        Task { await store.updateMemory(record, newText: updated) }
                    }
                    .buttonStyle(.borderedProminent)
                    .disabled(editText.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty || store.isMutatingMemory)
                    .accessibilityIdentifier("memory-edit-save-button")
                }
            }
            .padding(Spacing.xl)
            .frame(width: 480)
        }
        .confirmationDialog(
            "Bu kayıt geçmişe alınsın mı?",
            isPresented: Binding(
                get: { pendingRetireRecord != nil },
                set: { if !$0 { pendingRetireRecord = nil } }
            ),
            presenting: pendingRetireRecord
        ) { record in
            Button("Geçmişe Al", role: .destructive) {
                pendingRetireRecord = nil
                Task { await store.retireMemory(record) }
            }
            Button("Vazgeç", role: .cancel) {
                pendingRetireRecord = nil
            }
        } message: { record in
            Text("\(record.konu): \(record.bilgi)")
        }
    }

    private func memoryRow(_ record: MemoryRecord) -> some View {
        VStack(alignment: .leading, spacing: Spacing.sm) {
            HStack(spacing: Spacing.sm) {
                Text(record.konu)
                    .font(.headline)
                    .foregroundStyle(Color.primary)

                Text(record.kategori)
                    .font(.caption.weight(.medium))
                    .foregroundStyle(Color.secondary)
                    .padding(.horizontal, Spacing.sm)
                    .padding(.vertical, 2)
                    .background(
                        RoundedRectangle(cornerRadius: 6, style: .continuous)
                            .fill(Color(nsColor: .quaternaryLabelColor).opacity(0.25))
                    )

                Spacer()

                Label(record.gecerli ? "Geçerli" : "Geçmişte", systemImage: record.gecerli ? "checkmark.circle" : "clock.arrow.circlepath")
                    .font(.caption)
                    .foregroundStyle(record.gecerli ? Color(nsColor: .systemGreen) : Color.secondary)
            }

            Text(record.bilgi)
                .font(.body)
                .foregroundStyle(record.gecerli ? Color.primary : Color.secondary)
                .strikethrough(!record.gecerli)
                .textSelection(.enabled)
                .fixedSize(horizontal: false, vertical: true)

            HStack(spacing: Spacing.md) {
                Text(record.tarih)
                    .font(.caption.monospacedDigit())
                    .foregroundStyle(Color.secondary)
                Spacer()
                if record.gecerli {
                    Button("Düzenle") {
                        editText = record.bilgi
                        editingRecord = record
                    }
                    .buttonStyle(.bordered)
                    .controlSize(.small)
                    .disabled(store.isBusy || store.isMutatingMemory)
                    .accessibilityIdentifier("memory-edit-button")

                    Button("Geçmişe Al") {
                        pendingRetireRecord = record
                    }
                    .buttonStyle(.bordered)
                    .controlSize(.small)
                    .disabled(store.isBusy || store.isMutatingMemory)
                    .accessibilityIdentifier("memory-retire-button")
                }
            }
        }
        .padding(Spacing.md)
        .background(
            RoundedRectangle(cornerRadius: Radius.card, style: .continuous)
                .fill(Color(nsColor: .controlBackgroundColor))
        )
        .overlay(
            RoundedRectangle(cornerRadius: Radius.card, style: .continuous)
                .strokeBorder(
                    Color(nsColor: .separatorColor).opacity(contrast == .increased ? 0.85 : 0.4),
                    lineWidth: 1
                )
        )
        .accessibilityElement(children: .contain)
    }

    private func runSearch() {
        Task {
            await store.searchMemory(query: searchInput, includeRetired: includeRetired)
        }
    }
}
