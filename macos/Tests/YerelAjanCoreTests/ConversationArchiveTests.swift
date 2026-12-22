import Foundation
import Testing
@testable import YerelAjanCore

private func tempDir() -> URL {
    FileManager.default.temporaryDirectory.appendingPathComponent("ya-arsiv-\(UUID().uuidString)")
}

@Suite("Conversation archive")
struct ConversationArchiveTests {
    @Test func archiveRedactsSensitive() throws {
        let dir = tempDir()
        defer { try? FileManager.default.removeItem(at: dir) }
        let archive = ConversationArchive(directory: dir)
        let conv = StoredConversation(turns: [
            StoredTurn(prompt: "GIZLI-ISTEM mailimi oku", answer: "GIZLI-YANIT", hassas: true),
            StoredTurn(prompt: "Selam", answer: "Merhaba", hassas: false),
        ])
        try archive.save(conv)
        let url = dir.appendingPathComponent(conv.id.uuidString.lowercased() + ".json")
        let text = try String(contentsOf: url, encoding: .utf8)
        #expect(!text.contains("GIZLI"))
        #expect(text.contains("(hassas tur saklanmadı)"))
        let perms = try FileManager.default.attributesOfItem(atPath: url.path)[.posixPermissions] as? Int
        #expect(perms == 0o600)
        let dirPerms = try FileManager.default.attributesOfItem(atPath: dir.path)[.posixPermissions] as? Int
        #expect(dirPerms == 0o700)
        let loaded = try #require(archive.load(id: conv.id))
        #expect(loaded.title == "Selam")
        #expect(loaded.turns[0].hassas && loaded.turns[0].prompt == "(hassas tur saklanmadı)")
    }

    @Test func titleFallsBackAndTruncates() throws {
        let dir = tempDir()
        defer { try? FileManager.default.removeItem(at: dir) }
        let archive = ConversationArchive(directory: dir)
        let onlySensitive = StoredConversation(turns: [StoredTurn(prompt: "x", answer: "y", hassas: true)])
        try archive.save(onlySensitive)
        #expect(archive.load(id: onlySensitive.id)?.title == "Sohbet")
        let long = StoredConversation(turns: [StoredTurn(prompt: String(repeating: "a", count: 100), answer: "y")])
        try archive.save(long)
        #expect(archive.load(id: long.id)?.title.count == 60)
    }

    @Test func archivePurges30Days() throws {
        let dir = tempDir()
        defer { try? FileManager.default.removeItem(at: dir) }
        let archive = ConversationArchive(directory: dir)
        let now = Date()
        let old = StoredConversation(updatedAt: now.addingTimeInterval(-31 * 86400), turns: [StoredTurn(prompt: "eski", answer: "a")])
        let fresh = StoredConversation(updatedAt: now.addingTimeInterval(-29 * 86400), turns: [StoredTurn(prompt: "yeni", answer: "a")])
        try archive.save(old)
        try archive.save(fresh)
        archive.purge(now: now)
        #expect(archive.load(id: old.id) == nil)
        #expect(archive.load(id: fresh.id) != nil)
        #expect(archive.list().map(\.id) == [fresh.id])
    }

    @Test func archiveSkipsCorruptFile() throws {
        let dir = tempDir()
        defer { try? FileManager.default.removeItem(at: dir) }
        let archive = ConversationArchive(directory: dir)
        let a = StoredConversation(updatedAt: Date(timeIntervalSinceNow: -60), turns: [StoredTurn(prompt: "a", answer: "b")])
        let b = StoredConversation(turns: [StoredTurn(prompt: "c", answer: "d")])
        try archive.save(a)
        try archive.save(b)
        try Data("{bozuk".utf8).write(to: dir.appendingPathComponent("\(UUID().uuidString.lowercased()).json"))
        #expect(archive.list().map(\.id) == [b.id, a.id])
        archive.deleteAll()
        #expect(archive.list().isEmpty)
    }
}

