import Foundation
import Testing
@testable import YerelAjanCore

private func liveEnvEnabled() -> Bool {
    ProcessInfo.processInfo.environment["YERELAJAN_LIVE_MAC_TEST"] == "1"
}

private func waitCondition(
    timeoutSeconds: Double,
    pollMs: Int = 50,
    condition: @MainActor () -> Bool
) async -> Bool {
    let deadline = Date().addingTimeInterval(timeoutSeconds)
    while Date() < deadline {
        if await condition() {
            return true
        }
        try? await Task.sleep(for: .milliseconds(pollMs))
    }
    return await condition()
}

private func makeLiveStore(evDir: URL, workDir: URL, binURL: URL) -> (SessionStore, LockedBox<SubprocessStdioTransport?>) {
    let box = LockedBox<SubprocessStdioTransport?>(nil)
    let store = MainActor.assumeIsolated {
        SessionStore {
            let transport = SubprocessStdioTransport(
                executableURL: binURL,
                arguments: ["stdio"],
                environmentOverrides: [
                    "YERELAJAN_EV": evDir.path,
                    "YERELAJAN_CALISMA": workDir.path,
                ]
            )
            box.set(transport)
            return transport
        }
    }
    return (store, box)
}

private final class LockedBox<T>: @unchecked Sendable {
    private let lock = NSLock()
    private var value: T
    init(_ value: T) { self.value = value }
    func get() -> T { lock.lock(); defer { lock.unlock() }; return value }
    func set(_ newValue: T) { lock.lock(); defer { lock.unlock() }; value = newValue }
}

/// Depo kökü: bu dosya macos/Tests/YerelAjanCoreTests/ altında.
private func defaultAjanBin(_ file: String = #filePath) -> String {
    URL(fileURLWithPath: file)
        .deletingLastPathComponent().deletingLastPathComponent()
        .deletingLastPathComponent().deletingLastPathComponent()
        .appendingPathComponent("bin/ajan").path
}

