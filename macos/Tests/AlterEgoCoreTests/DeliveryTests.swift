import Foundation
import Testing
@testable import AlterEgoCore

private func waitUntil(_ condition: @MainActor () -> Bool) async -> Bool {
    for _ in 0..<150 {
        if await condition() { return true }
        try? await Task.sleep(for: .milliseconds(10))
    }
    return await condition()
}

private func file(_ path: String, _ change: DeliveredFile.Change = .created, undo: Bool = true) -> DeliveredFile {
    DeliveredFile(path: path, change: change, canUndo: undo)
}

@Suite("Teslim kartı")
struct DeliveryTests {
    private func makeStore(archive: ConversationArchive? = nil) async -> (SessionStore, MockStdioTransport) {
        let mock = MockStdioTransport()
        let store = await MainActor.run { SessionStore(transportFactory: { mock }, archive: archive) }
        await store.connect()
        await mock.emit(.event(.gecmis(istek: "init", veriler: [], ozel: false)))
        #expect(await waitUntil { store.connectionState.isReady })
        return (store, mock)
    }

    private func run(_ store: SessionStore, _ mock: MockStdioTransport, durum: String = "tamam", kanit: String? = "dogrulandi",
                     ekran: String? = nil, files: [DeliveredFile] = [], hassas: Bool = false, devam: Bool = false) async {
        _ = await store.sendMessage("karar yaz")
        guard case .sohbet(let id, _) = await mock.recordedCommands().last else { Issue.record("sohbet yok"); return }
        await mock.emit(.event(.basladi(istek: id)))
        await mock.emit(.event(.arac(istek: id, ad: "dosya_yaz", uygulama: nil, sadeceOku: false, surus: false)))
        await mock.emit(.event(.sonuc(istek: id, gorev: "g1", durum: durum, yanit: "Yazdım.", kanit: kanit, sure: 2, ekranSonucu: ekran,
                                      hassas: hassas, teslim: files, devam: devam)))
        #expect(await waitUntil { store.turns.last?.status.isTerminal == true })
    }

    @Test("Teslim alanı çözülür; alan yoksa ve bozuk öğelerde liste boş kalır")
    func decode() {
        let line = Data("""
        {"tur":"sonuc","istek":"r","durum":"tamam","hassas":false,"teslim":[{"yol":"/a/karar.md","islem":"yeni","geri_alinabilir":true,"ek":1},\
        {"yol":"","islem":"yeni"},{"yol":"/b","islem":"bilinmeyen"},5]}
        """.utf8)
        guard case .event(.sonuc(_, _, _, _, _, _, _, _, let files, _)) = StdioDecoder.decode(lineData: line) else { Issue.record("çözülmedi"); return }
        #expect(files == [file("/a/karar.md")])
        let eski = Data("{\"tur\":\"sonuc\",\"istek\":\"r\",\"durum\":\"tamam\"}".utf8)
        guard case .event(.sonuc(_, _, _, _, _, _, _, _, let bos, let devam)) = StdioDecoder.decode(lineData: eski) else { Issue.record("çözülmedi"); return }
        #expect(bos.isEmpty && !devam)
    }

    @Test("Rozet yalnız bilineni söyler: içerik doğrulandı demez")
    func badge() {
        let a = file("/x/karar.md"), b = file("/x/t.xlsx", .changed), sil = file("/x/s.txt", .trashed)
        #expect(TaskOutcomeStatus.completedVerified.label(files: [a]) == "Kaydedildi: karar.md")
        #expect(TaskOutcomeStatus.completed.label(files: [a, b, sil]) == "2 dosya kaydedildi")
        #expect(TaskOutcomeStatus.completedVerified.label(files: [sil]) == TaskOutcomeStatus.completed.labelTR)
        #expect(TaskOutcomeStatus.completedVerified.label(files: []) == TaskOutcomeStatus.completedVerified.labelTR)
        #expect(TaskOutcomeStatus.unverified.label(files: [a]) == TaskOutcomeStatus.unverified.labelTR)
        let uzun = TaskOutcomeStatus.completed.label(files: [file("/x/" + String(repeating: "uzun-ad-", count: 12) + "son.md")])
        #expect(uzun.count < 60 && uzun.hasSuffix("son.md"))
    }

