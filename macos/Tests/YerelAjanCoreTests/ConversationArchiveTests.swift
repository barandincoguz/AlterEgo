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