@Suite("Live Real-Mac End-to-End Verification (Real ajan stdio + Qwen4)", .serialized)
struct LiveMacVerificationTests {
    @Test("Scenarios 1, 2, 3A, 4, 6, 7 against real ajan stdio in isolated sandbox")
    func liveScenariosCore() async throws {
        guard liveEnvEnabled() else { return }

        let env = ProcessInfo.processInfo.environment
        let binURL = URL(fileURLWithPath: env["YERELAJAN_BIN"] ?? defaultAjanBin())
        let baseDir = URL(fileURLWithPath: env["YERELAJAN_LIVE_BASE"] ?? "/Users/barandincoguz/YerelAjanTest/ui-jarvis-20261222/live")
        let evDir = baseDir.appendingPathComponent("ev")
        let workDir = baseDir.appendingPathComponent("is")
        try FileManager.default.createDirectory(at: evDir, withIntermediateDirectories: true)
        try FileManager.default.createDirectory(at: workDir, withIntermediateDirectories: true)

        let (store, transportBox) = await MainActor.run {
            makeLiveStore(evDir: evDir, workDir: workDir, binURL: binURL)
        }
        defer {
            Task { await store.shutdown() }
        }

        // Connect and verify empty session + system health
        await store.connect()
        let connected = await waitCondition(timeoutSeconds: 20) {
            store.connectionState.isReady && store.systemHealth != nil
        }
        #expect(connected)
        let initialEmpty = await MainActor.run { store.turns.isEmpty }
        #expect(initialEmpty)
        let health = await MainActor.run { store.systemHealth }
        print("LIVE_HEALTH omlx=\(health?.omlx ?? false) model=\(health?.model ?? "") freefall=\(health?.freefall ?? false) google=\(health?.google.rawValue ?? "")")
        #expect(health?.omlx == true)

        // --- SCENARIO 1: Turkish streaming + English chat ---
        var observedDraftNonEmpty = false
        let sentTR = await store.sendMessage("Türkiye'nin başkenti neresidir? Sadece tek kısa cümleyle yanıtla.")
        #expect(sentTR)
        let doneS1 = await waitCondition(timeoutSeconds: 60) {
            if let t = store.turns.last {
                if !t.draftText.isEmpty { observedDraftNonEmpty = true }
                return t.status.isTerminal
            }
            return false
        }
        #expect(doneS1)
        let s1Turn = await MainActor.run { store.turns.last }
        print("SCENARIO_1_TR status=\(s1Turn?.status.labelTR ?? "nil") draftObserved=\(observedDraftNonEmpty) len=\(s1Turn?.finalResponse.count ?? 0)")
        #expect(observedDraftNonEmpty)
        #expect(s1Turn?.status == .answered)
        #expect(s1Turn?.finalResponse.localizedCaseInsensitiveContains("Ankara") == true)

        let sentEN = await store.sendMessage("Reply in English with one short sentence confirming you are running locally.")
        #expect(sentEN)
        let doneS1EN = await waitCondition(timeoutSeconds: 60) {
            store.turns.count == 2 && store.turns.last?.status.isTerminal == true
        }
        #expect(doneS1EN)
        let s1enTurn = await MainActor.run { store.turns.last }
        print("SCENARIO_1_EN status=\(s1enTurn?.status.labelTR ?? "nil") len=\(s1enTurn?.finalResponse.count ?? 0)")
        #expect(s1enTurn?.status == .answered)

        // --- SCENARIO 2: Simple file task -> verified completion -> New Session reset ---
        let sentS2 = await store.sendMessage("Çalışma klasöründe merhaba.txt adında bir dosya oluştur ve içine 'UI Testi 2026' yaz.")
        #expect(sentS2)
        let doneS2 = await waitCondition(timeoutSeconds: 60) {
            store.turns.count == 3 && store.turns.last?.status.isTerminal == true
        }
        #expect(doneS2)
        let s2Turn = await MainActor.run { store.turns.last }
        let fileURL = workDir.appendingPathComponent("merhaba.txt")
        let fileContent = (try? String(contentsOf: fileURL, encoding: .utf8)) ?? ""
        print("SCENARIO_2 status=\(s2Turn?.status.labelTR ?? "nil") kanit=\(s2Turn?.kanit ?? "nil") fileExists=\(FileManager.default.fileExists(atPath: fileURL.path))")
        #expect(s2Turn?.status == .completedVerified)
        #expect(fileContent.contains("UI Testi 2026"))

        await store.startNewSession()
        let clearedS2 = await waitCondition(timeoutSeconds: 10) { store.turns.isEmpty }
        print("SCENARIO_2_NEW_CHAT cleared=\(clearedS2)")
        #expect(clearedS2)

        // --- SCENARIO 3A: Approval request -> Deny -> Stale ID rejected -> Approve -> Verified completion ---
        let targetFile = workDir.appendingPathComponent("sil-deneme.txt")
        try "Sentetik onay test dosyası\n".write(to: targetFile, atomically: true, encoding: .utf8)

        let sentS3Deny = await store.sendMessage("Çalışma klasöründeki sil-deneme.txt dosyasını dosya_sil aracıyla sil.")
        #expect(sentS3Deny)
        let gotApproval1 = await waitCondition(timeoutSeconds: 60) {
            store.pendingApproval != nil || store.turns.last?.status.isTerminal == true
        }
        #expect(gotApproval1)
        let approval1 = await MainActor.run { store.pendingApproval }
        #expect(approval1 != nil)
        if let approval1 {
            print("SCENARIO_3A_DENY baslik=\(approval1.baslik) hasDetail=\(!approval1.ayrinti.isEmpty)")
            #expect(approval1.baslik.contains("sil-deneme.txt"))
            let deniedSent = await store.respondToApproval(soru: approval1.soru, kabul: false)
            #expect(deniedSent)
            // Replay of consumed soru ID must be rejected immediately.
            let replayAccepted = await store.respondToApproval(soru: approval1.soru, kabul: true)
            #expect(replayAccepted == false)
        }
        let doneS3Deny = await waitCondition(timeoutSeconds: 30) {
            store.turns.last?.status.isTerminal == true
        }
        #expect(doneS3Deny)
        let s3DenyStatus = await MainActor.run { store.turns.last?.status }
        print("SCENARIO_3A_AFTER_DENY status=\(s3DenyStatus?.labelTR ?? "nil") fileStillExists=\(FileManager.default.fileExists(atPath: targetFile.path))")
        #expect(s3DenyStatus == .denied)
        #expect(FileManager.default.fileExists(atPath: targetFile.path))

        // Second request -> Approve -> file moved to Trash & verified
        let sentS3Approve = await store.sendMessage("Çalışma klasöründeki sil-deneme.txt dosyasını dosya_sil aracıyla sil.")
        #expect(sentS3Approve)
        let gotApproval2 = await waitCondition(timeoutSeconds: 60) {
            store.pendingApproval != nil || (store.turns.count == 2 && store.turns.last?.status.isTerminal == true)
        }
        #expect(gotApproval2)
        let approval2 = await MainActor.run { store.pendingApproval }
        #expect(approval2 != nil)
        if let approval2 {
            #expect(approval2.soru != approval1?.soru)
            let approvedSent = await store.respondToApproval(soru: approval2.soru, kabul: true)
            #expect(approvedSent)
        }
        let doneS3Approve = await waitCondition(timeoutSeconds: 60) {
            store.turns.count == 2 && store.turns.last?.status.isTerminal == true
        }
        #expect(doneS3Approve)
        let s3ApproveStatus = await MainActor.run { store.turns.last?.status }
        print("SCENARIO_3A_AFTER_APPROVE status=\(s3ApproveStatus?.labelTR ?? "nil") fileStillExists=\(FileManager.default.fileExists(atPath: targetFile.path))")
        #expect(s3ApproveStatus == .completedVerified)
        #expect(!FileManager.default.fileExists(atPath: targetFile.path))

        // --- SCENARIO 4: Long stream cancellation & late-chunk immunity ---
        let sentS4 = await store.sendMessage("1'den 150'ye kadar her sayı için Türkçe uzun birer cümlelik açıklama yaz.")
        #expect(sentS4)
        let gotFirstChunks = await waitCondition(timeoutSeconds: 45) {
            (store.turns.last?.draftText.count ?? 0) >= 20
        }
        #expect(gotFirstChunks)
        let cancelT0 = Date()
        await store.cancelActiveTask()
        let canceledDone = await waitCondition(timeoutSeconds: 15) {
            store.turns.last?.status.isTerminal == true
        }
        let cancelElapsed = Date().timeIntervalSince(cancelT0)
        #expect(canceledDone)
        let s4Snapshot = await MainActor.run { store.turns.last }
        print("SCENARIO_4 status=\(s4Snapshot?.status.labelTR ?? "nil") elapsed=\(String(format: "%.2f", cancelElapsed))s")
        #expect(s4Snapshot?.status == .canceled)
        #expect(s4Snapshot?.draftText.isEmpty == true)
        try? await Task.sleep(for: .milliseconds(1000))
        let s4AfterWait = await MainActor.run { store.turns.last }
        #expect(s4AfterWait?.finalResponse == s4Snapshot?.finalResponse)
        #expect(s4AfterWait?.draftText.isEmpty == true)

        // --- SCENARIO 6: Memory search, empty results, user update, user retire ---
        await store.startNewSession()
        #expect(await waitCondition(timeoutSeconds: 10) { store.turns.isEmpty })
        let sentS6Seed = await store.sendMessage("Bundan sonra haftalık raporları kısa madde listesiyle isterim, bunu hafızana kaydet ve hatırla.")
        #expect(sentS6Seed)
        let doneS6Seed = await waitCondition(timeoutSeconds: 60) {
            store.turns.last?.status.isTerminal == true
        }
        #expect(doneS6Seed)

        await store.searchMemory(query: "haftalık rapor", includeRetired: false)
        let foundMem = await waitCondition(timeoutSeconds: 15) {
            store.hasSearchedMemory && !store.isSearchingMemory
        }
        #expect(foundMem)
        let memResults1 = await MainActor.run { store.memoryResults }
        print("SCENARIO_6_SEARCH count=\(memResults1.count)")
        #expect(!memResults1.isEmpty)

        // Empty-result query
        await store.searchMemory(query: "ZumrutOlgu999Benzersiz", includeRetired: false)
        let doneEmptyMem = await waitCondition(timeoutSeconds: 15) {
            store.hasSearchedMemory && !store.isSearchingMemory
        }
        #expect(doneEmptyMem)
        let emptyResults = await MainActor.run { store.memoryResults }
        print("SCENARIO_6_EMPTY count=\(emptyResults.count)")
        #expect(emptyResults.isEmpty)

        // User-controlled update + retire on the real record
        await store.searchMemory(query: "haftalık rapor", includeRetired: false)
        #expect(await waitCondition(timeoutSeconds: 15) { !store.isSearchingMemory && !store.memoryResults.isEmpty })
        if let firstRecord = await MainActor.run(body: { store.memoryResults.first }) {
            let updatedText = "Haftalık raporları üç maddelik tablo olarak ister."
            await store.updateMemory(firstRecord, newText: updatedText)
            let updatedDone = await waitCondition(timeoutSeconds: 15) {
                !store.isMutatingMemory && !store.isSearchingMemory && store.memoryResults.contains(where: { $0.bilgi == updatedText })
            }
            print("SCENARIO_6_UPDATE ok=\(updatedDone)")
            #expect(updatedDone)

            if let updatedRecord = await MainActor.run(body: { store.memoryResults.first(where: { $0.bilgi == updatedText }) }) {
                await store.retireMemory(updatedRecord)
                let retiredDone = await waitCondition(timeoutSeconds: 15) {
                    !store.isMutatingMemory && !store.isSearchingMemory && !store.memoryResults.contains(where: { $0.bilgi == updatedText && $0.gecerli })
                }
                print("SCENARIO_6_RETIRE ok=\(retiredDone)")
                #expect(retiredDone)

                await store.searchMemory(query: "haftalık rapor", includeRetired: true)
                let historyHasRetired = await waitCondition(timeoutSeconds: 15) {
                    !store.isSearchingMemory && store.memoryResults.contains(where: { $0.bilgi == updatedText && !$0.gecerli })
                }
                print("SCENARIO_6_RETIRE_IN_HISTORY ok=\(historyHasRetired)")
                #expect(historyHasRetired)
            }
        }

        // --- SCENARIO 7: Unexpected backend crash (SIGTERM) -> Disconnected -> Reconnect -> Recovery ---
        let oldPID = await transportBox.get()?.activeProcessID()
        #expect(oldPID != nil)
        if let oldPID {
            kill(oldPID, SIGTERM)
        }
        let sawDisconnect = await waitCondition(timeoutSeconds: 10) {
            if case .disconnected = store.connectionState { return true }
            return false
        }
        print("SCENARIO_7_DISCONNECT ok=\(sawDisconnect)")
        #expect(sawDisconnect)

        await store.reconnect()
        let reconnected = await waitCondition(timeoutSeconds: 20) {
            store.connectionState.isReady && store.systemHealth != nil
        }
        let newPID = await transportBox.get()?.activeProcessID()
        print("SCENARIO_7_RECONNECT ok=\(reconnected) oldPID=\(oldPID ?? -1) newPID=\(newPID ?? -1)")
        #expect(reconnected)
        #expect(newPID != nil && newPID != oldPID)

        let countBeforeRecovery = await MainActor.run { store.turns.count }
        let sentAfterReconnect = await store.sendMessage("Tek kelimeyle 'hazır' yaz.")
        #expect(sentAfterReconnect)
        let recoveredTurn = await waitCondition(timeoutSeconds: 60) {
            store.turns.count == countBeforeRecovery + 1 && store.turns.last?.status.isTerminal == true
        }
        let finalStatus = await MainActor.run { store.turns.last?.status }
        print("SCENARIO_7_RECOVERY status=\(finalStatus?.labelTR ?? "nil")")
        #expect(recoveredTurn)
        #expect(finalStatus == .answered)

        await store.shutdown()
    }

