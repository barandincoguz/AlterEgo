import Foundation
import Testing
@testable import AlterEgoCore

actor MockStdioTransport: StdioTransportProtocol {
    var sentCommands: [ClientCommand] = []
    private var continuation: AsyncStream<TransportOutput>.Continuation?
    var shutdownCalled = false
    var startCount = 0

    func start() async throws -> AsyncStream<TransportOutput> {
        startCount += 1
        return AsyncStream<TransportOutput>(bufferingPolicy: .unbounded) { cont in
            self.continuation = cont
        }
    }

    func send(_ command: ClientCommand) async throws {
        sentCommands.append(command)
    }

    func shutdown() async {
        shutdownCalled = true
        continuation?.finish()
    }

    func emit(_ output: TransportOutput) {
        continuation?.yield(output)
    }

    func finishStream(exitCode: Int32) {
        continuation?.yield(.terminated(exitCode: exitCode))
        continuation?.finish()
    }

    func recordedCommands() -> [ClientCommand] {
        sentCommands
    }
}

private func waitUntil(
    timeoutSeconds: Double = 1.5,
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

@Suite("JSONL Framer and Protocol Decoder")
struct CodecTests {
    @Test("macOS izinleri: eksik olan listelenir, bilinmeyen eksik sayılmaz")
    func permissionsDecode() {
        let eksik = MacPermissions(json: ["ekran_kaydi": false, "erisilebilirlik": true, "girdi_izleme": false])
        #expect(eksik?.missing == [.screenRecording])
        #expect(MacPermissions(json: ["ekran_kaydi": true, "erisilebilirlik": true])?.missing == [])
        #expect(MacPermissions(json: nil) == nil)
        #expect(MacPermissions(json: ["baska": true]) == nil)
        #expect(eksik?.missing.map { $0.resetArguments } == [["reset", "ScreenCapture", "tr.alterego.app"]])
        #expect(MacPermissions.Kind.accessibility.resetArguments == ["reset", "Accessibility", "tr.alterego.app"])
        #expect(MacPermissions.Kind.accessibility.settingsURL.hasSuffix("?Privacy_Accessibility"))
    }

    @Test("İzleme bağlantıları: yalnız yerel adres, yalnız geçerli iz kimliği")
    func monitoringLinksDecode() {
        let id = String(repeating: "a1", count: 16)
        let m = MonitoringLinks(json: ["pano": "http://127.0.0.1:18300/d/alterego", "iz": "http://127.0.0.1:18300/explore?q=%22{gorev}%22"])
        #expect(m?.trace(id)?.absoluteString == "http://127.0.0.1:18300/explore?q=%22\(id)%22")
        #expect(m?.trace("kisa") == nil)
        #expect(m?.trace(nil) == nil)
        #expect(MonitoringLinks(json: ["pano": "http://evil.example/", "iz": "http://evil.example/{gorev}"]) == nil)
        #expect(MonitoringLinks(json: NSNull()) == nil)
    }

    @Test("Handles split multibyte Turkish UTF-8 chunks and malformed lines without crashing")
    func framerHandlesSplitUTF8AndMalformedLines() {
        var buffer = JSONLLineBuffer(maxLineBytes: 256)
        let validLine = "{\"tur\":\"taslak\",\"istek\":\"r1\",\"adim\":1,\"metin\":\"İstanbul şöförü ğüşıöç\"}\n"
        let bytes = Array(validLine.utf8)
        let part1 = Data(bytes[0..<37])
        let part2 = Data(bytes[37..<bytes.count])

        #expect(buffer.append(part1).isEmpty)
        let framed = buffer.append(part2)
        #expect(framed.count == 1)
        if case .line(let data) = framed[0] {
            let decoded = StdioDecoder.decode(lineData: data)
            #expect(decoded == .event(.taslak(istek: "r1", gorev: nil, adim: 1, metin: "İstanbul şöförü ğüşıöç")))
        } else {
            Issue.record("Expected valid line")
        }

        // Malformed JSON followed by valid line
        let mixed = Data("{bozuk\n{\"tur\":\"yeni\",\"istek\":\"r2\"}\n".utf8)
        let mixedFramed = buffer.append(mixed)
        #expect(mixedFramed.count == 2)
        if case .line(let badData) = mixedFramed[0], case .line(let okData) = mixedFramed[1] {
            #expect(StdioDecoder.decode(lineData: badData) == .malformedJSON)
            #expect(StdioDecoder.decode(lineData: okData) == .event(.yeni(istek: "r2")))
        } else {
            Issue.record("Expected two lines")
        }
    }

    @Test("Rejects oversized lines without breaking subsequent valid lines")
    func framerRejectsOversizedLines() {
        var buffer = JSONLLineBuffer(maxLineBytes: 64)
        let huge = Data((String(repeating: "a", count: 120) + "\n{\"tur\":\"yeni\",\"istek\":\"ok\"}\n").utf8)
        let items = buffer.append(huge)
        #expect(items.count == 2)
        if case .oversized(let count) = items[0] {
            #expect(count == 120)
        } else {
            Issue.record("Expected oversized diagnostic")
        }
        if case .line(let okData) = items[1] {
            #expect(StdioDecoder.decode(lineData: okData) == .event(.yeni(istek: "ok")))
        } else {
            Issue.record("Expected valid follow-up line")
        }
    }

    @Test("Strictly rejects responses missing istek ID or onay missing soru ID")
    func decoderRejectsMissingIDs() {
        let missingReq = Data("{\"tur\":\"gecmis\",\"veriler\":[]}".utf8)
        #expect(StdioDecoder.decode(lineData: missingReq) == .rejectedMissingRequestID(tur: "gecmis"))

        let nullReq = Data("{\"tur\":\"sonuc\",\"istek\":null,\"durum\":\"tamam\"}".utf8)
        #expect(StdioDecoder.decode(lineData: nullReq) == .rejectedMissingRequestID(tur: "sonuc"))

        let missingSoru = Data("{\"tur\":\"onay\",\"istek\":\"r1\",\"baslik\":\"Sil\"}".utf8)
        #expect(StdioDecoder.decode(lineData: missingSoru) == .rejectedMissingApprovalID)
    }

    @Test("Maps every backend (durum, kanit, ekran_sonucu) combination faithfully")
    func outcomeStatusMapping() {
        #expect(TaskOutcomeStatus.fromBackend(durum: "tamam", kanit: "dogrulandi", ekranSonucu: nil) == .completedVerified)
        #expect(TaskOutcomeStatus.fromBackend(durum: "tamam", kanit: "yok", ekranSonucu: nil) == .completed)
        // Crucial: tamam + eksik must NEVER be treated as completed.
        #expect(TaskOutcomeStatus.fromBackend(durum: "tamam", kanit: "eksik", ekranSonucu: nil) == .unverified)
        #expect(TaskOutcomeStatus.fromBackend(durum: "yanit", kanit: "yok", ekranSonucu: nil) == .answered)
        #expect(TaskOutcomeStatus.fromBackend(durum: "dogrulanamadi", kanit: "eksik", ekranSonucu: nil) == .unverified)
        #expect(TaskOutcomeStatus.fromBackend(durum: "belirsiz", kanit: "eksik", ekranSonucu: nil) == .ambiguous)
        #expect(TaskOutcomeStatus.fromBackend(durum: "reddedildi", kanit: "eksik", ekranSonucu: nil) == .denied)
        #expect(TaskOutcomeStatus.fromBackend(durum: "iptal", kanit: "yok", ekranSonucu: nil) == .canceled)
        #expect(TaskOutcomeStatus.fromBackend(durum: "durduruldu", kanit: "eksik", ekranSonucu: "kullanici_devraldi") == .userTookControl)
        #expect(TaskOutcomeStatus.fromBackend(durum: "durduruldu", kanit: "yok", ekranSonucu: nil) == .stopped)
        #expect(TaskOutcomeStatus.fromBackend(durum: "hata", kanit: "eksik", ekranSonucu: nil) == .error)
    }
}

@Suite("SessionStore State Machine and Concurrency Safety")
struct SessionStoreTests {
    private func makeConnectedStore() async -> (SessionStore, MockStdioTransport) {
        let mock = MockStdioTransport()
        let store = await MainActor.run {
            SessionStore { mock }
        }
        await store.connect()
        await mock.emit(.event(.gecmis(istek: "init-1", veriler: [], ozel: false)))
        let ready = await waitUntil { store.connectionState.isReady }
        #expect(ready)
        return (store, mock)
    }

    @Test("Prevents rapid double-submit before basladi arrives")
    func rapidDoubleSubmitLockedOut() async {
        let (store, mock) = await makeConnectedStore()
        let first = await store.sendMessage("Merhaba")
        let second = await store.sendMessage("İkinci mesaj")
        #expect(first == true)
        #expect(second == false)

        let cmds = await mock.recordedCommands()
        let sohbetCount = cmds.filter { if case .sohbet = $0 { return true }; return false }.count
        #expect(sohbetCount == 1)
    }

    @Test("Refuses approval decision after 120 seconds")
    func approvalRefusedAfterExpiry() async {
        let (store, mock) = await makeConnectedStore()
        _ = await store.sendMessage("Dosyayı sil")
        let cmds = await mock.recordedCommands()
        guard case .sohbet(let reqID, _) = cmds.last else {
            Issue.record("Expected sohbet command")
            return
        }
        await mock.emit(.event(.basladi(istek: reqID)))
        await mock.emit(.event(.onay(istek: reqID, soru: "soru-x", baslik: "Sil", ayrinti: "a")))
        let has = await waitUntil { store.pendingApproval?.soru == "soru-x" }
        #expect(has)
        let before = await mock.recordedCommands().count
        await MainActor.run { store.clock = { Date().addingTimeInterval(121) } }
        let ok = await store.respondToApproval(soru: "soru-x", kabul: true)
        #expect(!ok)
        #expect(await mock.recordedCommands().count == before)
    }

    @Test("Enforces single-use approval ID and rejects stacked or stale approvals")
    func singleUseApprovalAndStackedRejection() async {
        let (store, mock) = await makeConnectedStore()
        _ = await store.sendMessage("Dosyayı sil")
        let cmds = await mock.recordedCommands()
        guard case .sohbet(let reqID, _) = cmds.last else {
            Issue.record("Expected sohbet command")
            return
        }

        await mock.emit(.event(.basladi(istek: reqID)))
        await mock.emit(.event(.onay(istek: reqID, soru: "soru-1", baslik: "Çöp'e taşı", ayrinti: "deneme.txt")))
        let hasApproval = await waitUntil { store.pendingApproval?.soru == "soru-1" }
        #expect(hasApproval)

        // Stacked second approval while first is open must be rejected.
        await mock.emit(.event(.onay(istek: reqID, soru: "soru-2", baslik: "Başka", ayrinti: "x")))
        try? await Task.sleep(for: .milliseconds(30))
        let stillFirst = await MainActor.run { store.pendingApproval?.soru == "soru-1" }
        #expect(stillFirst)

        // First decision accepted; second click or replay with same soru-1 rejected.
        let answered = await store.respondToApproval(soru: "soru-1", kabul: false)
        let replayed = await store.respondToApproval(soru: "soru-1", kabul: true)
        #expect(answered == true)
        #expect(replayed == false)

        // Backend re-sending consumed soru-1 must be ignored.
        await mock.emit(.event(.onay(istek: reqID, soru: "soru-1", baslik: "Tekrar", ayrinti: "x")))
        try? await Task.sleep(for: .milliseconds(30))
        let approvalNil = await MainActor.run { store.pendingApproval == nil }
        #expect(approvalNil)
    }

    @Test("Drops late streaming draft chunks after cancellation and after completion")
    func lateChunksAfterCancelIgnored() async {
        let (store, mock) = await makeConnectedStore()
        _ = await store.sendMessage("Uzun yaz")
        let cmds = await mock.recordedCommands()
        guard case .sohbet(let reqID, _) = cmds.last else {
            Issue.record("Expected sohbet command")
            return
        }

        await mock.emit(.event(.basladi(istek: reqID)))
        await mock.emit(.event(.taslak(istek: reqID, gorev: "g1", adim: 1, metin: "İlk parça ")))
        let gotDraft = await waitUntil { store.turns.last?.draftText == "İlk parça " }
        #expect(gotDraft)

        await store.cancelActiveTask()
        // Late chunk arrives after cancel request before backend sonuc.
        await mock.emit(.event(.taslak(istek: reqID, gorev: "g1", adim: 1, metin: "Gecikmiş parça")))
        await mock.emit(.event(.sonuc(istek: reqID, gorev: "g1", durum: "iptal", yanit: "Durduruldu.", kanit: "yok", sure: 0.4, ekranSonucu: nil)))

        let canceled = await waitUntil { store.turns.last?.status == .canceled }
        #expect(canceled)

        // Late chunk arriving even after sonuc must never mutate turn.
        await mock.emit(.event(.taslak(istek: reqID, gorev: "g1", adim: 1, metin: "Sonradan gelen")))
        try? await Task.sleep(for: .milliseconds(30))
        let turn = await MainActor.run { store.turns.last }
        #expect(turn?.draftText.isEmpty == true)
        #expect(turn?.finalResponse == "Durduruldu.")
    }

    @Test("New chat during active task cancels first and discards prior epoch replies")
    func newChatDuringActiveTask() async {
        let (store, mock) = await makeConnectedStore()
        _ = await store.sendMessage("Görev")
        let cmds = await mock.recordedCommands()
        guard case .sohbet(let reqID, _) = cmds.last else {
            Issue.record("Expected sohbet command")
            return
        }

        await mock.emit(.event(.basladi(istek: reqID)))
        let started = await waitUntil { store.turns.count == 1 }
        #expect(started)

        await store.startNewSession()
        // Backend finishes cancellation; store must then emit `.yeni`.
        await mock.emit(.event(.sonuc(istek: reqID, gorev: "g1", durum: "iptal", yanit: "İptal", kanit: "yok", sure: 0.2, ekranSonucu: nil)))
        let sentYeni = await waitUntil {
            // Check asynchronously via helper below
            !store.isBusy
        }
        #expect(sentYeni)

        let allCmds = await mock.recordedCommands()
        let hasCancel = allCmds.contains { if case .iptal(let id) = $0 { return id == reqID }; return false }
        let yeniCmd = allCmds.last { if case .yeni = $0 { return true }; return false }
        #expect(hasCancel)
        #expect(yeniCmd != nil)

        if case .yeni(let yeniID) = yeniCmd {
            await mock.emit(.event(.yeni(istek: yeniID)))
            let cleared = await waitUntil { store.turns.isEmpty }
            #expect(cleared)
        }

        // Subsequent chat after New Session must still receive streaming drafts and final sonuc.
        let sentAfterReset = await store.sendMessage("Yeni oturum sorusu")
        #expect(sentAfterReset)
        let afterCmds = await mock.recordedCommands()
        guard case .sohbet(let nextReqID, _) = afterCmds.last else {
            Issue.record("Expected follow-up sohbet after reset")
            return
        }
        await mock.emit(.event(.basladi(istek: nextReqID)))
        await mock.emit(.event(.taslak(istek: nextReqID, gorev: "g2", adim: 1, metin: "Akış çalışıyor")))
        #expect(await waitUntil { store.turns.last?.draftText == "Akış çalışıyor" })
        await mock.emit(.event(.sonuc(istek: nextReqID, gorev: "g2", durum: "yanit", yanit: "Akış çalışıyor.", kanit: "yok", sure: 0.3, ekranSonucu: nil)))
        #expect(await waitUntil { store.turns.last?.status == .answered && store.turns.last?.finalResponse == "Akış çalışıyor." })
    }

    @Test("Tracks Freefall active indicator and user handoff state")
    func freefallActiveAndUserTakeover() async {
        let (store, mock) = await makeConnectedStore()
        _ = await store.sendMessage("Bilgisayarımı kullan")
        let cmds = await mock.recordedCommands()
        guard case .sohbet(let reqID, _) = cmds.last else {
            Issue.record("Expected sohbet command")
            return
        }

        await mock.emit(.event(.basladi(istek: reqID)))
        await mock.emit(.event(.arac(istek: reqID, ad: "bilgisayar", uygulama: "Calculator", sadeceOku: false, surus: true)))
        let active = await waitUntil {
            store.freefallState == .active(app: "Calculator", readOnly: false, driveMode: true)
        }
        #expect(active)

        await mock.emit(.event(.sonuc(
            istek: reqID,
            gorev: "g1",
            durum: "durduruldu",
            yanit: "Görev durdu. Kontrol kullanıcıya geçti.",
            kanit: "eksik",
            sure: 2.1,
            ekranSonucu: "kullanici_devraldi"
        )))
        let handedOff = await waitUntil {
            store.freefallState == .userTookControl && store.turns.last?.status == .userTookControl
        }
        #expect(handedOff)
    }

    @Test("Marks in-flight task as error on unexpected EOF, auto-reconnects once, then stays disconnected")
    func unexpectedEOFAndReconnect() async {
        let firstMock = MockStdioTransport()
        let secondMock = MockStdioTransport()
        let thirdMock = MockStdioTransport()
        let box = LockedTransportQueue([firstMock, secondMock, thirdMock])
        let store = await MainActor.run {
            SessionStore { box.next() }
        }

        await store.connect()
        await firstMock.emit(.event(.gecmis(istek: "g1", veriler: [], ozel: false)))
        #expect(await waitUntil { store.connectionState.isReady })

        _ = await store.sendMessage("Uzun iş")
        let cmds = await firstMock.recordedCommands()
        guard case .sohbet(let reqID, _) = cmds.last else {
            Issue.record("Expected sohbet command")
            return
        }
        await firstMock.emit(.event(.basladi(istek: reqID)))
        #expect(await waitUntil { store.turns.count == 1 })

        await firstMock.finishStream(exitCode: 15)
        #expect(await waitUntil { box.taken == 2 })
        let turnStatus = await MainActor.run { store.turns.last?.status }
        #expect(turnStatus == .error)

        // Second unexpected end: no more automatic attempts.
        for _ in 0..<150 where await secondMock.startCount == 0 {
            try? await Task.sleep(for: .milliseconds(10))
        }
        #expect(await secondMock.startCount == 1)
        await secondMock.finishStream(exitCode: 15)
        let disconnected = await waitUntil {
            if case .disconnected = store.connectionState { return true }
            return false
        }
        #expect(disconnected)
        try? await Task.sleep(for: .milliseconds(100))
        #expect(box.taken == 2)

        // Manual reconnect still works.
        await store.reconnect()
        await thirdMock.emit(.event(.gecmis(istek: "g3", veriler: [], ozel: false)))
        #expect(await waitUntil { store.connectionState.isReady })
    }

    @Test("Backend end clears a pending approval")
    @MainActor func transportEndClearsPendingApproval() async {
        let (store, mock) = await makeConnectedStore()
        _ = await store.sendMessage("Dosyayı sil")
        guard case .sohbet(let reqID, _) = await mock.recordedCommands().last else {
            Issue.record("Expected sohbet command")
            return
        }
        await mock.emit(.event(.basladi(istek: reqID)))
        await mock.emit(.event(.onay(istek: reqID, soru: "s1", baslik: "Sil", ayrinti: "x")))
        #expect(await waitUntil { store.pendingApproval != nil })
        await mock.finishStream(exitCode: 9)
        #expect(await waitUntil { store.pendingApproval == nil })
    }

    private func status(omlx: Bool, surec: Bool) -> ServerEvent {
        .sistemDurumu(istek: "d", status: SystemHealthStatus(
            omlx: omlx, model: "Qwen4", freefall: true, ocr: true, whisper: true, google: .kapali, omlxSurec: surec))
    }

    @Test("Model off disables sending")
    @MainActor func modelOffDisablesSend() async {
        let (store, mock) = await makeConnectedStore()
        await mock.emit(.event(status(omlx: false, surec: false)))
        #expect(await waitUntil { store.modelState == .kapali })
        #expect(store.canSendMessage == false)
        #expect(await store.sendMessage("Merhaba") == false)
    }

    @Test("Model loading shows starting")
    @MainActor func modelLoadingShowsStarting() async {
        let (store, mock) = await makeConnectedStore()
        await mock.emit(.event(status(omlx: false, surec: true)))
        #expect(await waitUntil { store.modelState == .baslatiliyor })
        #expect(store.canSendMessage == false)
    }

    @Test("startModel sends model_baslat and then follows status to ready")
    @MainActor func startModelSetsStarting() async {
        let (store, mock) = await makeConnectedStore()
        await mock.emit(.event(status(omlx: false, surec: false)))
        #expect(await waitUntil { store.modelState == .kapali })
        await store.startModel()
        #expect(store.modelState == .baslatiliyor)
        let sent = await mock.recordedCommands().contains { $0.typeLabel == "model_baslat" }
        #expect(sent)
        // Process not visible yet: still starting (grace period).
        await mock.emit(.event(status(omlx: false, surec: false)))
        try? await Task.sleep(for: .milliseconds(50))
        #expect(store.modelState == .baslatiliyor)
        await mock.emit(.event(status(omlx: true, surec: true)))
        #expect(await waitUntil { store.modelState == .hazir })
        #expect(store.canSendMessage)
    }
    @Test("Pencere olmadan model yoklaması baslatiliyor -> hazir durumuna götürür ve hazır olunca durur")
    @MainActor func modelWatchPollsWithoutWindow() async {
        let mock = MockStdioTransport()
        let store = SessionStore { mock }
        store.modelWatchTiming = (fast: .milliseconds(20), fastWindow: .seconds(10), slow: .milliseconds(200))
        await store.connect()
        await mock.emit(.event(.gecmis(istek: "init-1", veriler: [], ozel: false)))
        #expect(await waitUntil { store.connectionState.isReady })
        await mock.emit(.event(status(omlx: false, surec: true)))
        #expect(await waitUntil { store.modelState == .baslatiliyor })
        func durumSayisi() async -> Int {
            await mock.recordedCommands().filter { $0.typeLabel == "sistem_durumu" }.count
        }
        let baslangic = await durumSayisi()
        var artti = false
        for _ in 0..<150 where !artti {
            try? await Task.sleep(for: .milliseconds(10))
            artti = await durumSayisi() >= baslangic + 2
        }
        #expect(artti)  // kimse refreshSystemStatus çağırmadan yoklama kendiliğinden döndü
        await mock.emit(.event(status(omlx: true, surec: true)))
        #expect(await waitUntil { store.modelState == .hazir })
        try? await Task.sleep(for: .milliseconds(100))
        let sonra = await durumSayisi()
        try? await Task.sleep(for: .milliseconds(150))
        #expect(await durumSayisi() == sonra)
    }

    @Test("Çökme -> yeniden bağlanma -> ilk olaydan önce yeni çökme: ikinci otomatik deneme yok")
    func noSecondAutoReconnectAfterLongUptime() async {
        let first = MockStdioTransport()
        let second = MockStdioTransport()
        let third = MockStdioTransport()
        let box = LockedTransportQueue([first, second, third])
        let store = await MainActor.run { SessionStore { box.next() } }
        await store.connect()
        await first.emit(.event(.gecmis(istek: "g1", veriler: [], ozel: false)))
        #expect(await waitUntil { store.connectionState.isReady })
        await MainActor.run { store.lastReadyAt = Date().addingTimeInterval(-300) }  // uzun sağlıklı çalışma
        await first.finishStream(exitCode: 9)
        #expect(await waitUntil { box.taken == 2 })
        for _ in 0..<150 where await second.startCount == 0 { try? await Task.sleep(for: .milliseconds(10)) }
        await second.finishStream(exitCode: 9)  // ilk olayını almadan çöktü
        let disconnected = await waitUntil {
            if case .disconnected = store.connectionState { return true }
            return false
        }
        #expect(disconnected)
        try? await Task.sleep(for: .milliseconds(100))
        #expect(box.taken == 2)
    }

    @Test("Süresi dolmuş onay kartı aynı görevin yeni onayıyla değişir; süresi dolmamış olan değişmez")
    @MainActor func expiredApprovalIsReplaced() async {
        let (store, mock) = await makeConnectedStore()
        let t0 = Date()
        store.clock = { t0 }
        _ = await store.sendMessage("görev")
        guard case .sohbet(let reqID, _) = await mock.recordedCommands().last else { return }
        await mock.emit(.event(.basladi(istek: reqID)))
        await mock.emit(.event(.onay(istek: reqID, soru: "s1", baslik: "A", ayrinti: "x")))
        #expect(await waitUntil { store.pendingApproval?.soru == "s1" })
        await mock.emit(.event(.onay(istek: reqID, soru: "s2", baslik: "B", ayrinti: "x")))
        try? await Task.sleep(for: .milliseconds(50))
        #expect(store.pendingApproval?.soru == "s1")
        let t1 = t0.addingTimeInterval(121)
        store.clock = { t1 }
        await mock.emit(.event(.onay(istek: reqID, soru: "s2", baslik: "B", ayrinti: "x")))
        #expect(await waitUntil { store.pendingApproval?.soru == "s2" })
    }

    @Test("Mikrofon izni sorulurken 'isteniyor' gösterilir")
    @MainActor func micPermissionPendingNotice() async {
        let (store, _) = await makeConnectedStore()
        store.recordingFailed(VoiceError.permissionPending)
        #expect(store.statusNotice == "Mikrofon izni isteniyor…")
        store.recordingFailed(VoiceError.permissionDenied)
        #expect(store.statusNotice == "Mikrofon izni yok")
    }

    @Test @MainActor func voiceWhileBusyGoesToDraft() async {
        let (store, mock) = await makeConnectedStore()
        _ = await store.sendMessage("uzun görev")
        #expect(store.isBusy)
        await store.submitVoice(fileURL: URL(fileURLWithPath: "/tmp/ses-yok.wav"))
        let cmds = await mock.recordedCommands()
        guard case .ses(let reqID, let dosya)? = cmds.last else {
            Issue.record("ses komutu beklenirdi")
            return
        }
        #expect(dosya == "/tmp/ses-yok.wav")
        await mock.emit(.event(.sesMetin(istek: reqID, metin: "saat kaç")))
        #expect(await waitUntil { store.voiceDraft == "saat kaç" })
        #expect(store.statusNotice == "Görev sürüyor")
        let sohbet = await mock.recordedCommands().filter { if case .sohbet = $0 { return true }; return false }.count
        #expect(sohbet == 1)
    }

    @Test @MainActor func voiceWhenIdleSendsMessage() async {
        let (store, mock) = await makeConnectedStore()
        await store.submitVoice(fileURL: URL(fileURLWithPath: "/tmp/ses-yok.wav"))
        guard case .ses(let reqID, _)? = await mock.recordedCommands().last else {
            Issue.record("ses komutu beklenirdi")
            return
        }
        await mock.emit(.event(.sesMetin(istek: reqID, metin: "saat kaç")))
        #expect(await waitUntil { store.isBusy })
        guard case .sohbet(_, let metin)? = await mock.recordedCommands().last else {
            Issue.record("sohbet beklenirdi")
            return
        }
        #expect(metin == "saat kaç")
        #expect(store.voiceDraft == nil)
    }

    @Test @MainActor func unregisteredVoiceTextIsIgnored() async {
        let (store, mock) = await makeConnectedStore()
        await mock.emit(.event(.sesMetin(istek: "ses-eski", metin: "saat kaç")))
        try? await Task.sleep(for: .milliseconds(100))
        #expect(!store.isBusy)
        #expect(store.voiceDraft == nil)
        let sohbet = await mock.recordedCommands().filter { if case .sohbet = $0 { return true }; return false }.count
        #expect(sohbet == 0)
    }

    @Test @MainActor func newSessionClearsPendingVoice() async {
        let (store, mock) = await makeConnectedStore()
        await store.submitVoice(fileURL: URL(fileURLWithPath: "/tmp/ses-yok.wav"))
        guard case .ses(let reqID, _)? = await mock.recordedCommands().last else {
            Issue.record("ses komutu beklenirdi")
            return
        }
        await mock.emit(.event(.yeni(istek: "y1")))
        try? await Task.sleep(for: .milliseconds(50))
        await mock.emit(.event(.sesMetin(istek: reqID, metin: "geç kalan")))
        try? await Task.sleep(for: .milliseconds(100))
        #expect(!store.isBusy)
        #expect(store.voiceDraft == nil)
    }

    @Test @MainActor func micPermissionDeniedShowsNotice() async {
        let (store, _) = await makeConnectedStore()
        store.recordingFailed(VoiceError.permissionDenied)
        #expect(store.statusNotice == "Mikrofon izni yok")
        store.recordingFailed(VoiceError.engineFailure)
        #expect(store.statusNotice == "Ses kaydı başlatılamadı")
    }

}

private final class LockedTransportQueue: @unchecked Sendable {
    private let lock = NSLock()
    private var items: [any StdioTransportProtocol]
    private(set) var taken = 0
    init(_ items: [any StdioTransportProtocol]) {
        self.items = items
    }
    func next() -> any StdioTransportProtocol {
        lock.lock()
        defer { lock.unlock() }
        taken += 1
        return items.removeFirst()
    }
}

@Suite("Backend stderr log")
struct StderrLogTests {
    @Test("Keeps only the last lines and uses 0600 permissions")
    func keepsTailWithPrivatePermissions() throws {
        let dir = FileManager.default.temporaryDirectory.appendingPathComponent("ya-log-\(UUID().uuidString)")
        defer { try? FileManager.default.removeItem(at: dir) }
        let url = dir.appendingPathComponent("ui-backend.log")
        let tail = StderrLogTail(url: url, maxLines: 5)
        tail.append(Data((1...8).map { "satir \($0)\n" }.joined().utf8))
        tail.append(Data("yarım".utf8))
        let text = try String(contentsOf: url, encoding: .utf8)
        #expect(text == "satir 4\nsatir 5\nsatir 6\nsatir 7\nsatir 8\n")
        let perms = try FileManager.default.attributesOfItem(atPath: url.path)[.posixPermissions] as? Int
        #expect(perms == 0o600)
    }
}

@Suite("Backend stderr log (devam)")
struct StderrLogAppendTests {
    @Test("Yeniden bağlanmada önceki kayıt silinmez; kapanışta yarım satır yazılır")
    func appendsAcrossReconnects() throws {
        let dir = FileManager.default.temporaryDirectory.appendingPathComponent("ya-log-\(UUID().uuidString)")
        defer { try? FileManager.default.removeItem(at: dir) }
        let url = dir.appendingPathComponent("ui-backend.log")
        let first = StderrLogTail(url: url, maxLines: 5)
        first.append(Data("cokme izi\n".utf8))
        let second = StderrLogTail(url: url, maxLines: 5)
        second.append(Data("yeni 1\nyarım".utf8))
        second.close()
        let text = try String(contentsOf: url, encoding: .utf8)
        #expect(text == "cokme izi\nyeni 1\nyarım\n")
        let perms = try FileManager.default.attributesOfItem(atPath: url.path)[.posixPermissions] as? Int
        #expect(perms == 0o600)
    }
}

@Suite("Archive integration")
struct ArchiveStoreTests {
    private func makeStore(_ dir: URL) async -> (SessionStore, MockStdioTransport, ConversationArchive) {
        let mock = MockStdioTransport()
        let archive = ConversationArchive(directory: dir)
        let store = await MainActor.run { SessionStore(transportFactory: { mock }, archive: archive) }
        await store.connect()
        await mock.emit(.event(.gecmis(istek: "init-1", veriler: [], ozel: false)))
        let ready = await waitUntil { store.connectionState.isReady }
        #expect(ready)
        return (store, mock, archive)
    }

    @Test("Result event archives the turn; sensitive turn is redacted on disk but kept in memory")
    func sonucArchivesTurn() async throws {
        let dir = FileManager.default.temporaryDirectory.appendingPathComponent("ya-st-\(UUID().uuidString)")
        defer { try? FileManager.default.removeItem(at: dir) }
        let (store, mock, archive) = await makeStore(dir)
        _ = await store.sendMessage("Gizli sorgu")
        guard case .sohbet(let reqID, _) = await mock.recordedCommands().last else {
            Issue.record("Expected sohbet")
            return
        }
        await mock.emit(.event(.basladi(istek: reqID)))
        await mock.emit(.event(.sonuc(istek: reqID, gorev: "g", durum: "yanit", yanit: "Gizli yanıt", kanit: nil, sure: 1, ekranSonucu: nil, hassas: true)))
        let saved = await waitUntil { !archive.list().isEmpty }
        #expect(saved)
        let id = await MainActor.run { store.currentConversationID }
        let stored = try #require(archive.load(id: id))
        #expect(stored.turns.count == 1 && stored.turns[0].hassas && stored.title == "Sohbet")
        #expect(await MainActor.run { store.turns.last?.finalResponse } == "Gizli yanıt")
    }

    @Test func openConversationSendsLast12NonSensitive() async throws {
        let dir = FileManager.default.temporaryDirectory.appendingPathComponent("ya-st-\(UUID().uuidString)")
        defer { try? FileManager.default.removeItem(at: dir) }
        let (store, mock, archive) = await makeStore(dir)
        let turns = (0..<15).map { StoredTurn(prompt: "soru \($0)", answer: "yanıt \($0)", hassas: $0 == 3 || $0 == 9) }
        let conv = StoredConversation(turns: turns)
        try archive.save(conv)
        await store.openConversation(id: conv.id)
        let cmds = await mock.recordedCommands()
        guard let yeniIdx = cmds.lastIndex(where: { if case .yeni = $0 { return true }; return false }),
              case .gecmisYukle(_, let sent) = cmds.last else {
            Issue.record("Expected yeni + gecmis_yukle")
            return
        }
        #expect(yeniIdx == cmds.count - 2)
        #expect(sent.count == 12)
        #expect(!sent.contains { $0.kullanici.contains("hassas tur") || $0.asistan.contains("hassas tur") })
        #expect(sent.last?.kullanici == "soru 14")
        #expect(sent.first?.kullanici == "soru 1")
        #expect(await MainActor.run { store.turns.count } == 15)
        #expect(await MainActor.run { store.currentConversationID } == conv.id)
    }

    @Test func openConversationRefusedWhileBusy() async throws {
        let dir = FileManager.default.temporaryDirectory.appendingPathComponent("ya-st-\(UUID().uuidString)")
        defer { try? FileManager.default.removeItem(at: dir) }
        let (store, mock, archive) = await makeStore(dir)
        let conv = StoredConversation(turns: [StoredTurn(prompt: "a", answer: "b")])
        try archive.save(conv)
        _ = await store.sendMessage("görev")
        let before = await mock.recordedCommands().count
        await store.openConversation(id: conv.id)
        #expect(await mock.recordedCommands().count == before)
        #expect(await MainActor.run { store.statusNotice } != nil)
    }
}

@Suite("Today codec")
struct TodayCodecTests {
    @Test func decodesSectionsAndSensitiveFlag() {
        let line = Data("""
        {"tur":"bugun","istek":"b1","takvim":{"durum":"tamam","etkinlikler":[{"saat":"09:00","baslik":"Plan","yer":""}]},\
        "posta":{"durum":"kapali"},"hatirlatici":{"durum":"hata"}}
        """.utf8)
        #expect(StdioDecoder.decode(lineData: line) == .event(.bugun(istek: "b1", ozet: TodaySummary(
            takvim: .ok([CalendarEventItem(saat: "09:00", baslik: "Plan", yer: "")]), posta: .closed, hatirlatici: .error))))
        let sonuc = Data("{\"tur\":\"sonuc\",\"istek\":\"r\",\"durum\":\"yanit\",\"hassas\":true}".utf8)
        #expect(StdioDecoder.decode(lineData: sonuc) == .event(.sonuc(istek: "r", gorev: nil, durum: "yanit", yanit: "", kanit: nil, sure: nil, ekranSonucu: nil, hassas: true)))
        let eski = Data("{\"tur\":\"sonuc\",\"istek\":\"r\",\"durum\":\"yanit\"}".utf8)
        #expect(StdioDecoder.decode(lineData: eski) == .event(.sonuc(istek: "r", gorev: nil, durum: "yanit", yanit: "", kanit: nil, sure: nil, ekranSonucu: nil, hassas: true)))
    }
}
