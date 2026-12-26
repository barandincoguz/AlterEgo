import Foundation
import Testing
@testable import AlterEgoCore

private func waitUntil(
    timeoutSeconds: Double = 2.0,
    condition: @MainActor () -> Bool
) async -> Bool {
    let deadline = Date().addingTimeInterval(timeoutSeconds)
    while Date() < deadline {
        if await condition() {
            return true
        }
        try? await Task.sleep(for: .milliseconds(10))
    }
    return await condition()
}

private actor ControllableTransport: StdioTransportProtocol {
    var sentCommands: [ClientCommand] = []
    private var continuation: AsyncStream<TransportOutput>.Continuation?
    private var sendHook: (@Sendable (ClientCommand) async throws -> Void)?

    func setSendHook(_ hook: (@Sendable (ClientCommand) async throws -> Void)?) {
        sendHook = hook
    }

    func start() async throws -> AsyncStream<TransportOutput> {
        AsyncStream<TransportOutput>(bufferingPolicy: .unbounded) { cont in
            self.continuation = cont
        }
    }

    func send(_ command: ClientCommand) async throws {
        sentCommands.append(command)
        if let hook = sendHook {
            try await hook(command)
        }
    }

    func shutdown() async {
        continuation?.finish()
    }

    func emit(_ output: TransportOutput) {
        continuation?.yield(output)
    }

    func recordedCommands() -> [ClientCommand] {
        sentCommands
    }
}

private final class SendGate: @unchecked Sendable {
    private let lock = NSLock()
    private var continuations: [String: CheckedContinuation<Void, Error>] = [:]
    private var waiters: [String: CheckedContinuation<Void, Never>] = [:]
    private var reached: Set<String> = []

    func wait(key: String) async throws {
        try await withCheckedThrowingContinuation { cont in
            lock.lock()
            continuations[key] = cont
            reached.insert(key)
            let waiter = waiters.removeValue(forKey: key)
            lock.unlock()
            waiter?.resume()
        }
    }

    func waitUntilReached(key: String) async {
        await withCheckedContinuation { cont in
            lock.lock()
            if reached.contains(key) {
                lock.unlock()
                cont.resume()
            } else {
                waiters[key] = cont
                lock.unlock()
            }
        }
    }

    func resume(key: String, error: Error? = nil) {
        lock.lock()
        let cont = continuations.removeValue(forKey: key)
        lock.unlock()
        if let error {
            cont?.resume(throwing: error)
        } else {
            cont?.resume()
        }
    }
}

private actor OnceFlag {
    private var tripped = false
    func take() -> Bool {
        if tripped { return false }
        tripped = true
        return true
    }
}

private actor ShutdownGateTransport: StdioTransportProtocol {
    private let gate: SendGate
    private var continuation: AsyncStream<TransportOutput>.Continuation?
    private var pauseShutdown: Bool
    private(set) var startCount = 0

    init(gate: SendGate, pauseShutdown: Bool = true) {
        self.gate = gate
        self.pauseShutdown = pauseShutdown
    }

    func start() async throws -> AsyncStream<TransportOutput> {
        startCount += 1
        return AsyncStream<TransportOutput>(bufferingPolicy: .unbounded) { cont in
            self.continuation = cont
        }
    }

    func send(_ command: ClientCommand) async throws {}

    func shutdown() async {
        if pauseShutdown {
            pauseShutdown = false
            try? await gate.wait(key: "shutdown")
        }
        continuation?.finish()
    }
}

private final class TransportBox: @unchecked Sendable {
    private let lock = NSLock()
    private var items: [any StdioTransportProtocol]
    private(set) var createdCount = 0
    init(_ items: [any StdioTransportProtocol]) {
        self.items = items
    }
    func next() -> any StdioTransportProtocol {
        lock.lock()
        defer { lock.unlock() }
        createdCount += 1
        return items.removeFirst()
    }
}