    @Test("Scenario 5: Freefall active screen indicator and cancel with FixtureApp")
    func liveScenarioFreefall() async throws {
        guard liveEnvEnabled() else { return }

        let env = ProcessInfo.processInfo.environment
        let binURL = URL(fileURLWithPath: env["YERELAJAN_BIN"] ?? defaultAjanBin())
        let baseDir = URL(fileURLWithPath: env["YERELAJAN_LIVE_BASE"] ?? "/Users/barandincoguz/YerelAjanTest/ui-jarvis-20261222/live")
            .appendingPathComponent("ff")
        let evDir = baseDir.appendingPathComponent("ev")
        let workDir = baseDir.appendingPathComponent("is")
        try FileManager.default.createDirectory(at: evDir, withIntermediateDirectories: true)
        try FileManager.default.createDirectory(at: workDir, withIntermediateDirectories: true)
        // Use background mode in isolated test EV so cursor isn't hijacked during automated check while exercising real Freefall client.
        try "{\"bilgisayar_arkaplan\": true}\n".write(
            to: evDir.appendingPathComponent("ayar.json"),
            atomically: true,
            encoding: .utf8
        )

        let (store, _) = await MainActor.run {
            makeLiveStore(evDir: evDir, workDir: workDir, binURL: binURL)
        }
        defer {
            Task { await store.shutdown() }
        }

        await store.connect()
        #expect(await waitCondition(timeoutSeconds: 20) { store.connectionState.isReady })

        let sent = await store.sendMessage("Bilgisayarımı kullan. Calculator uygulamasında mevcut değeri sadece_oku=true ile oku.")
        #expect(sent)

        var sawActiveIndicator = false
        let triggered = await waitCondition(timeoutSeconds: 45) {
            if case .active = store.freefallState {
                sawActiveIndicator = true
                return true
            }
            return store.turns.last?.status.isTerminal == true
        }
        let ffState = await MainActor.run { store.freefallState }
        print("SCENARIO_5_TRIGGERED=\(triggered) sawActiveIndicator=\(sawActiveIndicator) state=\(ffState)")

        if sawActiveIndicator {
            await store.cancelActiveTask()
            let stopped = await waitCondition(timeoutSeconds: 20) {
                store.turns.last?.status.isTerminal == true
            }
            let status = await MainActor.run { store.turns.last?.status }
            print("SCENARIO_5_CANCEL stopped=\(stopped) status=\(status?.labelTR ?? "nil")")
            #expect(stopped)
            #expect(status == .canceled || status == .stopped || status == .userTookControl)
        } else {
            let status = await MainActor.run { store.turns.last?.status }
            let resp = await MainActor.run { store.turns.last?.finalResponse ?? "" }
            print("SCENARIO_5_NO_ACTIVE_INDICATOR status=\(status?.labelTR ?? "nil") resp=\(resp)")
            #expect(sawActiveIndicator)
        }

        await store.shutdown()
    }
}
