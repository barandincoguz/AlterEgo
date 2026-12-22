import Foundation
import Testing
@testable import YerelAjanCore

@Suite struct JarvisLogicTests {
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
}
