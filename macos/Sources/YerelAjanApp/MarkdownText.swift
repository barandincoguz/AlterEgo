import AppKit
import SwiftUI
import YerelAjanCore

struct MarkdownText: View {
    let text: String
    var font: Font = .body
    var color: Color = .primary

    var body: some View {
        VStack(alignment: .leading, spacing: Spacing.sm) {
            ForEach(Array(MarkdownBlocks.parse(text).enumerated()), id: \.offset) { _, block in
                blockView(block)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .textSelection(.enabled)
        .environment(\.openURL, OpenURLAction { url in
            LinkPolicy.isOpenable(url) ? .systemAction : .discarded
        })
    }

    @ViewBuilder
    private func blockView(_ block: MarkdownBlock) -> some View {
        switch block {
        case .heading(let level, let t):
            inline(t)
                .font(level <= 1 ? .title3.weight(.semibold) : .headline)
                .fixedSize(horizontal: false, vertical: true)
        case .paragraph(let t):
            inline(t)
                .fixedSize(horizontal: false, vertical: true)
        case .bullets(let items):
            VStack(alignment: .leading, spacing: Spacing.xs) {
                ForEach(Array(items.enumerated()), id: \.offset) { _, item in
                    HStack(alignment: .firstTextBaseline, spacing: Spacing.sm) {
                        Text("•").foregroundStyle(Color.secondary)
                        inline(item).fixedSize(horizontal: false, vertical: true)
                    }
                }
            }
        case .numbered(let items):
            VStack(alignment: .leading, spacing: Spacing.xs) {
                ForEach(Array(items.enumerated()), id: \.offset) { idx, item in
                    HStack(alignment: .firstTextBaseline, spacing: Spacing.sm) {
                        Text("\(idx + 1).").monospacedDigit().foregroundStyle(Color.secondary)
                        inline(item).fixedSize(horizontal: false, vertical: true)
                    }
                }
            }
        case .code(let c):
            CodeBlockView(code: c)
        }
    }

    private func inline(_ s: String) -> Text {
        let options = AttributedString.MarkdownParsingOptions(interpretedSyntax: .inlineOnlyPreservingWhitespace)
        if let attr = try? AttributedString(markdown: s, options: options) {
            return Text(attr).font(font).foregroundStyle(color)
        }
        return Text(s).font(font).foregroundStyle(color)
    }
}

struct CodeBlockView: View {
    let code: String
    @ViewState private var copied = false

    var body: some View {
        ZStack(alignment: .topTrailing) {
            ScrollView(.horizontal, showsIndicators: false) {
                Text(code)
                    .font(.system(.callout, design: .monospaced))
                    .fixedSize(horizontal: true, vertical: true)
                    .padding(Spacing.sm + 2)
                    .padding(.trailing, 28)
                    .frame(maxWidth: .infinity, alignment: .leading)
            }
            Button {
                NSPasteboard.general.clearContents()
                NSPasteboard.general.setString(code, forType: .string)
                copied = true
                Task {
                    try? await Task.sleep(for: .seconds(1.5))
                    copied = false
                }
            } label: {
                Image(systemName: copied ? "checkmark" : "doc.on.doc")
                    .font(.caption)
                    .padding(Spacing.xs + 2)
            }
            .buttonStyle(.borderless)
            .help("Kopyala")
            .accessibilityLabel("Kodu kopyala")
        }
        .background(
            RoundedRectangle(cornerRadius: Radius.control, style: .continuous)
                .fill(Color(nsColor: .controlBackgroundColor))
        )
        .overlay(
            RoundedRectangle(cornerRadius: Radius.control, style: .continuous)
                .strokeBorder(Color(nsColor: .separatorColor).opacity(0.5), lineWidth: 1)
        )
    }
}
