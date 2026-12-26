import Foundation
import Observation
import OSLog

@MainActor
@Observable
public final class SessionStore {
    private static let logger = Logger(subsystem: "tr.alterego.app", category: "session")

    // MARK: - Observable UI State (100% derived from backend events)
    public var connectionState: ConnectionState = .connecting
    public var systemHealth: SystemHealthStatus?
    public var turns: [ConversationTurn] = []
    public var isPrivateSession: Bool = false
    public var pendingApproval: PendingApproval?
    /// Onay süresi ve test için saat.
    public var clock: @Sendable () -> Date = { Date() }
    public var freefallState: FreefallIndicatorState = .idle
    public var statusNotice: String?
    public private(set) var modelState: ModelState = .hazir
    /// Görev sürerken ya da model kapalıyken gelen sesli komutun yazıya dökülmüş hali.
    public var voiceDraft: String?

    // Conversation archive & Today
    public private(set) var currentConversationID = UUID()
    public private(set) var conversations: [StoredConversation] = []
    public var todaySummary: TodaySummary?
    public private(set) var isLoadingToday = false
    public private(set) var todayFailed = false
    private let archive: ConversationArchive?
    private var storedTurns: [StoredTurn] = []
    private static let resumeTurnLimit = 12
    private static let resumeFieldLimit = 4000
    private static let resumeByteBudget = 28000

    // Memory pane state
    public var memoryQuery: String = ""
    public var includeRetiredMemories: Bool = false
    public var memoryResults: [MemoryRecord] = []
    public var hasSearchedMemory: Bool = false
    public var isSearchingMemory: Bool = false
    public var memoryFeedback: String?
    public var isMutatingMemory: Bool = false

    // Model settings page
    public private(set) var modelSettings: ModelSettings?
    public private(set) var modelList: [ModelInfo] = []
    public private(set) var isLoadingModels = false
    public private(set) var isChoosingModel = false
    public var modelFeedback: ModelFeedback?
    private var modelListRequest: String?
    private var modelSettingsRequest: String?

    // Protocol diagnostics counters (safe metadata only)
    public var rejectedMalformedCount: Int = 0
    public var rejectedMissingIDCount: Int = 0

    // MARK: - Concurrency & State Machine Guards
    private var transportFactory: @Sendable () -> any StdioTransportProtocol
    private var activeTransport: (any StdioTransportProtocol)?
    private var listenerTask: Task<Void, Never>?
    private var connectionToken: UInt64 = 0
    private var openConversationToken: UInt64 = 0

    private var sessionEpoch: UInt64 = 0
    private var requestEpochs: [String: UInt64] = [:]
    private var activeRequestID: String?
    private var pendingSubmissionRequestID: String?
    private var pendingSubmissionPrompt: String?
    private var isCancelingActiveTask: Bool = false
    private var pendingNewSessionAfterCancel: Bool = false

    private var autoReconnectUsed = false
    var lastReadyAt: Date?
    private var modelStartRequestedAt: Date?
    private var modelPollTask: Task<Void, Never>?
    private var modelWatchTask: Task<Void, Never>?
    /// Model hazır değilken pencereden bağımsız `sistem_durumu` yoklaması: ilk `fastWindow` boyunca `fast`, sonra `slow`.
    var modelWatchTiming = (fast: Duration.seconds(3), fastWindow: Duration.seconds(180), slow: Duration.seconds(30))
    private static let modelStartGrace: TimeInterval = 60
    /// Arka plan `iptal`i bu sürede sonuçlandırmazsa (yanıt vermeyen bir araç) süreç yeniden başlatılır.
    /// Python'un kendi düzgün kapanma payı 6 sn'dir; bu süre ondan uzun olmalı.
    var cancelGrace = Duration.seconds(10)
    private var cancelWatchTask: Task<Void, Never>?

    private var closedRequestIDs: Set<String> = []
    private var consumedApprovalIDs: Set<String> = []
    private var pendingUtilityRequests: [String: String] = [:]
    private var pendingUndos: [String: (turnID: String, path: String)] = [:]
    private var pendingVoiceRequests: Set<String> = []

    public var isBusy: Bool {
        activeRequestID != nil || pendingSubmissionRequestID != nil
    }

    public var isCanceling: Bool {
        isCancelingActiveTask
    }

    public var canSendMessage: Bool {
        connectionState.isReady && modelState == .hazir && !isBusy && pendingApproval == nil
    }

    public init(
        transportFactory: @escaping @Sendable () -> any StdioTransportProtocol,
        archive: ConversationArchive? = nil
    ) {
        self.transportFactory = transportFactory
        self.archive = archive
        archive?.purge()
        conversations = archive?.list() ?? []
    }

    /// Uygulama açıkken günlük çağrılır: 30 günden eski sohbetler silinir.
    public func purgeArchive() {
        archive?.purge()
        conversations = archive?.list() ?? []
    }

    public static func makeDefault() -> SessionStore {
        SessionStore(
            transportFactory: {
                let url = SubprocessStdioTransport.resolveDefaultAjanURL()
                    ?? URL(fileURLWithPath: "/nonexistent/ajan")
                return SubprocessStdioTransport(executableURL: url)
            },
            archive: ConversationArchive(directory: ConversationArchive.defaultDirectory)
        )
    }

    // MARK: - Lifecycle
    public func connect() async {
        let token = await stopCurrentTransport(markDisconnected: false)
        guard !Task.isCancelled, self.connectionToken == token else { return }
        connectionState = .connecting
        statusNotice = nil
        forgetBackendState()

        let transport = transportFactory()
        activeTransport = transport

        do {
            let stream = try await transport.start()
            guard !Task.isCancelled, self.connectionToken == token else {
                await transport.shutdown()
                return
            }
            listenerTask = Task { [weak self] in
                for await output in stream {
                    guard let self, !Task.isCancelled, self.connectionToken == token else { return }
                    await self.handleTransportOutput(output)
                }
            }
            // Handshake: fetch in-memory history and component health.
            // Connection transitions to `.ready` only when backend responds.
            let historyReq = makeRequestID(prefix: "gecmis")
            let statusReq = makeRequestID(prefix: "durum")
            pendingUtilityRequests[historyReq] = "gecmis"
            pendingUtilityRequests[statusReq] = "sistem_durumu"
            do {
                try await transport.send(.gecmis(istek: historyReq))
                try await transport.send(.sistemDurumu(istek: statusReq))
            } catch {
                pendingUtilityRequests.removeValue(forKey: historyReq)
                pendingUtilityRequests.removeValue(forKey: statusReq)
                throw error
            }
        } catch TransportError.binaryNotFound {
            guard self.connectionToken == token else { return }
            connectionState = .disconnected(reason: "alterego yürütülebilir dosyası bulunamadı. bin/alterego yolunu kontrol edin.")
        } catch {
            guard self.connectionToken == token else { return }
            connectionState = .disconnected(reason: "Arka plan süreci başlatılamadı.")
        }
    }

