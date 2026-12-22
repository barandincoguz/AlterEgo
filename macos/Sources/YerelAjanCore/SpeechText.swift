import Foundation

public enum SpeechText {
    /// Markdown'ı düz metne çevirip ilk `limit` karakteri döndürür; okunacak bir şey yoksa nil.
    public static func prepare(markdown: String, limit: Int = 300) -> String? {
        let plain = MarkdownBlocks.plainText(markdown).trimmingCharacters(in: .whitespacesAndNewlines)
        guard !plain.isEmpty else { return nil }
        return String(plain.prefix(limit))
    }
}