@Suite("Batch 6 Regression Tests")
struct Batch6RegressionTests {
    @MainActor
    private func makeReadyStore(transport: ControllableTransport = ControllableTransport()) async -> (SessionStore, ControllableTransport) {
        let store = SessionStore { transport }
        await store.connect()
        await transport.emit(.event(.gecmis(istek: "init-1", veriler: [], ozel: false)))
        #expect(await waitUntil { store.connectionState.isReady })
        return (store, transport)
    }

    @Test("BUG-03: StderrLogTail splits on 0x0A before UTF-8 decoding and uses 0700 dir / 0600 file")
    func stderrLogTailHandlesSplitMultibyteUTF8AndPermissions() throws {
        let dir = FileManager.default.temporaryDirectory
            .appendingPathComponent("ya-b6-log-\(UUID().uuidString)")
        defer { try? FileManager.default.removeItem(at: dir) }
        let url = dir.appendingPathComponent("ui-backend.log")
        let tail = StderrLogTail(url: url, maxLines: 10)

        let line = "İstanbul şöförü ğüşıöç\n"
        let bytes = Array(line.utf8)
        // Index 1 is inside the 2-byte UTF-8 sequence for 'İ' (0xC4 0xB0).
        let first = Data(bytes[0..<1])
        let second = Data(bytes[1..<bytes.count])
        tail.append(first)
        tail.append(second)

        let text = try String(contentsOf: url, encoding: .utf8)
        #expect(!text.contains("\u{FFFD}"))
        #expect(text == line)

        let dirPerms = try FileManager.default.attributesOfItem(atPath: dir.path)[.posixPermissions] as? Int
        let filePerms = try FileManager.default.attributesOfItem(atPath: url.path)[.posixPermissions] as? Int
        #expect(dirPerms == 0o700)
        #expect(filePerms == 0o600)
    }

    @Test("BUG-01/02: SubprocessStdioTransport delivers ordered JSONL lines before terminated")
    func subprocessTransportDeliversOrderedLinesBeforeTerminated() async throws {
        let home = FileManager.default.temporaryDirectory.appendingPathComponent("ya-gunluk-\(UUID().uuidString)")
        try FileManager.default.createDirectory(at: home, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: home) }
        let count = 200
        let script = """
        i=1
        while [ "$i" -le \(count) ]; do
          printf '{"tur":"yeni","istek":"seq-%d"}\\n' "$i"
          i=$((i + 1))
        done
        printf 'hata izi: İstanbul\\n' >&2
        """
        let transport = SubprocessStdioTransport(
            executableURL: URL(fileURLWithPath: "/bin/sh"),
            arguments: ["-c", script],
            environmentOverrides: ["ALTEREGO_EV": home.path]
        )
        let stream = try await transport.start()
        var received: [String] = []
        var sawTerminated = false
        var terminatedCode: Int32?

        for await output in stream {
            switch output {
            case .event(.yeni(let istek)):
                #expect(!sawTerminated)
                received.append(istek)
            case .terminated(let code):
                sawTerminated = true
                terminatedCode = code
            case .diagnostic(let d):
                Issue.record("Unexpected diagnostic: \(d)")
            case .event(let e):
                Issue.record("Unexpected event: \(e)")
            }
        }