    public func reconnect() async {
        Self.logger.notice("session_reconnect_requested")
        autoReconnectUsed = false
        await reopen()
    }

    /// Arka planı yeniden başlatır ve açık sohbeti ona geri yükler: yeni süreç boş bellekle açılır.
    private func reopen() async {
        let conversation = currentConversationID
        await connect()
        let history = resumePayload(from: storedTurns)
        guard !history.isEmpty, currentConversationID == conversation, let transport = activeTransport else { return }
        let reqID = makeRequestID(prefix: "yukle")
        pendingUtilityRequests[reqID] = "gecmis_yukle"
        do {
            try await transport.send(.gecmisYukle(istek: reqID, turlar: history))
        } catch {
            pendingUtilityRequests.removeValue(forKey: reqID)
        }
    }

    public func refreshSystemStatus() async {
        guard connectionState.isReady, !isBusy, let transport = activeTransport else { return }
        let reqID = makeRequestID(prefix: "durum")
        pendingUtilityRequests[reqID] = "sistem_durumu"
        do {
            try await transport.send(.sistemDurumu(istek: reqID))
        } catch {
            pendingUtilityRequests.removeValue(forKey: reqID)
        }
    }

    public func startModel() async {
        guard let transport = activeTransport, modelState != .hazir else { return }
        let reqID = makeRequestID(prefix: "model")
        pendingUtilityRequests[reqID] = "model_baslat"
        modelStartRequestedAt = Date()
        modelState = .baslatiliyor
        do {
            try await transport.send(.modelBaslat(istek: reqID))
        } catch {
            pendingUtilityRequests.removeValue(forKey: reqID)
            modelStartRequestedAt = nil
            modelState = .kapali
            statusNotice = "Model başlatma komutu gönderilemedi."
            return
        }
        modelPollTask?.cancel()
        modelPollTask = Task { [weak self] in
            for _ in 0..<20 {
                try? await Task.sleep(for: .seconds(3))
                guard let self, !Task.isCancelled else { return }
                if self.modelState != .baslatiliyor { return }
                await self.refreshSystemStatus()
            }
        }
    }

    // MARK: - Model settings
    public func loadModelSettings() async {
        guard connectionState.isReady, let transport = activeTransport else { return }
        let reqID = makeRequestID(prefix: "model")
        modelSettingsRequest = reqID
        pendingUtilityRequests[reqID] = "model_ayar"
        do {
            try await transport.send(.modelAyar(istek: reqID))
        } catch {
            pendingUtilityRequests.removeValue(forKey: reqID)
            if modelSettingsRequest == reqID {
                modelSettingsRequest = nil
                modelFeedback = ModelFeedback(text: "İstek gönderilemedi.", isError: true)
            }
        }
    }

    /// `key`: henüz kaydedilmemiş anahtar. Model seçilmeden liste alınabilsin diye yalnız bu istekte kullanılır.
    public func loadModels(provider: String, address: String = "", key: String? = nil) async {
        clearModelList()
        guard connectionState.isReady, let transport = activeTransport else { return }
        let reqID = makeRequestID(prefix: "model")
        modelListRequest = reqID
        isLoadingModels = true
        pendingUtilityRequests[reqID] = "model_listesi"
        do {
            try await transport.send(.modelListesi(istek: reqID, sorgu: ModelChoice(provider: provider, model: "", address: address, noRetention: true, fallback: true, key: key)))
        } catch {
            pendingUtilityRequests.removeValue(forKey: reqID)
            if modelListRequest == reqID {
                modelListRequest = nil
                isLoadingModels = false
                modelFeedback = ModelFeedback(text: "İstek gönderilemedi.", isError: true)
            }
        }
    }

    public func clearModelList() {
        modelList = []
        modelListRequest = nil
        isLoadingModels = false
    }

    public func chooseModel(_ choice: ModelChoice) async {
        guard !isBusy, !isChoosingModel else { return }
        isChoosingModel = true
        modelFeedback = nil
        if await sendModelCommand("model_sec", { .modelSec(istek: $0, secim: choice) }) == nil { isChoosingModel = false }
    }

    public func deleteModelKey(provider: String) async {
        modelFeedback = nil
        guard connectionState.isReady, let transport = activeTransport else { return }
        let reqID = makeRequestID(prefix: "model")
        modelSettingsRequest = reqID
        pendingUtilityRequests[reqID] = "model_anahtar_sil"
        do {
            try await transport.send(.modelAnahtarSil(istek: reqID, saglayici: provider))
        } catch {
            pendingUtilityRequests.removeValue(forKey: reqID)
            if modelSettingsRequest == reqID {
                modelSettingsRequest = nil
                modelFeedback = ModelFeedback(text: "İstek gönderilemedi.", isError: true)
            }
        }
    }

    @discardableResult
    private func sendModelCommand(_ tur: String, _ build: (String) -> ClientCommand) async -> String? {
        guard connectionState.isReady, let transport = activeTransport else { return nil }
        let reqID = makeRequestID(prefix: "model")
        pendingUtilityRequests[reqID] = tur
        do {
            try await transport.send(build(reqID))
            return reqID
        } catch {
            pendingUtilityRequests.removeValue(forKey: reqID)
            modelFeedback = ModelFeedback(text: "İstek gönderilemedi.", isError: true)
            return nil
        }
    }

