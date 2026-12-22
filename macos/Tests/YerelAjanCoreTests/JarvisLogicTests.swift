import Foundation
import Testing
@testable import YerelAjanCore

@Suite struct JarvisLogicTests {
    @Test func wavHeader() {
        let h = WAVWriter.header(sampleRate: 16000, channels: 1, bitsPerSample: 16, dataBytes: 3200)
        #expect(h.count == 44)
        #expect(String(decoding: h[0..<4], as: UTF8.self) == "RIFF")
        #expect(String(decoding: h[8..<12], as: UTF8.self) == "WAVE")
        let rate = h[24..<28].enumerated().reduce(0) { $0 | Int($1.element) << (8 * $1.offset) }
        #expect(rate == 16000)
        let size = h[4..<8].enumerated().reduce(0) { $0 | Int($1.element) << (8 * $1.offset) }
        #expect(size == 36 + 3200)
    }

    @Test func speechTextStripsMarkupAndCaps() {
        #expect(SpeechText.prepare(markdown: "**Saat** 14:30") == "Saat 14:30")
        #expect(SpeechText.prepare(markdown: "  \n ") == nil)
        #expect(SpeechText.prepare(markdown: String(repeating: "a", count: 500))?.count == 300)
    }

    @Test func sesCommandAndEventCodec() throws {
        let line = try ClientCommand.ses(istek: "s1", dosya: "/a/ses-1.wav").encodedLine()
        let obj = try #require(try JSONSerialization.jsonObject(with: line) as? [String: String])
        #expect(obj == ["tur": "ses", "istek": "s1", "dosya": "/a/ses-1.wav"])
    }

    @Test func tapUnderThreshold() {
        var d = HoldDetector()
        d.press(at: 0)
        #expect(d.release(at: 0.2) == .tap)
    }

    @Test func holdBeganOnce() {
        var d = HoldDetector()
        d.press(at: 0)
        #expect(d.tick(at: 0.1) == nil)
        #expect(d.tick(at: 0.31) == .holdBegan)
        #expect(d.tick(at: 0.5) == nil)
        #expect(d.release(at: 1.0) == .holdEnded)
    }

    @Test func parsesListsAndCode() {
        let s = "**Hava:** iyi\n- a\n- b\n```\nx=1\n```"
        #expect(MarkdownBlocks.parse(s) == [
            .paragraph("**Hava:** iyi"), .bullets(["a", "b"]), .code("x=1"),
        ])
    }

    @Test func parsesHeadingNumberedAndUnclosedFence() {
        let s = "## Başlık\n\n1. bir\n2. iki\n\nson\nsatır\n```swift\nlet a = 1"
        #expect(MarkdownBlocks.parse(s) == [
            .heading(2, "Başlık"), .numbered(["bir", "iki"]), .paragraph("son\nsatır"), .code("let a = 1"),
        ])
    }

    @Test func plainTextStripsMarkup() {
        #expect(MarkdownBlocks.plainText("**Dolar/TL: ~51** `x`") == "Dolar/TL: ~51 x")
        #expect(MarkdownBlocks.plainText("# Başlık\n- a\n1. b") == "Başlık\na\nb")
    }

    @Test func capsuleRules() {
        #expect(CapsuleLogic.mode(isBusy: true, hasApproval: true, mainWindowKey: true, commandBarVisible: false) == .hidden)
        #expect(CapsuleLogic.mode(isBusy: true, hasApproval: false, mainWindowKey: false, commandBarVisible: true) == .hidden)
        #expect(CapsuleLogic.mode(isBusy: true, hasApproval: true, mainWindowKey: false, commandBarVisible: false) == .approval)
        #expect(CapsuleLogic.mode(isBusy: true, hasApproval: false, mainWindowKey: false, commandBarVisible: false) == .compact)
        #expect(CapsuleLogic.mode(isBusy: false, hasApproval: false, mainWindowKey: false, commandBarVisible: false) == .hidden)
        #expect(CapsuleLogic.mode(isBusy: true, hasApproval: true, mainWindowKey: false, commandBarVisible: true) == .hidden)
    }

    @Test func countdown() {
        let t = Date(timeIntervalSince1970: 1000)
        let c = ApprovalCountdown(receivedAt: t)
        #expect(c.remaining(at: t.addingTimeInterval(30)) == 90)
        #expect(!c.expired(at: t.addingTimeInterval(119)))
        #expect(c.expired(at: t.addingTimeInterval(120)))
        #expect(c.remaining(at: t.addingTimeInterval(500)) == 0)
    }

    @Test func approvalGate() {
        let t = Date(timeIntervalSince1970: 5000)
        let fits = ApprovalGate(shownAt: t, needsScroll: false)
        #expect(!fits.canApprove(at: t.addingTimeInterval(0.5), seenEnd: false, expired: false))
        #expect(fits.canApprove(at: t.addingTimeInterval(1.0), seenEnd: false, expired: false))
        let long = ApprovalGate(shownAt: t, needsScroll: true)
        #expect(!long.canApprove(at: t.addingTimeInterval(2), seenEnd: false, expired: false))
        #expect(long.canApprove(at: t.addingTimeInterval(2), seenEnd: true, expired: false))
        #expect(!fits.canApprove(at: t.addingTimeInterval(2), seenEnd: true, expired: true))
    }

    @Test func approvalGateFailsClosed() {
        let t = Date(timeIntervalSince1970: 9000)
        let later = t.addingTimeInterval(1.0)
        for text in ["", String(repeating: "a", count: 60)] {
            let g = ApprovalGate(shownAt: t, needsScroll: ApprovalGate.initialNeedsScroll(ayrinti: text))
            #expect(g.canApprove(at: later, seenEnd: false, expired: false))
        }
        for text in [String(repeating: "a", count: 300), "a\nb"] {
            let n = ApprovalGate.initialNeedsScroll(ayrinti: text)
            #expect(n == nil)
            let g = ApprovalGate(shownAt: t, needsScroll: n)
            #expect(!g.canApprove(at: t.addingTimeInterval(5), seenEnd: false, expired: false))
            #expect(g.canApprove(at: t.addingTimeInterval(5), seenEnd: true, expired: false))
        }
        #expect(ApprovalGate.needsScroll(content: 0, container: 100) == nil)
        #expect(ApprovalGate.needsScroll(content: 100, container: 0) == nil)
        #expect(ApprovalGate.needsScroll(content: 50, container: 100) == false)
        #expect(ApprovalGate.needsScroll(content: 400, container: 100) == true)
        let measured = ApprovalGate(shownAt: t, needsScroll: ApprovalGate.needsScroll(content: 50, container: 100))
        #expect(!measured.canApprove(at: t.addingTimeInterval(0.5), seenEnd: false, expired: false))
        #expect(measured.canApprove(at: later, seenEnd: false, expired: false))
    }
}
