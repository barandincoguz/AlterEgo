import Foundation

public enum LinkPolicy {
    /// Yanıt metnindeki bağlantılardan yalnız http/https açılır.
    public static func isOpenable(_ url: URL) -> Bool {
        guard let scheme = url.scheme?.lowercased() else { return false }
        return scheme == "http" || scheme == "https"
    }
}

public enum Housekeeping {
    /// `ses-*.wav` artıklarını siler (yalnız düz dosya, sembolik bağ değil).
    @discardableResult
    public static func purgeStaleVoiceFiles(in directory: URL, olderThan seconds: TimeInterval = 600, now: Date = .now) -> Int {
        let fm = FileManager.default
        let keys: [URLResourceKey] = [.contentModificationDateKey, .isRegularFileKey, .isSymbolicLinkKey]
        let items = (try? fm.contentsOfDirectory(at: directory, includingPropertiesForKeys: keys)) ?? []
        var removed = 0
        for url in items {
            let name = url.lastPathComponent
            guard name.hasPrefix("ses-"), url.pathExtension == "wav",
                  let v = try? url.resourceValues(forKeys: Set(keys)),
                  v.isRegularFile == true, v.isSymbolicLink != true,
                  let modified = v.contentModificationDate,
                  now.timeIntervalSince(modified) > seconds else { continue }
            if (try? fm.removeItem(at: url)) != nil { removed += 1 }
        }
        return removed
    }

    public static var defaultTempDirectory: URL {
        FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent(".yerelajan/tmp", isDirectory: true)
    }
}