    private func ensureModelWatch() {
        guard modelState != .hazir, modelWatchTask == nil else { return }
        let timing = modelWatchTiming
        modelWatchTask = Task { [weak self] in
            let clock = ContinuousClock()
            let start = clock.now
            while !Task.isCancelled {
                let fast = clock.now - start < timing.fastWindow
                try? await Task.sleep(for: fast ? timing.fast : timing.slow)
                guard let self, !Task.isCancelled else { return }
                if self.modelState == .hazir {
                    self.modelWatchTask = nil
                    return
                }
                await self.refreshSystemStatus()
            }
        }
    }

    private func applyModelHealth(_ status: SystemHealthStatus) {
        defer {
            if modelState == .hazir {
                modelWatchTask?.cancel()
                modelWatchTask = nil
            } else {
                ensureModelWatch()
            }
        }
        if status.omlx || status.cloud {
            modelStartRequestedAt = nil
            modelState = .hazir
        } else if status.omlxSurec {
            modelState = .baslatiliyor
        } else if let since = modelStartRequestedAt, Date().timeIntervalSince(since) < Self.modelStartGrace {
            modelState = .baslatiliyor
        } else {
            modelStartRequestedAt = nil
            modelState = .kapali
        }
    }

    public func shutdown() async {
        await stopCurrentTransport(markDisconnected: false)
    }

    // MARK: - Chat Actions (Single-task-at-a-time enforced synchronously on MainActor)
    @discardableResult
    public func sendMessage(_ rawText: String) async -> Bool {
        let trimmed = rawText.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return false }
        guard canSendMessage, let transport = activeTransport else {
            return false
        }

        let reqID = makeRequestID(prefix: "sohbet")
        // Synchronous lock before any await prevents rapid double-submit races.
        pendingSubmissionRequestID = reqID
        pendingSubmissionPrompt = trimmed
        requestEpochs[reqID] = sessionEpoch
        isCancelingActiveTask = false
        statusNotice = nil
        if freefallState == .userTookControl {
            freefallState = .idle
        }