        let expected = (1...count).map { "seq-\($0)" }
        #expect(received == expected)
        #expect(sawTerminated)
        #expect(terminatedCode == 0)
        // Günlük arka planın veri klasörüne yazılır: başka klasörle çalışan süreç (testler) kullanıcının çökme kaydını ezmez.
        let log = try String(contentsOf: home.appendingPathComponent("ui-backend.log"), encoding: .utf8)
        #expect(log.contains("hata izi: İstanbul"))
    }

    @Test("BUG-01/02: SubprocessStdioTransport does not crash with SIGPIPE when sending after exit")
    func subprocessTransportIgnoresSIGPIPEOnSendAfterExit() async throws {
        let transport = SubprocessStdioTransport(
            executableURL: URL(fileURLWithPath: "/bin/sh"),
            arguments: ["-c", "exit 0"],
            environmentOverrides: ["ALTEREGO_EV": FileManager.default.temporaryDirectory.path]
        )
        let stream = try await transport.start()
        for await _ in stream {}
        do {
            try await transport.send(.yeni(istek: "after-exit"))
            Issue.record("Expected send after exit to throw")
        } catch TransportError.notRunning, TransportError.writeFailed {
            // Expected safe failure without SIGPIPE crash
        }
    }

    @Test("BUG-04: StdioDecoder recognizes model_baslat event instead of unknownEvent")
    func decoderHandlesModelBaslat() {
        let data = Data(#"{"tur":"model_baslat","istek":"m1"}"#.utf8)
        let result = StdioDecoder.decode(lineData: data)
        if case .unknownEvent = result {
            Issue.record("model_baslat should not decode as unknownEvent")
        }
        if case .event(let event) = result {
            #expect(event.typeLabel == "model_baslat")
            #expect(event.requestID == "m1")
        } else {
            Issue.record("Expected decoded model_baslat event, got \(result)")
        }
    }

    @Test("BUG-05: reconnect ignores stale transport events and resets in-flight state")
    @MainActor func reconnectIgnoresStaleListenerAndResetsState() async {
        let first = ControllableTransport()
        let second = ControllableTransport()
        let box = TransportBox([first, second])
        let store = SessionStore { box.next() }

        await store.connect()
        await first.emit(.event(.gecmis(istek: "init-1", veriler: [], ozel: false)))
        #expect(await waitUntil { store.connectionState.isReady })

        _ = await store.sendMessage("Uzun iş")
        guard case .sohbet(let reqID, _)? = await first.recordedCommands().last else {
            Issue.record("Expected sohbet")
            return
        }
        await first.emit(.event(.basladi(istek: reqID)))
        await first.emit(.event(.arac(istek: reqID, ad: "bilgisayar", uygulama: "Notes", sadeceOku: false, surus: true)))
        await first.emit(.event(.onay(istek: reqID, soru: "q1", baslik: "Sil", ayrinti: "dosya")))
        #expect(await waitUntil { store.pendingApproval?.soru == "q1" })

        await store.refreshToday()
        await store.chooseModel(ModelChoice(provider: "openrouter", model: "a", address: "", noRetention: true, fallback: true, key: nil))
        #expect(store.isLoadingToday)
        // isChoosingModel is blocked while isBusy, verify via direct state after checking busy flow
        await store.reconnect()

        #expect(store.pendingApproval == nil)
        #expect(store.freefallState == .idle)
        #expect(!store.isLoadingToday)
        #expect(!store.isSearchingMemory)
        #expect(!store.isMutatingMemory)
        #expect(!store.isLoadingModels)
        #expect(!store.isChoosingModel)
        #expect(store.turns.first?.status == .error)

        // Now connect second transport and emit stale event from FIRST transport.
        await second.emit(.event(.gecmis(istek: "init-2", veriler: [], ozel: false)))
        #expect(await waitUntil { store.connectionState.isReady })

        let turnsBefore = store.turns.count
        await first.emit(.event(.basladi(istek: "stale-req")))
        await first.emit(.event(.sistemDurumu(istek: "stale-s", status: SystemHealthStatus(
            omlx: false, model: "StaleModel", freefall: false, ocr: false, whisper: false, google: .kapali
        ))))
        try? await Task.sleep(for: .milliseconds(50))

        #expect(store.turns.count == turnsBefore)
        #expect(store.systemHealth?.model != "StaleModel")
    }

    @Test("BUG-06: loadModels tracks requestID before await and ignores failed stale request")
    @MainActor func loadModelsStaleErrorDoesNotClobberNewer() async {
        let (store, transport) = await makeReadyStore()
        let gate = SendGate()
        await transport.setSendHook { cmd in
            if case .modelListesi(_, let sorgu) = cmd, sorgu.provider == "openrouter" {
                try await gate.wait(key: "openrouter")
            }
        }

        let firstTask = Task {
            await store.loadModels(provider: "openrouter")
        }
        await gate.waitUntilReached(key: "openrouter")

        await store.loadModels(provider: "deepseek")
        guard case .modelListesi(let deepseekReq, _)? = await transport.recordedCommands().last else {
            Issue.record("Expected deepseek model_listesi")
            return
        }
        #expect(store.isLoadingModels)

        gate.resume(key: "openrouter", error: TransportError.writeFailed)
        await firstTask.value

        #expect(store.isLoadingModels)
        #expect(store.modelFeedback == nil)

        await transport.emit(.event(.modelListesi(
            istek: deepseekReq,
            saglayici: "deepseek",
            modeller: [ModelInfo(id: "deepseek-flash", name: "Flash", tools: true, image: true, context: 100_000, price: nil, noRetention: true)]
        )))
        #expect(await waitUntil { !store.isLoadingModels && store.modelList.map(\.id) == ["deepseek-flash"] })
    }

    @Test("BUG-06: loadModelSettings ignores stale response")
    @MainActor func loadModelSettingsIgnoresStale() async {
        let (store, transport) = await makeReadyStore()
        await store.loadModelSettings()
        guard case .modelAyar(let oldReq)? = await transport.recordedCommands().last else {
            Issue.record("Expected first model_ayar")
            return
        }
        await store.loadModelSettings()
        guard case .modelAyar(let newReq)? = await transport.recordedCommands().last else {
            Issue.record("Expected second model_ayar")
            return
        }

        let oldSettings = ModelSettings(
            selection: ModelSelection(provider: "yerel", title: "Yerel", model: "old", address: "", noRetention: true, fallback: true, cloud: false, drivesScreen: true, summary: "old"),
            providers: []
        )
        let newSettings = ModelSettings(
            selection: ModelSelection(provider: "openrouter", title: "OR", model: "new", address: "", noRetention: true, fallback: true, cloud: true, drivesScreen: true, summary: "new"),
            providers: []
        )

        await transport.emit(.event(.modelAyar(istek: newReq, ayar: newSettings)))
        #expect(await waitUntil { store.modelSettings?.selection.model == "new" })

        await transport.emit(.event(.modelAyar(istek: oldReq, ayar: oldSettings)))
        try? await Task.sleep(for: .milliseconds(50))
        #expect(store.modelSettings?.selection.model == "new")
    }

    @Test("BUG-07: respondToApproval does not resurrect a terminal turn to running")
    @MainActor func respondToApprovalDoesNotResurrectTerminalTurn() async {
        let (store, transport) = await makeReadyStore()
        let gate = SendGate()
        await transport.setSendHook { cmd in
            if case .onay = cmd {
                try await gate.wait(key: "onay")
            }
        }

        _ = await store.sendMessage("Dosya sil")
        guard case .sohbet(let reqID, _)? = await transport.recordedCommands().last else {
            Issue.record("Expected sohbet")
            return
        }
        await transport.emit(.event(.basladi(istek: reqID)))
        await transport.emit(.event(.onay(istek: reqID, soru: "s1", baslik: "Sil", ayrinti: "x")))
        #expect(await waitUntil { store.pendingApproval?.soru == "s1" })

        let approvalTask = Task {
            await store.respondToApproval(soru: "s1", kabul: true)
        }
        await gate.waitUntilReached(key: "onay")

        await transport.emit(.event(.sonuc(istek: reqID, gorev: "g1", durum: "iptal", yanit: "İptal", kanit: "yok", sure: 0.1, ekranSonucu: nil)))
        #expect(await waitUntil { store.turns.last?.status == .canceled })

        gate.resume(key: "onay")
        _ = await approvalTask.value

        #expect(store.turns.last?.status == .canceled)
    }

    @Test("BUG-08: cancelActiveTask resets isCanceling on send error and hata scopes memory flags")
    @MainActor func cancelErrorAndScopedMemoryErrors() async {
        let (store, transport) = await makeReadyStore()
        await transport.setSendHook { cmd in
            if case .iptal = cmd {
                throw TransportError.writeFailed
            }
        }

        _ = await store.sendMessage("Uzun")
        guard case .sohbet(let reqID, _)? = await transport.recordedCommands().last else {
            Issue.record("Expected sohbet")
            return
        }
        await transport.emit(.event(.basladi(istek: reqID)))
        #expect(await waitUntil { store.turns.count == 1 })

        await store.cancelActiveTask()
        #expect(!store.isCanceling)
        #expect(store.turns.last?.status == .running)

        // Finish task, then test scoped memory error handling.
        await transport.setSendHook(nil)
        await transport.emit(.event(.sonuc(istek: reqID, gorev: "g", durum: "yanit", yanit: "ok", kanit: nil, sure: 0.1, ekranSonucu: nil)))
        #expect(await waitUntil { !store.isBusy })

        await store.searchMemory(query: "tercih")
        guard case .hafiza(let searchReq, _, _)? = await transport.recordedCommands().last else {
            Issue.record("Expected hafiza")
            return
        }
        let rec = MemoryRecord(konu: "k", kategori: "cat", bilgi: "b", tarih: "2026-01-01", gecerli: true)
        await store.retireMemory(rec)
        guard case .hafizaUnut(let retireReq, _, _)? = await transport.recordedCommands().last else {
            Issue.record("Expected hafiza_unut")
            return
        }
        #expect(store.isSearchingMemory)
        #expect(store.isMutatingMemory)

        // Unrelated error must not clear memory flags.
        await transport.emit(.event(.hata(istek: "baska", kod: "gecersiz_json")))
        try? await Task.sleep(for: .milliseconds(40))
        #expect(store.isSearchingMemory)
        #expect(store.isMutatingMemory)

        // Search error clears only isSearchingMemory.
        await transport.emit(.event(.hata(istek: searchReq, kod: "hafiza_hata")))
        #expect(await waitUntil { !store.isSearchingMemory })
        #expect(store.isMutatingMemory)

        // Retire error clears isMutatingMemory.
        await transport.emit(.event(.hata(istek: retireReq, kod: "hafiza_hata")))
        #expect(await waitUntil { !store.isMutatingMemory })
    }

    @Test("BUG-09: startNewSession clears immediately when idle and ignores delayed yeni echo")
    @MainActor func startNewSessionClearsImmediatelyAndIgnoresEcho() async {
        let (store, transport) = await makeReadyStore()
        _ = await store.sendMessage("Merhaba")
        guard case .sohbet(let firstReq, _)? = await transport.recordedCommands().last else {
            Issue.record("Expected sohbet")
            return
        }
        await transport.emit(.event(.basladi(istek: firstReq)))
        await transport.emit(.event(.sonuc(istek: firstReq, gorev: "g1", durum: "yanit", yanit: "Selam", kanit: nil, sure: 0.1, ekranSonucu: nil)))
        #expect(await waitUntil { !store.isBusy && store.turns.count == 1 })

        let oldConvID = store.currentConversationID
        await store.startNewSession()
        #expect(store.turns.isEmpty)
        #expect(store.currentConversationID != oldConvID)

        guard case .yeni(let yeniReq)? = await transport.recordedCommands().last else {
            Issue.record("Expected yeni command")
            return
        }

        // User sends a new message before delayed `.yeni` echo arrives.
        _ = await store.sendMessage("Yeni mesaj")
        guard case .sohbet(let secondReq, _)? = await transport.recordedCommands().last else {
            Issue.record("Expected second sohbet")
            return
        }
        await transport.emit(.event(.basladi(istek: secondReq)))
        #expect(await waitUntil { store.turns.count == 1 })

        // Delayed echo from earlier startNewSession must NOT wipe the new turn.
        await transport.emit(.event(.yeni(istek: yeniReq)))
        try? await Task.sleep(for: .milliseconds(50))
        #expect(store.turns.count == 1)
    }

    @Test("BUG-11: rapid openConversation calls do not interleave stale gecmis_yukle")
    @MainActor func openConversationPreventsInterleaving() async throws {
        let dir = FileManager.default.temporaryDirectory
            .appendingPathComponent("ya-b6-arch-\(UUID().uuidString)")
        defer { try? FileManager.default.removeItem(at: dir) }
        let archive = ConversationArchive(directory: dir)
        let conv1 = StoredConversation(turns: [StoredTurn(prompt: "bir", answer: "yanit1")])
        let conv2 = StoredConversation(turns: [StoredTurn(prompt: "iki", answer: "yanit2")])
        try archive.save(conv1)
        try archive.save(conv2)

        let transport = ControllableTransport()
        let store = SessionStore(transportFactory: { transport }, archive: archive)
        await store.connect()
        await transport.emit(.event(.gecmis(istek: "init-1", veriler: [], ozel: false)))
        #expect(await waitUntil { store.connectionState.isReady })

        let gate = SendGate()
        let once = OnceFlag()
        await transport.setSendHook { cmd in
            if case .yeni = cmd {
                if await once.take() {
                    try await gate.wait(key: "first-yeni")
                }
            }
        }

        let open1 = Task {
            await store.openConversation(id: conv1.id)
        }
        await gate.waitUntilReached(key: "first-yeni")

        await store.openConversation(id: conv2.id)
        gate.resume(key: "first-yeni")
        await open1.value

        let cmds = await transport.recordedCommands()
        let loadedPrompts = cmds.compactMap { cmd -> String? in
            if case .gecmisYukle(_, let turlar) = cmd {
                return turlar.first?.kullanici
            }
            return nil
        }
        #expect(loadedPrompts == ["iki"])
        #expect(store.currentConversationID == conv2.id)
    }

    @Test("Review-1: deleteModelKey applies returned model_ayar and ignores stale model_ayar")
    @MainActor func deleteModelKeyAppliesReturnedSettingsAndIgnoresStale() async throws {
        let (store, transport) = await makeReadyStore()
        await store.loadModelSettings()
        guard case .modelAyar(let oldReq)? = await transport.recordedCommands().last else {
            Issue.record("Expected initial model_ayar")
            return
        }

        let withKeyProvider = try #require(ModelProvider(json: [
            "ad": "openrouter", "baslik": "OR", "anahtar_gerek": true, "adres_gerek": false,
            "anahtar_var": true, "oneri": "", "not": "",
        ]))
        let withoutKeyProvider = try #require(ModelProvider(json: [
            "ad": "openrouter", "baslik": "OR", "anahtar_gerek": true, "adres_gerek": false,
            "anahtar_var": false, "oneri": "", "not": "",
        ]))

        let withKey = ModelSettings(
            selection: ModelSelection(provider: "openrouter", title: "OR", model: "a/b", address: "", noRetention: true, fallback: true, cloud: true, drivesScreen: true, summary: "OR"),
            providers: [withKeyProvider]
        )
        await transport.emit(.event(.modelAyar(istek: oldReq, ayar: withKey)))
        #expect(await waitUntil { store.modelSettings?.providers.first?.hasKey == true })

        await store.deleteModelKey(provider: "openrouter")
        guard case .modelAnahtarSil(let delReq, let provider)? = await transport.recordedCommands().last else {
            Issue.record("Expected model_anahtar_sil")
            return
        }
        #expect(provider == "openrouter")

        let withoutKey = ModelSettings(
            selection: withKey.selection,
            providers: [withoutKeyProvider]
        )
        await transport.emit(.event(.modelAyar(istek: delReq, ayar: withoutKey)))
        #expect(await waitUntil { store.modelSettings?.providers.first?.hasKey == false })

        // Stale model_ayar from earlier loadModelSettings must not overwrite deleted key state.
        await transport.emit(.event(.modelAyar(istek: oldReq, ayar: withKey)))
        try? await Task.sleep(for: .milliseconds(50))
        #expect(store.modelSettings?.providers.first?.hasKey == false)
    }

    @Test("Review-2: overlapping shutdown during connect prevents spawning a new transport")
    @MainActor func overlappingShutdownDuringConnectPreventsNewTransport() async {
        let gate = SendGate()
        let first = ShutdownGateTransport(gate: gate, pauseShutdown: true)
        let second = ShutdownGateTransport(gate: gate, pauseShutdown: false)
        let box = TransportBox([first, second])
        let store = SessionStore { box.next() }

        await store.connect()
        #expect(box.createdCount == 1)

        // connect() calls stopCurrentTransport -> awaits first.shutdown() (suspended at gate).
        let connectTask = Task {
            await store.connect()
        }
        await gate.waitUntilReached(key: "shutdown")

        // Concurrent shutdown() advances connectionToken while connect() is suspended.
        await store.shutdown()

        // Release first.shutdown(); connect() must abort without creating/starting a second transport.
        gate.resume(key: "shutdown")
        await connectTask.value

        #expect(box.createdCount == 1)
        #expect(await second.startCount == 0)
    }

    /// İlk süreç hazır, bir tur tamamlanmış, ikinci görev bir araçta takılı. İlk süreç `iptal`e yanıt vermez.
    @MainActor private func makeStuckStore(grace: Duration, archiveDir: URL) async throws
        -> (store: SessionStore, box: TransportBox, first: ControllableTransport, second: ControllableTransport, stuckID: String) {
        let (first, second) = (ControllableTransport(), ControllableTransport())
        let box = TransportBox([first, second])
        let store = SessionStore(transportFactory: { box.next() }, archive: ConversationArchive(directory: archiveDir))
        store.cancelGrace = grace
        await store.connect()
        await first.emit(.event(.gecmis(istek: "init-1", veriler: [], ozel: false)))
        #expect(await waitUntil { store.connectionState.isReady })
        _ = await store.sendMessage("İlk soru")
        guard case .sohbet(let doneID, _)? = await first.recordedCommands().last else { throw TransportError.writeFailed }
        await first.emit(.event(.basladi(istek: doneID)))
        await first.emit(.event(.sonuc(istek: doneID, gorev: "g1", durum: "yanit", yanit: "İlk yanıt", kanit: nil, sure: 0.1, ekranSonucu: nil)))
        #expect(await waitUntil { !store.isBusy && store.turns.count == 1 })
        _ = await store.sendMessage("Anımsatıcıyı sil")
        guard case .sohbet(let stuckID, _)? = await first.recordedCommands().last else { throw TransportError.writeFailed }
        await first.emit(.event(.basladi(istek: stuckID)))
        await first.emit(.event(.arac(istek: stuckID, ad: "bilgisayar", uygulama: "Reminders", sadeceOku: false, surus: true)))
        #expect(await waitUntil { store.turns.count == 2 && store.turns.last?.toolSteps.count == 1 })
        return (store, box, first, second, stuckID)
    }

    @Test("İptale yanıt vermeyen arka plan süre dolunca yeniden başlar; sohbet ekranda ve bağlamda kalır")
    @MainActor func unresponsiveCancelRestartsBackend() async throws {
        let dir = FileManager.default.temporaryDirectory.appendingPathComponent("ya-iptal-\(UUID().uuidString)")
        defer { try? FileManager.default.removeItem(at: dir) }
        let (store, box, _, second, _) = try await makeStuckStore(grace: .milliseconds(80), archiveDir: dir)

        await store.cancelActiveTask()
        #expect(store.isCanceling && box.createdCount == 1)
        #expect(await waitUntil { box.createdCount == 2 && !store.isBusy && !store.isCanceling })
        let turn = try #require(store.turns.last)
        #expect(turn.status == .canceled)
        #expect(turn.finalResponse.contains("kontrol edin"))  // yarım kalmış olabilecek adım gizlenmez
        #expect(turn.toolSteps.allSatisfy { $0.state != .running })
        #expect(store.freefallState == .idle)

        await second.emit(.event(.gecmis(istek: "init-2", veriler: [], ozel: false)))
        #expect(await waitUntil { store.connectionState.isReady })
        #expect(store.turns.map(\.userPrompt) == ["İlk soru", "Anımsatıcıyı sil"])
        var restored: [String] = []
        for case .gecmisYukle(_, let turlar) in await second.recordedCommands() { restored += turlar.map(\.kullanici) }
        #expect(restored == ["İlk soru"])
        #expect(await store.sendMessage("Devam"))
    }

    @Test("Arka plan çökerse yeniden açılır ve sohbeti hatırlar; elle yeniden bağlanınca da", arguments: [false, true])
    @MainActor func crashedBackendRemembersConversation(manual: Bool) async throws {
        let dir = FileManager.default.temporaryDirectory.appendingPathComponent("ya-cokme-\(UUID().uuidString)")
        defer { try? FileManager.default.removeItem(at: dir) }
        let (store, box, first, second, _) = try await makeStuckStore(grace: .seconds(30), archiveDir: dir)
        if manual {
            await store.reconnect()
        } else {
            await first.emit(.terminated(exitCode: 9))
        }
        #expect(await waitUntil { box.createdCount == 2 && !store.isBusy })
        var restored: [String] = []
        for _ in 0..<150 where restored.isEmpty {
            for case .gecmisYukle(_, let turlar) in await second.recordedCommands() { restored += turlar.map(\.kullanici) }
            try? await Task.sleep(for: .milliseconds(10))
        }
        #expect(restored == ["İlk soru"])
        await second.emit(.event(.gecmis(istek: "init-2", veriler: [], ozel: false)))
        #expect(await waitUntil { store.connectionState.isReady })
        #expect(store.turns.map(\.userPrompt) == ["İlk soru", "Anımsatıcıyı sil"])
        #expect(await store.sendMessage("Devam"))
    }

    @Test("Yeni sohbet isteği, takılan görev zorla durdurulunca da yerine gelir")
    @MainActor func newSessionAfterForcedCancel() async throws {
        let dir = FileManager.default.temporaryDirectory.appendingPathComponent("ya-iptal-\(UUID().uuidString)")
        defer { try? FileManager.default.removeItem(at: dir) }
        let (store, box, _, second, _) = try await makeStuckStore(grace: .milliseconds(80), archiveDir: dir)
        await store.startNewSession()
        #expect(await waitUntil { box.createdCount == 2 && store.turns.isEmpty && !store.isBusy })
        await second.emit(.event(.gecmis(istek: "init-2", veriler: [], ozel: false)))
        #expect(await waitUntil { store.connectionState.isReady })
        #expect(store.turns.isEmpty)
        for case .gecmisYukle in await second.recordedCommands() { Issue.record("Yeni sohbete eski geçmiş yüklendi") }
    }

    @Test("Zamanında biten iptalde arka plan yeniden başlatılmaz; sonraki göreve de dokunulmaz")
    @MainActor func timelyCancelKeepsBackend() async throws {
        let dir = FileManager.default.temporaryDirectory.appendingPathComponent("ya-iptal-\(UUID().uuidString)")
        defer { try? FileManager.default.removeItem(at: dir) }
        let (store, box, first, _, stuckID) = try await makeStuckStore(grace: .milliseconds(150), archiveDir: dir)
        await store.cancelActiveTask()
        await first.emit(.event(.sonuc(istek: stuckID, gorev: "g2", durum: "iptal", yanit: "Durduruldu.", kanit: nil, sure: 0.1, ekranSonucu: nil)))
        #expect(await waitUntil { !store.isBusy })
        _ = await store.sendMessage("Yeni iş")
        try? await Task.sleep(for: .milliseconds(300))
        #expect(box.createdCount == 1)
        #expect(store.isBusy && !store.isCanceling)
        #expect(store.turns.contains { $0.finalResponse == "Durduruldu." })
    }
}