    @Test("Program ve betikler tek tıkla çalıştırılmaz")
    func openable() {
        for ad in ["a.md", "b.xlsx", "c.png", "d.PDF", "adsiz"] { #expect(file("/x/" + ad).opensSafely, "\(ad)") }
        for ad in ["a.command", "b.SH", "c.app", "d.pkg", "e.scpt", "f.workflow", "g.py", "h.html.terminal", "i.dmg", "j.webloc"] {
            #expect(!file("/x/" + ad).opensSafely, "\(ad)")
        }
        #expect(!file("/x/a.md", .trashed).opensSafely)
        #expect(file(NSHomeDirectory() + "/Documents/a.md").folder == "~/Documents")
    }

    @Test("Uzantısı söylemese de çalıştırılabilen dosya tek tıkla açılmaz")
    func openableByContent() throws {
        let dir = FileManager.default.temporaryDirectory.appendingPathComponent("teslim-\(UUID().uuidString)")
        try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: dir) }
        func write(_ name: String, mode: Int) throws -> String {
            let path = dir.appendingPathComponent(name).path
            try Data("echo x\n".utf8).write(to: URL(fileURLWithPath: path))
            try FileManager.default.setAttributes([.posixPermissions: mode], ofItemAtPath: path)
            return path
        }
        #expect(!file(try write("Fatura Aralik", mode: 0o755)).opensSafely)
        #expect(file(try write("notlar", mode: 0o644)).opensSafely)
        #expect(file(try write("rapor.pdf", mode: 0o644)).opensSafely)
        let link = dir.appendingPathComponent("belge.pdf").path
        try FileManager.default.createSymbolicLink(atPath: link, withDestinationPath: try write("kurgu.command", mode: 0o755))
        #expect(!file(link).opensSafely)
        let bound = try write("not.txt", mode: 0o644)  // dosyaya özel "şununla aç" bağı Terminal'i seçebilir
        #expect(setxattr(bound, "com.apple.LaunchServices.OpenWith", "x", 1, 0, 0) == 0)
        #expect(!file(bound).opensSafely)
    }

    @Test("Geri al yalnız o görevi ve dosyayı ister; sonucu karta işler")
    func undo() async {
        let (store, mock) = await makeStore()
        await run(store, mock, files: [file("/x/a.md"), file("/x/b.md", .changed)])
        let turn = await MainActor.run { store.turns.last! }
        await store.undo(turnID: turn.id, path: "/x/a.md")
        guard case .geriAl(let id, let gorev, let yol) = await mock.recordedCommands().last else { Issue.record("geri_al yok"); return }
        #expect(gorev == "g1" && yol == "/x/a.md")
        #expect(await MainActor.run { store.turns.last?.files.first?.undoState } == .pending)
        let line = Data("{\"tur\":\"geri_alindi\",\"istek\":\"\(id)\",\"gorev\":\"g1\",\"veriler\":[{\"yol\":\"/x/a.md\",\"durum\":\"geri_alindi\"}]}".utf8)
        await mock.emit(StdioDecoder.decode(lineData: line).asOutput)
        #expect(await waitUntil { store.turns.last?.files.first?.undoState == .done })
        #expect(await MainActor.run { store.turns.last?.files.last?.undoState } == DeliveredFile.UndoState.none)

        await store.undo(turnID: turn.id, path: "/x/b.md")
        guard case .geriAl(let id2, _, _) = await mock.recordedCommands().last else { Issue.record("geri_al yok"); return }
        await mock.emit(.event(.geriAlindi(istek: id2, gorev: "g1", veriler: [UndoResult(path: "/x/b.md", ok: false, reason: "Sonradan değişmiş.")])))
        #expect(await waitUntil { store.turns.last?.files.last?.undoState == .failed("Sonradan değişmiş.") })
    }

    @Test("Defterde kalmamış dosya sonsuza dek beklemez")
    func undoEmptyReply() async {
        let (store, mock) = await makeStore()
        await run(store, mock, files: [file("/x/a.md")])
        let turnID = await MainActor.run { store.turns.last!.id }
        await store.undo(turnID: turnID, path: "/x/a.md")
        guard case .geriAl(let id, _, _) = await mock.recordedCommands().last else { Issue.record("geri_al yok"); return }
        await mock.emit(.event(.geriAlindi(istek: id, gorev: "g1", veriler: [])))
        #expect(await waitUntil { if case .failed = store.turns.last?.files.first?.undoState { return true }; return false })
        await store.undo(turnID: turnID, path: "/x/a.md")
        guard case .geriAl(let id2, _, _) = await mock.recordedCommands().last else { Issue.record("geri_al yok"); return }
        #expect(id2 != id)
        await mock.emit(.event(.hata(istek: id2, kod: "mesgul_veya_gecersiz_kimlik", neden: nil)))
        #expect(await waitUntil { if case .failed = store.turns.last?.files.first?.undoState { return true }; return false })
    }

    @Test("Kart arşivlenir, açılan sohbette geri gelir; hassas görevin dosya yolu diske yazılmaz; eski kayıt açılır")
    func archive() async throws {
        let dir = FileManager.default.temporaryDirectory.appendingPathComponent("ya-teslim-\(UUID().uuidString)")
        defer { try? FileManager.default.removeItem(at: dir) }
        let archive = ConversationArchive(directory: dir)
        let (store, mock) = await makeStore(archive: archive)
        await run(store, mock, files: [file("/x/a.md")])
        #expect(await waitUntil { archive.list().first?.turns.count == 1 })
        let id = await MainActor.run { store.currentConversationID }
        let stored = try #require(archive.load(id: id)?.turns.first)
        #expect(stored.files == [file("/x/a.md")] && stored.task == "g1")
        await store.openConversation(id: id)
        #expect(await MainActor.run { store.turns.last?.files } == [file("/x/a.md")])
        guard case .gecmisYukle(_, let sent) = await mock.recordedCommands().last else { Issue.record("gecmis_yukle yok"); return }
        #expect(sent.last?.gorev == "g1" && sent.last?.asistan.contains("/x/a.md") == true)

        let gizli = StoredConversation(turns: [StoredTurn(prompt: "p", answer: "c", hassas: true, task: "g9", files: [file("/x/gizli-ad.md")])])
        try archive.save(gizli)
        #expect(archive.load(id: gizli.id)?.turns.first?.files?.isEmpty ?? true)
        let ham = try String(contentsOf: dir.appendingPathComponent(gizli.id.uuidString.lowercased() + ".json"), encoding: .utf8)
        #expect(!ham.contains("gizli-ad"))

        let eskiID = UUID()
        let eski = "{\"id\":\"\(eskiID.uuidString)\",\"title\":\"t\",\"updatedAt\":\"2026-12-01T10:00:00Z\",\"turns\":[{\"prompt\":\"p\",\"answer\":\"c\",\"hassas\":false,\"date\":\"2026-12-01T10:00:00Z\"}]}"
        try Data(eski.utf8).write(to: dir.appendingPathComponent(eskiID.uuidString.lowercased() + ".json"))
        #expect(archive.load(id: eskiID)?.turns.first?.answer == "c")
    }

    @Test("Yarım kalan görev tek tıkla sürer; biten ya da eski görevde seçenek çıkmaz")
    func resume() async {
        let (store, mock) = await makeStore()
        await run(store, mock, durum: "durduruldu", kanit: "eksik", ekran: "kullanici_devraldi", devam: true)
        #expect(await MainActor.run { store.canResume(store.turns.last!) })
        await store.resumeLastTask()
        guard case .sohbet(_, let metin) = await mock.recordedCommands().last else { Issue.record("sohbet yok"); return }
        #expect(metin == "devam et")
        #expect(await MainActor.run { store.canResume(store.turns.last!) } == false)

        let (iki, mock2) = await makeStore()
        await run(iki, mock2, durum: "durduruldu", kanit: "eksik")  // arka plan işi saklamadı (ör. içinde parola vardı)
        #expect(await MainActor.run { iki.canResume(iki.turns.last!) } == false)
    }

    @Test("Arka plan yeniden başlayınca yarım işin kaydı yoktur; düğme de kalkar")
    func resumeGoneAfterRestart() async {
        let (store, mock) = await makeStore()
        await run(store, mock, durum: "sure", kanit: "eksik", devam: true)
        #expect(await MainActor.run { store.turns.last?.resumable } == true)
        await mock.finishStream(exitCode: 1)
        #expect(await waitUntil { store.turns.last?.resumable == false })

        let (iki, mock2) = await makeStore()
        await run(iki, mock2, durum: "sure", kanit: "eksik", devam: true)
        await iki.reconnect()  // ⌘R da yeni süreç başlatır
        #expect(await MainActor.run { iki.turns.last?.resumable } == false)
    }

    @Test("Bitiş bildirimi: içerik sızmaz, uygulama öndeyken ve durdurunca çıkmaz")
    func notice() {
        func turn(_ s: TaskOutcomeStatus, _ f: [DeliveredFile] = []) -> ConversationTurn {
            ConversationTurn(requestID: "r", userPrompt: "gizli istek", finalResponse: "gizli yanıt", status: s, files: f)
        }
        let n = FinishNotice.make(for: turn(.completed, [file("/x/maas.xlsx")]), appActive: false, commandBarVisible: false)
        #expect(n?.title == "AlterEgo işi bitirdi" && n?.body == "1 dosya hazır. Görmek için tıklayın.")
        let tum = [n?.title, n?.body].compactMap { $0 }.joined()
        #expect(!tum.contains("gizli") && !tum.contains("maas"))
        #expect(FinishNotice.make(for: turn(.answered), appActive: false, commandBarVisible: false)?.body == "Görmek için tıklayın.")
        #expect(FinishNotice.make(for: turn(.denied), appActive: false, commandBarVisible: false)?.title == "AlterEgo durdu: onay verilmedi")
        #expect(FinishNotice.make(for: turn(.completed), appActive: true, commandBarVisible: false) == nil)
        #expect(FinishNotice.make(for: turn(.completed), appActive: false, commandBarVisible: true) == nil)
        #expect(FinishNotice.make(for: turn(.canceled), appActive: false, commandBarVisible: false) == nil)
        #expect(FinishNotice.make(for: turn(.running), appActive: false, commandBarVisible: false) == nil)
    }
}

private extension DecodeResult {
    var asOutput: TransportOutput {
        if case .event(let e) = self { return .event(e) }
        return .terminated(exitCode: 99)
    }
}