        do {
            try await transport.send(.sohbet(istek: reqID, metin: trimmed))
            return true
        } catch {
            pendingSubmissionRequestID = nil
            pendingSubmissionPrompt = nil
            statusNotice = "İstek arka plana iletilemedi."
            return false
        }
    }

    public func submitVoice(fileURL: URL) async {
        guard let transport = activeTransport, connectionState.isReady else {
            try? FileManager.default.removeItem(at: fileURL)
            statusNotice = "Bağlantı yok"
            return
        }
        let reqID = makeRequestID(prefix: "ses")
        pendingVoiceRequests.insert(reqID)
        statusNotice = "Ses yazıya dökülüyor…"
        do {
            try await transport.send(.ses(istek: reqID, dosya: fileURL.path))
        } catch {
            pendingVoiceRequests.remove(reqID)
            try? FileManager.default.removeItem(at: fileURL)
            statusNotice = "Ses arka plana iletilemedi."
        }
    }

    // MARK: - Today & Archive
    public func refreshToday() async {
        guard connectionState.isReady, let transport = activeTransport, !isLoadingToday else { return }
        let reqID = makeRequestID(prefix: "bugun")
        pendingUtilityRequests[reqID] = "bugun"
        isLoadingToday = true
        todayFailed = false
        do {
            try await transport.send(.bugun(istek: reqID))
        } catch {
            pendingUtilityRequests.removeValue(forKey: reqID)
            isLoadingToday = false
            todayFailed = true
        }
    }

    public func openConversation(id: UUID) async {
        guard let transport = activeTransport, connectionState.isReady else {
            statusNotice = "Arka plan bağlantısı hazır değil."
            return
        }
        guard !isBusy else {
            statusNotice = "Görev sürerken sohbet değiştirilemez."
            return
        }
        guard let conv = archive?.load(id: id) else {
            statusNotice = "Sohbet açılamadı."
            return
        }
        openConversationToken &+= 1
        let opToken = openConversationToken
        let connToken = connectionToken
        sessionEpoch &+= 1
        statusNotice = nil
        currentConversationID = conv.id
        storedTurns = conv.turns
        pendingVoiceRequests.removeAll()
        voiceDraft = nil
        pendingApproval = nil
        freefallState = .idle
        isPrivateSession = false
        turns = conv.turns.enumerated().map { index, t in
            ConversationTurn(
                requestID: "arsiv-\(index)",
                userPrompt: t.prompt,
                finalResponse: t.answer,
                status: .answered,
                files: t.files ?? [],
                createdAt: t.date
            )
        }
        for (i, t) in conv.turns.enumerated() { turns[i].gorev = t.task }

        let yeniID = makeRequestID(prefix: "yeni")
        pendingUtilityRequests[yeniID] = "yeni_ac"
        let yukleID = makeRequestID(prefix: "yukle")
        pendingUtilityRequests[yukleID] = "gecmis_yukle"
        do {
            try await transport.send(.yeni(istek: yeniID))
            guard openConversationToken == opToken, connectionToken == connToken else {
                pendingUtilityRequests.removeValue(forKey: yukleID)
                return
            }
            try await transport.send(.gecmisYukle(istek: yukleID, turlar: resumePayload(from: conv.turns)))
        } catch {
            pendingUtilityRequests.removeValue(forKey: yeniID)
            pendingUtilityRequests.removeValue(forKey: yukleID)
            if openConversationToken == opToken, connectionToken == connToken {
                statusNotice = "Sohbet arka plana yüklenemedi."
            }
        }
    }

    public func clearHistory() {
        archive?.deleteAll()
        conversations = []
        currentConversationID = UUID()
        storedTurns = []
    }

    private func resumePayload(from stored: [StoredTurn]) -> [HistoryTurn] {
        var picked: [HistoryTurn] = []
        var bytes = 0
        for t in stored.reversed() where !t.hassas {
            let turn = HistoryTurn(
                kullanici: String(t.prompt.prefix(Self.resumeFieldLimit)),
                asistan: String(t.answer.prefix(Self.resumeFieldLimit)) + Self.fileNote(t.files),
                gorev: t.task
            )
            let size = turn.kullanici.utf8.count + turn.asistan.utf8.count
            if picked.count >= Self.resumeTurnLimit || (bytes + size > Self.resumeByteBudget && !picked.isEmpty) { break }
            bytes += size
            picked.append(turn)
        }
        return picked.reversed()
    }

    /// Açılan sohbette model "o dosya"nın hangisi olduğunu bilsin.
    private static func fileNote(_ files: [DeliveredFile]?) -> String {
        let live = (files ?? []).filter { $0.undoState != .done }.suffix(8)
        return live.isEmpty ? "" : "\n[dosyalar: " + live.map { "\($0.path) (\($0.change.labelTR))" }.joined(separator: " | ") + "]"
    }

    // MARK: - Teslim kartı

    /// Dosyayı görevden önceki hâline döndürür. Ne yapılacağına Python'daki iş defteri karar verir.
    public func undo(turnID: String, path: String) async {
        guard let transport = activeTransport, connectionState.isReady, !isBusy,
              let turn = turns.firstIndex(where: { $0.id == turnID }), let gorev = turns[turn].gorev,
              let file = turns[turn].files.firstIndex(where: { $0.path == path }), turns[turn].files[file].canUndo,
              turns[turn].files[file].undoState != .pending, turns[turn].files[file].undoState != .done else { return }
        let reqID = makeRequestID(prefix: "gerial")
        pendingUndos[reqID] = (turnID, path)
        turns[turn].files[file].undoState = .pending
        do {
            try await transport.send(.geriAl(istek: reqID, gorev: gorev, yol: path))
        } catch {
            finishUndo(reqID, .failed("Arka plan bağlantısı yok."))
        }
    }

    private func finishUndo(_ reqID: String, _ state: DeliveredFile.UndoState) {
        guard let (turnID, path) = pendingUndos.removeValue(forKey: reqID),
              let turn = turns.firstIndex(where: { $0.id == turnID }),
              let file = turns[turn].files.firstIndex(where: { $0.path == path }) else { return }
        turns[turn].files[file].undoState = state
        guard state == .done, let archive, let stored = storedTurns.lastIndex(where: { $0.task != nil && $0.task == turns[turn].gorev }) else { return }
        storedTurns[stored].files = turns[turn].files
        try? archive.save(StoredConversation(id: currentConversationID, updatedAt: Date(), turns: storedTurns))
    }

    /// Yalnız son görev, yarım kaldıysa ve arka plandaki kaydı hâlâ duruyorsa sürdürülebilir.
    public func canResume(_ turn: ConversationTurn) -> Bool {
        canSendMessage && turn.resumable && turn.id == turns.last?.id
    }

    public func resumeLastTask() async {
        guard let last = turns.last, canResume(last) else { return }
        _ = await sendMessage("devam et")
    }

    private func archiveTurn(_ turn: ConversationTurn, answer: String, hassas: Bool) {
        guard let archive else { return }
        storedTurns.append(StoredTurn(prompt: turn.userPrompt, answer: answer, hassas: hassas, date: Date(), task: turn.gorev, files: turn.files))
        do {
            try archive.save(StoredConversation(id: currentConversationID, updatedAt: Date(), turns: storedTurns))
            conversations = archive.list()
        } catch {
            Self.logger.warning("archive_save_failed")
        }
    }

    public func recordingFailed(_ error: Error) {
        if let voice = error as? VoiceError, voice == .permissionPending {
            statusNotice = "Mikrofon izni isteniyor…"
        } else if let voice = error as? VoiceError, voice == .permissionDenied {
            statusNotice = "Mikrofon izni yok"
        } else {
            statusNotice = "Ses kaydı başlatılamadı"
        }
    }

    private func handleVoiceText(istek: String, metin: String) async {
        guard pendingVoiceRequests.remove(istek) != nil else { return }
        let text = metin.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !text.isEmpty else {
            statusNotice = "Ses anlaşılamadı"
            return
        }
        if canSendMessage {
            voiceDraft = nil
            await sendMessage(text)
        } else {
            voiceDraft = text
            statusNotice = modelState == .hazir ? "Görev sürüyor" : "Model kapalı"
        }
    }

    public func cancelActiveTask() async {
        guard let targetID = activeRequestID ?? pendingSubmissionRequestID,
              !isCancelingActiveTask,
              let transport = activeTransport else {
            return
        }
        isCancelingActiveTask = true
        if let idx = turnIndex(for: targetID) {
            turns[idx].status = .canceling
            // Close draft stream immediately so late chunks cannot modify it.
            turns[idx].draftText = ""
            turns[idx].draftStep = nil
        }
        if let approval = pendingApproval, approval.istek == targetID {
            consumedApprovalIDs.insert(approval.soru)
            pendingApproval = nil
        }
        Self.logger.notice("session_cancel_sent req=\(targetID, privacy: .public)")
        cancelWatchTask?.cancel()
        cancelWatchTask = Task { [weak self, cancelGrace] in
            try? await Task.sleep(for: cancelGrace)
            guard !Task.isCancelled else { return }
            await self?.forceCancel(targetID)
        }
        do {
            try await transport.send(.iptal(istek: targetID))
        } catch {
            cancelWatchTask?.cancel()
            if activeRequestID == targetID || pendingSubmissionRequestID == targetID {
                isCancelingActiveTask = false
                if let idx = turnIndex(for: targetID), !turns[idx].status.isTerminal {
                    turns[idx].status = .running
                }
            }
            statusNotice = "İptal komutu gönderilemedi."
        }
    }

    /// Arka plan iptali sonuçlandırmadı: süreci yeniden başlatır, sohbeti ekranda ve modelin bağlamında tutar.
    private func forceCancel(_ targetID: String) async {
        guard isCancelingActiveTask, (activeRequestID ?? pendingSubmissionRequestID) == targetID else { return }
        Self.logger.error("session_cancel_forced req=\(targetID, privacy: .public)")
        cancelWatchTask = nil  // connect() bu görevin içinde çalışır; kendini iptal etmesin
        if let idx = turnIndex(for: targetID) {
            turns[idx].status = .canceled
            turns[idx].finalResponse = "Durduruldu. Süren adım yanıt vermediği için arka plan yeniden başlatıldı. O adım kısmen uygulanmış olabilir; kontrol edin."
            for step in turns[idx].toolSteps.indices where turns[idx].toolSteps[step].state == .running {
                turns[idx].toolSteps[step].state = .failed
            }
        }
        connectionState = .connecting
        if pendingNewSessionAfterCancel {
            await connect()
            resetSessionForNewChat()
        } else {
            await reopen()
        }
    }

    @discardableResult
    public func respondToApproval(soru: String, kabul: Bool) async -> Bool {
        guard let current = pendingApproval,
              current.soru == soru,
              current.istek == activeRequestID,
              !current.isSubmitting,
              !consumedApprovalIDs.contains(soru),
              let transport = activeTransport else {
            return false
        }
        if ApprovalCountdown(receivedAt: current.receivedAt).expired(at: clock()) {
            return false
        }

        // Single-use approval ID consumed synchronously before awaiting I/O.
        consumedApprovalIDs.insert(soru)
        pendingApproval?.isSubmitting = true

        do {
            try await transport.send(.onay(istek: current.istek, soru: soru, kabul: kabul))
            if pendingApproval?.soru == soru {
                pendingApproval = nil
            }
            if activeRequestID == current.istek,
               let idx = turnIndex(for: current.istek),
               !isCancelingActiveTask,
               !turns[idx].status.isTerminal {
                turns[idx].status = .running
            }
            Self.logger.notice("session_approval_sent decision=\(kabul, privacy: .public)")
            return true
        } catch {
            if pendingApproval?.soru == soru {
                pendingApproval = nil
            }
            statusNotice = "Onay yanıtı arka plana iletilemedi."
            return false
        }
    }

    public func startNewSession() async {
        guard let transport = activeTransport else { return }
        sessionEpoch &+= 1
        openConversationToken &+= 1
        statusNotice = nil

        if isBusy {
            pendingNewSessionAfterCancel = true
            await cancelActiveTask()
            return
        }

        resetSessionForNewChat()
        let reqID = makeRequestID(prefix: "yeni")
        pendingUtilityRequests[reqID] = "yeni_ac"
        do {
            try await transport.send(.yeni(istek: reqID))
        } catch {
            pendingUtilityRequests.removeValue(forKey: reqID)
            statusNotice = "Yeni sohbet başlatılamadı."
        }
    }

    private func resetSessionForNewChat() {
        currentConversationID = UUID()
        storedTurns = []
        pendingVoiceRequests.removeAll()
        voiceDraft = nil
        turns.removeAll()
        isPrivateSession = false
        pendingApproval = nil
        freefallState = .idle
        statusNotice = nil
    }

    // MARK: - Memory Actions (Read / User-Controlled Retire & Update only)
    public func searchMemory(query: String? = nil, includeRetired: Bool? = nil) async {
        let q = (query ?? memoryQuery).trimmingCharacters(in: .whitespacesAndNewlines)
        if let query { memoryQuery = query }
        if let includeRetired { includeRetiredMemories = includeRetired }

        guard !q.isEmpty else {
            memoryResults = []
            hasSearchedMemory = false
            memoryFeedback = nil
            return
        }
        guard connectionState.isReady, !isBusy, let transport = activeTransport else {
            memoryFeedback = isBusy ? "Aktif görev tamamlandıktan sonra hafızada arama yapabilirsiniz." : "Arka plan bağlantısı hazır değil."
            return
        }

        isSearchingMemory = true
        memoryFeedback = nil
        let reqID = makeRequestID(prefix: "hafiza")
        pendingUtilityRequests[reqID] = "hafiza"
        do {
            try await transport.send(.hafiza(istek: reqID, sorgu: q, gecmis: includeRetiredMemories))
        } catch {
            pendingUtilityRequests.removeValue(forKey: reqID)
            isSearchingMemory = false
            memoryFeedback = "Hafıza sorgusu gönderilemedi."
        }
    }

    public func retireMemory(_ record: MemoryRecord) async {
        guard connectionState.isReady, !isBusy, !isMutatingMemory, let transport = activeTransport else {
            memoryFeedback = isBusy ? "Aktif görev çalışırken hafıza değiştirilemez." : "Bağlantı hazır değil."
            return
        }
        isMutatingMemory = true
        memoryFeedback = nil
        let reqID = makeRequestID(prefix: "hunut")
        pendingUtilityRequests[reqID] = "hafiza_unut"
        do {
            try await transport.send(.hafizaUnut(istek: reqID, konu: record.konu, bilgi: record.bilgi))
        } catch {
            pendingUtilityRequests.removeValue(forKey: reqID)
            isMutatingMemory = false
            memoryFeedback = "Kayıt geçmişe alınamadı."
        }
    }

    public func updateMemory(_ record: MemoryRecord, newText: String) async {
        let cleaned = newText.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !cleaned.isEmpty else {
            memoryFeedback = "Güncel bilgi boş olamaz."
            return
        }
        guard connectionState.isReady, !isBusy, !isMutatingMemory, let transport = activeTransport else {
            memoryFeedback = isBusy ? "Aktif görev çalışırken hafıza değiştirilemez." : "Bağlantı hazır değil."
            return
        }
        isMutatingMemory = true
        memoryFeedback = nil
        let reqID = makeRequestID(prefix: "hgunc")
        pendingUtilityRequests[reqID] = "hafiza_guncelle"
        do {
            try await transport.send(.hafizaGuncelle(
                istek: reqID,
                konu: record.konu,
                kategori: record.kategori,
                eskiBilgi: record.bilgi,
                yeniBilgi: cleaned
            ))
        } catch {
            pendingUtilityRequests.removeValue(forKey: reqID)
            isMutatingMemory = false
            memoryFeedback = "Kayıt güncellenemedi."
        }
    }

    // MARK: - Event Processing
    private func handleTransportOutput(_ output: TransportOutput) async {
        switch output {
        case .diagnostic(let diag):
            switch diag {
            case .malformedJSON, .oversizedLine:
                rejectedMalformedCount += 1
            case .rejectedMissingRequestID, .rejectedMissingApprovalID:
                rejectedMissingIDCount += 1
            case .unknownEvent:
                break
            }

        case .terminated(let exitCode):
            handleUnexpectedTermination(exitCode: exitCode)

        case .event(let event):
            await handleServerEvent(event)
        }
    }

    private func handleServerEvent(_ event: ServerEvent) async {
        // Any valid protocol response confirms the stdio bridge is alive.
        if case .connecting = connectionState {
            connectionState = .ready
            lastReadyAt = Date()
        }

        switch event {
        case .basladi(let istek):
            // Discard stale basladi if already closed or from a previous session epoch.
            guard !closedRequestIDs.contains(istek) else { return }
            if let reqEpoch = requestEpochs[istek], reqEpoch != sessionEpoch {
                return
            }
            if requestEpochs[istek] == nil {
                requestEpochs[istek] = sessionEpoch
            }
            let prompt: String
            if pendingSubmissionRequestID == istek, let stored = pendingSubmissionPrompt {
                prompt = stored
            } else {
                prompt = pendingSubmissionPrompt ?? ""
            }
            pendingSubmissionRequestID = nil
            pendingSubmissionPrompt = nil
            activeRequestID = istek
            isCancelingActiveTask = false
            turns.append(ConversationTurn(
                requestID: istek,
                userPrompt: prompt,
                status: .running
            ))

        case .durum(let istek, let olay, let adim, let profil, let ekranSonucu):
            guard istek == activeRequestID, !closedRequestIDs.contains(istek) else { return }
            if let idx = turnIndex(for: istek) {
                if let adim { turns[idx].currentStepNumber = adim }
                if let profil { turns[idx].activeProfile = profil }
                turns[idx].activity = olay == "yedek_aciliyor" ? "Qwen4 başlatılıyor…" : nil
            }
            if olay == "arac", ekranSonucu == "kullanici_devraldi" {
                freefallState = .userTookControl
            }

        case .adimNotu(let istek, let ekran):
            guard istek == activeRequestID, !closedRequestIDs.contains(istek) else { return }
            if ekran, case .idle = freefallState {
                freefallState = .active(app: nil, readOnly: false, driveMode: true)
            }

        case .arac(let istek, let ad, let uygulama, let sadeceOku, let surus):
            guard istek == activeRequestID, !closedRequestIDs.contains(istek), !isCancelingActiveTask else { return }
            if let idx = turnIndex(for: istek) {
                turns[idx].activity = nil
                // Close any intermediate step draft once the model transitions to tool execution.
                turns[idx].draftText = ""
                turns[idx].draftStep = nil
                turns[idx].toolSteps.append(ToolStepItem(
                    name: ad,
                    targetApp: uygulama,
                    readOnly: sadeceOku,
                    state: .running
                ))
            }
            if ad == "bilgisayar" || ad == "ekran_oku" {
                freefallState = .active(app: uygulama, readOnly: sadeceOku || ad == "ekran_oku", driveMode: surus)
            }

        case .aracSonuc(let istek, let ad, let ok, let dogrulandi, let sure):
            guard istek == activeRequestID, !closedRequestIDs.contains(istek) else { return }
            if let idx = turnIndex(for: istek),
               let stepIdx = turns[idx].toolSteps.lastIndex(where: { $0.name == ad && $0.state == .running }) {
                let resolvedState: ToolStepState
                if !ok {
                    resolvedState = .failed
                } else if dogrulandi == true {
                    resolvedState = .verified
                } else if dogrulandi == false {
                    resolvedState = .unverified
                } else {
                    resolvedState = .completed
                }
                turns[idx].activity = nil
                turns[idx].toolSteps[stepIdx].state = resolvedState
                turns[idx].toolSteps[stepIdx].durationSeconds = sure
            }
            if (ad == "bilgisayar" || ad == "ekran_oku"), case .active = freefallState {
                freefallState = .idle
            }

        case .taslak(let istek, _, let adim, let metin):
            // Ignore late draft chunks after cancel, completion, or session reset.
            guard istek == activeRequestID,
                  !isCancelingActiveTask,
                  !closedRequestIDs.contains(istek),
                  requestEpochs[istek] == sessionEpoch else {
                return
            }
            if let idx = turnIndex(for: istek) {
                turns[idx].activity = nil
                if turns[idx].draftStep != adim {
                    turns[idx].draftStep = adim
                    turns[idx].draftText = metin
                } else {
                    turns[idx].draftText += metin
                }
            }

        case .onay(let istek, let soru, let baslik, let ayrinti):
            // Reject stale, mismatched, duplicate, or already-consumed approval IDs.
            guard istek == activeRequestID,
                  !isCancelingActiveTask,
                  !closedRequestIDs.contains(istek),
                  !consumedApprovalIDs.contains(soru) else {
                Self.logger.warning("session_approval_rejected reason=invalid_or_stacked")
                return
            }
            if let old = pendingApproval {
                // Süresi dolmuş kart hâlâ görünüyorsa aynı görevin yeni onayı onun yerini alır.
                guard old.istek == istek, !old.isSubmitting,
                      ApprovalCountdown(receivedAt: old.receivedAt).expired(at: clock()) else {
                    Self.logger.warning("session_approval_rejected reason=invalid_or_stacked")
                    return
                }
                consumedApprovalIDs.insert(old.soru)
            }
            pendingApproval = PendingApproval(istek: istek, soru: soru, baslik: baslik, ayrinti: ayrinti, receivedAt: clock())
            if let idx = turnIndex(for: istek) {
                turns[idx].status = .waitingApproval
            }

        case .sonuc(let istek, let gorev, let durum, let yanit, let kanit, let sure, let ekranSonucu, let hassas, let teslim, let devam):
            guard !closedRequestIDs.contains(istek) else { return }
            closedRequestIDs.insert(istek)

            let matchesActive = (istek == activeRequestID || istek == pendingSubmissionRequestID)
            if matchesActive {
                activeRequestID = nil
                pendingSubmissionRequestID = nil
                pendingSubmissionPrompt = nil
                isCancelingActiveTask = false
            }

            if let approval = pendingApproval, approval.istek == istek {
                consumedApprovalIDs.insert(approval.soru)
                pendingApproval = nil
            }

            let resolvedOutcome = TaskOutcomeStatus.fromBackend(
                durum: durum,
                kanit: kanit,
                ekranSonucu: ekranSonucu
            )

            if ekranSonucu == "kullanici_devraldi" {
                freefallState = .userTookControl
            } else if case .active = freefallState {
                freefallState = .idle
            }

            let reqEpoch = requestEpochs.removeValue(forKey: istek)
            if (reqEpoch == nil || reqEpoch == sessionEpoch), let idx = turnIndex(for: istek) {
                turns[idx].draftText = ""
                turns[idx].draftStep = nil
                turns[idx].finalResponse = yanit
                turns[idx].status = resolvedOutcome
                turns[idx].rawDurum = durum
                turns[idx].gorev = gorev
                turns[idx].kanit = kanit
                turns[idx].files = teslim
                turns[idx].resumable = devam
                turns[idx].durationSeconds = sure
                // Close any lingering running tool steps cleanly on terminal outcome.
                for sIdx in turns[idx].toolSteps.indices where turns[idx].toolSteps[sIdx].state == .running {
                    turns[idx].toolSteps[sIdx].state = (resolvedOutcome == .completed || resolvedOutcome == .completedVerified) ? .completed : .failed
                }
                archiveTurn(turns[idx], answer: yanit, hassas: hassas)
            }

            if systemHealth?.cloud == true { await refreshSystemStatus() }  // kredi, anahtar ve bağlantı durumu görevle değişir

            // If user requested New Session while task was running, now safely send `.yeni`.
            if pendingNewSessionAfterCancel, let transport = activeTransport {
                pendingNewSessionAfterCancel = false
                let reqID = makeRequestID(prefix: "yeni")
                pendingUtilityRequests[reqID] = "yeni"
                do {
                    try await transport.send(.yeni(istek: reqID))
                } catch {
                    pendingUtilityRequests.removeValue(forKey: reqID)
                }
            }

        case .geriAlindi(let istek, _, let veriler):
            let sonuc = pendingUndos[istek].flatMap { p in veriler.first { $0.path == p.path } }
            finishUndo(istek, sonuc?.ok == true ? .done : .failed(sonuc?.reason ?? "Bu işin kaydı artık yok."))

        case .gecmis(let istek, let veriler, let ozel):
            pendingUtilityRequests.removeValue(forKey: istek)
            isPrivateSession = ozel
            if turns.isEmpty && !veriler.isEmpty {
                hydrateTurnsFromHistory(veriler)
            }

        case .hafiza(let istek, let veriler):
            pendingUtilityRequests.removeValue(forKey: istek)
            isSearchingMemory = false
            hasSearchedMemory = true
            memoryResults = veriler

        case .hafizaSonuc(let istek, let result):
            pendingUtilityRequests.removeValue(forKey: istek)
            isMutatingMemory = false
            switch result.durum {
            case "gecmise_alindi":
                memoryFeedback = "Kayıt geçmişe alındı."
                await searchMemory()
            case "guncellendi":
                memoryFeedback = result.dogrulandi == true ? "Kayıt güncellendi ve doğrulandı." : "Kayıt güncellendi."
                await searchMemory()
            case "zaten_gecmiste":
                memoryFeedback = "Bu kayıt zaten geçmişte."
                await searchMemory()
            case "zaten_kayitli":
                memoryFeedback = "Bilgi zaten güncel."
            case "reddedildi":
                memoryFeedback = result.neden ?? "İşlem güvenlik süzgeci tarafından reddedildi."
            default:
                memoryFeedback = result.hata ?? "Hafıza işlemi tamamlanamadı (\(result.durum))."
            }

        case .gecmisYuklendi(let istek, _):
            pendingUtilityRequests.removeValue(forKey: istek)

        case .bugun(let istek, let ozet):
            pendingUtilityRequests.removeValue(forKey: istek)
            todaySummary = ozet
            isLoadingToday = false
            todayFailed = false

        case .yeni(let istek):
            // Sohbet açılırken veya yeni sohbet yerelde temizlenirken gönderilen `yeni` durumu zaten kurulmuştur.
            if pendingUtilityRequests.removeValue(forKey: istek) == "yeni_ac" { return }
            if isBusy { return }
            resetSessionForNewChat()

        case .sistemDurumu(let istek, let status):
            pendingUtilityRequests.removeValue(forKey: istek)
            systemHealth = status
            applyModelHealth(status)

        case .modelBaslat(let istek):
            pendingUtilityRequests.removeValue(forKey: istek)

        case .modelAyar(let istek, let ayar):
            pendingUtilityRequests.removeValue(forKey: istek)
            guard istek == modelSettingsRequest else { return }
            modelSettings = ayar

        case .modelListesi(let istek, _, let modeller):
            pendingUtilityRequests.removeValue(forKey: istek)
            guard istek == modelListRequest else { return }  // başka sağlayıcıya geçildi
            isLoadingModels = false
            modelList = modeller

        case .modelSecildi(let istek, let secim):
            pendingUtilityRequests.removeValue(forKey: istek)
            isChoosingModel = false
            modelFeedback = ModelFeedback(text: secim.summary, isError: false)
            await loadModelSettings()
            await refreshSystemStatus()

        case .sesMetin(let istek, let metin):
            await handleVoiceText(istek: istek, metin: metin)

        case .hata(let istek, let kod, let neden):
            pendingVoiceRequests.remove(istek)
            if pendingUndos[istek] != nil {
                finishUndo(istek, .failed("Şu an yapılamadı; yeniden deneyin."))
                return
            }
            let utility = pendingUtilityRequests.removeValue(forKey: istek)
            if utility == "model_baslat" {
                modelStartRequestedAt = nil
                modelState = .kapali
            }
            if let utility, ["model_ayar", "model_listesi", "model_sec", "model_anahtar_sil"].contains(utility) {
                if utility == "model_sec" { isChoosingModel = false }
                if (utility == "model_ayar" || utility == "model_anahtar_sil"), istek == modelSettingsRequest { modelSettingsRequest = nil }
                if istek == modelListRequest { isLoadingModels = false }
                if utility != "model_listesi" || istek == modelListRequest {
                    modelFeedback = ModelFeedback(text: neden ?? Self.humanErrorTR(for: kod), isError: true)
                }
                return
            }
            if utility == "bugun" {
                isLoadingToday = false
                todayFailed = true
                return
            }
            if pendingSubmissionRequestID == istek {
                pendingSubmissionRequestID = nil
                pendingSubmissionPrompt = nil
                isCancelingActiveTask = false
                pendingNewSessionAfterCancel = false
            }
            if utility == "hafiza" { isSearchingMemory = false }
            if utility == "hafiza_unut" || utility == "hafiza_guncelle" { isMutatingMemory = false }
            statusNotice = Self.humanErrorTR(for: kod)
        }
    }

    /// Yarım iş ve bekleyen geri alma yalnız eski arka plan sürecinin belleğindeydi.
    private func forgetBackendState() {
        for id in Array(pendingUndos.keys) { finishUndo(id, .failed("Arka plan bağlantısı kesildi.")) }
        for i in turns.indices { turns[i].resumable = false }
    }

    private func handleUnexpectedTermination(exitCode: Int32) {
        forgetBackendState()
        if let activeID = activeRequestID ?? pendingSubmissionRequestID {
            closedRequestIDs.insert(activeID)
            if let idx = turnIndex(for: activeID) {
                turns[idx].draftText = ""
                turns[idx].draftStep = nil
                turns[idx].status = .error
                if turns[idx].finalResponse.isEmpty {
                    turns[idx].finalResponse = "Arka plan süreci beklenmedik biçimde kapandı. Önceden başlayan bir işlem varsa hedef sistemde kontrol edin."
                }
            }
        }
        if let approval = pendingApproval {
            consumedApprovalIDs.insert(approval.soru)
            pendingApproval = nil
        }
        activeRequestID = nil
        pendingSubmissionRequestID = nil
        pendingSubmissionPrompt = nil
        isCancelingActiveTask = false
        pendingNewSessionAfterCancel = false
        isSearchingMemory = false
        isMutatingMemory = false
        freefallState = .idle
        pendingUtilityRequests.removeAll()
        isLoadingToday = false
        isLoadingModels = false
        isChoosingModel = false
        modelPollTask?.cancel()
        modelPollTask = nil
        modelWatchTask?.cancel()
        modelWatchTask = nil

        if let ready = lastReadyAt, Date().timeIntervalSince(ready) > 120 {
            autoReconnectUsed = false
        }
        if !autoReconnectUsed {
            autoReconnectUsed = true
            Self.logger.notice("session_auto_reconnect")
            lastReadyAt = nil  // Yeni süreç ilk olayını almadan çökerse bütçe yeniden kazanılmaz.
            connectionState = .connecting
            Task { [weak self] in await self?.reopen() }
            return
        }
        connectionState = .disconnected(reason: "Arka plan süreci kapandı (kod: \(exitCode)). Yeniden bağlanarak devam edebilirsiniz.")
    }

    @discardableResult
    private func stopCurrentTransport(markDisconnected: Bool) async -> UInt64 {
        connectionToken &+= 1
        let token = connectionToken
        sessionEpoch &+= 1
        openConversationToken &+= 1
        modelPollTask?.cancel()
        modelPollTask = nil
        modelWatchTask?.cancel()
        modelWatchTask = nil
        cancelWatchTask?.cancel()
        cancelWatchTask = nil
        listenerTask?.cancel()
        listenerTask = nil
        resetInFlightState()
        if let transport = activeTransport {
            activeTransport = nil
            await transport.shutdown()
        }
        if markDisconnected {
            connectionState = .disconnected(reason: "Bağlantı kapatıldı.")
        }
        return token
    }

    private func resetInFlightState() {
        if let activeID = activeRequestID ?? pendingSubmissionRequestID {
            closedRequestIDs.insert(activeID)
        }
        for idx in turns.indices where !turns[idx].status.isTerminal {
            turns[idx].draftText = ""
            turns[idx].draftStep = nil
            turns[idx].status = .error
        }
        if let approval = pendingApproval {
            consumedApprovalIDs.insert(approval.soru)
            pendingApproval = nil
        }
        activeRequestID = nil
        pendingSubmissionRequestID = nil
        pendingSubmissionPrompt = nil
        isCancelingActiveTask = false
        pendingNewSessionAfterCancel = false
        pendingUtilityRequests.removeAll()
        pendingVoiceRequests.removeAll()
        isLoadingToday = false
        isSearchingMemory = false
        isMutatingMemory = false
        isLoadingModels = false
        isChoosingModel = false
        modelListRequest = nil
        modelSettingsRequest = nil
        freefallState = .idle
    }

    private func turnIndex(for requestID: String) -> Int? {
        turns.lastIndex(where: { $0.requestID == requestID })
    }

    private func hydrateTurnsFromHistory(_ entries: [HistoryEntry]) {
        var rebuilt: [ConversationTurn] = []
        var pendingUser: String?
        var counter = 0
        for entry in entries {
            if entry.role == "user" {
                if let prev = pendingUser {
                    counter += 1
                    rebuilt.append(ConversationTurn(
                        requestID: "hist-\(counter)",
                        userPrompt: prev,
                        finalResponse: "",
                        status: .answered
                    ))
                }
                pendingUser = entry.content
            } else if entry.role == "assistant" {
                counter += 1
                rebuilt.append(ConversationTurn(
                    requestID: "hist-\(counter)",
                    userPrompt: pendingUser ?? "",
                    finalResponse: entry.content,
                    status: .answered
                ))
                pendingUser = nil
            }
        }
        turns = rebuilt
    }

    private func makeRequestID(prefix: String) -> String {
        let short = UUID().uuidString.replacingOccurrences(of: "-", with: "").prefix(12).lowercased()
        return "\(prefix)-\(short)"
    }

    private static func humanErrorTR(for kod: String) -> String {
        switch kod {
        case "mesgul_veya_gecersiz_kimlik":
            return "Başka bir görev etkin ya da istek kimliği geçersiz."
        case "cok_uzun":
            return "Gönderilen ileti boyut sınırını aştı."
        case "gecersiz_json":
            return "Protokol satırı ayrıştırılamadı."
        case "model_baslatilamadi":
            return "Model başlatılamadı."
        case "model_seciliyor":
            return "Model değiştirilirken görev başlatılamaz."
        case "ses_yolu", "ses_hatasi":
            return "Ses yazıya dökülemedi."
        default:
            return "Arka plan hatası: \(kod)"
        }
    }
}
