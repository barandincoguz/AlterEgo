import Foundation

public struct StoredTurn: Codable, Equatable, Sendable {
    public var prompt: String
    public var answer: String
    public var hassas: Bool
    public var date: Date
    // Eski kayıtlarda bu alanlar yok.
    public var task: String?
    public var files: [DeliveredFile]?

    public init(prompt: String, answer: String, hassas: Bool = false, date: Date = Date(), task: String? = nil, files: [DeliveredFile]? = nil) {
        self.prompt = prompt
        self.answer = answer
        self.hassas = hassas
        self.date = date
        self.task = task
        self.files = files
    }
}

public struct StoredConversation: Codable, Identifiable, Sendable {
    public var id: UUID
    public var title: String
    public var updatedAt: Date
    public var turns: [StoredTurn]

    public init(id: UUID = UUID(), title: String = "Sohbet", updatedAt: Date = Date(), turns: [StoredTurn] = []) {
        self.id = id
        self.title = title
        self.updatedAt = updatedAt
        self.turns = turns
    }
}

/// `~/.alterego/sohbetler/<uuid>.json` (0600, dizin 0700). Hassas turların metni diske yazılmaz.
public final class ConversationArchive: @unchecked Sendable {
    public static let redactedText = "(hassas tur saklanmadı)"
    private let directory: URL
    private let fm = FileManager.default

    public init(directory: URL) {
        self.directory = directory
    }

    public static var defaultDirectory: URL {
        FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent(".alterego/sohbetler", isDirectory: true)
    }

    private static func title(for turns: [StoredTurn]) -> String {
        guard let first = turns.first(where: { !$0.hassas }) else { return "Sohbet" }
        let flat = first.prompt.split(whereSeparator: \.isNewline).joined(separator: " ")
            .trimmingCharacters(in: .whitespaces)
        return flat.isEmpty ? "Sohbet" : String(flat.prefix(60))
    }

    private func makeEncoder() -> JSONEncoder {
        let e = JSONEncoder()
        e.dateEncodingStrategy = .iso8601
        return e
    }

    private func makeDecoder() -> JSONDecoder {
        let d = JSONDecoder()
        d.dateDecodingStrategy = .iso8601
        return d
    }

    private func fileURL(_ id: UUID) -> URL {
        directory.appendingPathComponent(id.uuidString.lowercased() + ".json")
    }

    private func ensureDirectory() throws {
        try fm.createDirectory(at: directory, withIntermediateDirectories: true, attributes: [.posixPermissions: 0o700])
    }

    public func save(_ c: StoredConversation) throws {
        try ensureDirectory()
        var safe = c
        safe.title = Self.title(for: c.turns)
        safe.turns = c.turns.map { t in
            var t = t
            if t.hassas {
                t.prompt = Self.redactedText
                t.answer = Self.redactedText
                t.task = nil
                t.files = nil
            }
            return t
        }
        let data = try makeEncoder().encode(safe)
        let target = fileURL(c.id)
        let temp = directory.appendingPathComponent(".\(UUID().uuidString).tmp")
        guard fm.createFile(atPath: temp.path, contents: data, attributes: [.posixPermissions: 0o600]) else {
            throw CocoaError(.fileWriteUnknown)
        }
        do {
            if fm.fileExists(atPath: target.path) {
                _ = try fm.replaceItemAt(target, withItemAt: temp)
            } else {
                try fm.moveItem(at: temp, to: target)
            }
            try fm.setAttributes([.posixPermissions: 0o600], ofItemAtPath: target.path)
        } catch {
            try? fm.removeItem(at: temp)
            throw error
        }
    }

    private func jsonFiles() -> [URL] {
        let keys: [URLResourceKey] = [.contentModificationDateKey, .isRegularFileKey, .isSymbolicLinkKey]
        let items = (try? fm.contentsOfDirectory(at: directory, includingPropertiesForKeys: keys)) ?? []
        return items.filter { url in
            guard url.pathExtension == "json",
                  UUID(uuidString: url.deletingPathExtension().lastPathComponent) != nil,
                  let v = try? url.resourceValues(forKeys: Set(keys)),
                  v.isRegularFile == true, v.isSymbolicLink != true else { return false }
            return true
        }
    }

    private func read(_ url: URL) -> StoredConversation? {
        guard let data = try? Data(contentsOf: url) else { return nil }
        return try? makeDecoder().decode(StoredConversation.self, from: data)
    }

    public func list() -> [StoredConversation] {
        jsonFiles().compactMap(read).sorted { $0.updatedAt > $1.updatedAt }
    }

    public func load(id: UUID) -> StoredConversation? {
        read(fileURL(id))
    }

    public func purge(olderThan days: Int = 30, now: Date = .now) {
        let cutoff = now.addingTimeInterval(-Double(days) * 86400)
        for url in jsonFiles() {
            let stamp = read(url)?.updatedAt
                ?? (try? url.resourceValues(forKeys: [.contentModificationDateKey]).contentModificationDate)
                ?? now
            if stamp < cutoff {
                try? fm.removeItem(at: url)
            }
        }
    }

    public func deleteAll() {
        for url in jsonFiles() {
            try? fm.removeItem(at: url)
        }
    }
}