@Suite("Archive hijyeni")
struct ArchiveHygieneTests {
    @Test func purgeAndDeleteAllTouchOnlyUUIDRegularFiles() throws {
        let dir = tempDir()
        defer { try? FileManager.default.removeItem(at: dir) }
        let archive = ConversationArchive(directory: dir)
        let eski = StoredConversation(updatedAt: Date(timeIntervalSinceNow: -40 * 86400), turns: [StoredTurn(prompt: "e", answer: "a")])
        try archive.save(eski)
        let notlar = dir.appendingPathComponent("notes.json")
        try Data("{}".utf8).write(to: notlar)
        let hedef = FileManager.default.temporaryDirectory.appendingPathComponent("ya-hedef-\(UUID().uuidString).json")
        try Data("{}".utf8).write(to: hedef)
        defer { try? FileManager.default.removeItem(at: hedef) }
        let link = dir.appendingPathComponent("\(UUID().uuidString.lowercased()).json")
        try FileManager.default.createSymbolicLink(at: link, withDestinationURL: hedef)

        archive.purge()
        #expect(archive.load(id: eski.id) == nil)
        #expect(FileManager.default.fileExists(atPath: notlar.path))
        #expect((try? FileManager.default.destinationOfSymbolicLink(atPath: link.path)) != nil)

        let taze = StoredConversation(turns: [StoredTurn(prompt: "t", answer: "a")])
        try archive.save(taze)
        archive.deleteAll()
        #expect(archive.list().isEmpty)
        #expect(FileManager.default.fileExists(atPath: notlar.path))
        #expect((try? FileManager.default.destinationOfSymbolicLink(atPath: link.path)) != nil)
        #expect(FileManager.default.fileExists(atPath: hedef.path))
    }
}

@Suite("Housekeeping ve yüzey mantığı")
struct HousekeepingTests {
    @Test func staleVoiceFilesOnlyRegularOldSes() throws {
        let dir = tempDir()
        try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: dir) }
        let eski = dir.appendingPathComponent("ses-eski.wav")
        let taze = dir.appendingPathComponent("ses-taze.wav")
        let baska = dir.appendingPathComponent("baska.wav")
        for u in [eski, taze, baska] { try Data("x".utf8).write(to: u) }
        let now = Date()
        try FileManager.default.setAttributes([.modificationDate: now.addingTimeInterval(-700)], ofItemAtPath: eski.path)
        try FileManager.default.setAttributes([.modificationDate: now.addingTimeInterval(-700)], ofItemAtPath: baska.path)
        let hedef = dir.appendingPathComponent("hedef.txt")
        try Data("x".utf8).write(to: hedef)
        let link = dir.appendingPathComponent("ses-link.wav")
        try FileManager.default.createSymbolicLink(at: link, withDestinationURL: hedef)
        #expect(Housekeeping.purgeStaleVoiceFiles(in: dir, now: now) == 1)
        #expect(!FileManager.default.fileExists(atPath: eski.path))
        #expect(FileManager.default.fileExists(atPath: taze.path))
        #expect(FileManager.default.fileExists(atPath: baska.path))
        #expect((try? FileManager.default.destinationOfSymbolicLink(atPath: link.path)) != nil)
    }

    @Test func linkPolicyAllowsOnlyHttp() {
        #expect(LinkPolicy.isOpenable(URL(string: "https://example.com")!))
        #expect(LinkPolicy.isOpenable(URL(string: "http://example.com")!))
        #expect(!LinkPolicy.isOpenable(URL(string: "file:///etc/hosts")!))
        #expect(!LinkPolicy.isOpenable(URL(string: "shortcuts://run-shortcut?name=x")!))
        #expect(!LinkPolicy.isOpenable(URL(string: "yerelajan://sor?metin=x")!))
    }

    @Test func approvalHasSingleSurface() {
        #expect(CapsuleLogic.approvalSurface(mainWindowKey: true, commandBarVisible: false) == .sheet)
        #expect(CapsuleLogic.approvalSurface(mainWindowKey: true, commandBarVisible: true) == .commandBar)
        #expect(CapsuleLogic.approvalSurface(mainWindowKey: false, commandBarVisible: true) == .commandBar)
        #expect(CapsuleLogic.approvalSurface(mainWindowKey: false, commandBarVisible: false) == .capsule)
    }
}
