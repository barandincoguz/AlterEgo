import AVFoundation
import YerelAjanCore

@MainActor
final class Speaker {
    static let shared = Speaker()
    static let defaultsKey = "sesliYanit"

    private let synth = AVSpeechSynthesizer()

    static var isEnabled: Bool {
        UserDefaults.standard.bool(forKey: defaultsKey)
    }

    func speak(markdown: String) {
        guard let text = SpeechText.prepare(markdown: markdown) else { return }
        stop()
        let utterance = AVSpeechUtterance(string: text)
        utterance.voice = AVSpeechSynthesisVoice(language: "tr-TR")
        synth.speak(utterance)
    }

    func stop() {
        if synth.isSpeaking { synth.stopSpeaking(at: .immediate) }
    }
}
