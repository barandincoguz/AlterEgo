@preconcurrency import AVFoundation
import Observation
import AlterEgoCore

/// Dalga göstergesinin beslendiği kayıt durumu.
@MainActor
@Observable
final class VoiceMeter {
    static let shared = VoiceMeter()
    var isRecording = false
    var levels: [Float] = Array(repeating: 0, count: 24)

    func push(_ level: Float) {
        levels.removeFirst()
        levels.append(level)
    }
}

private final class PCMBox: @unchecked Sendable {
    private let lock = NSLock()
    private var data = Data()
    func append(_ d: Data) { lock.lock(); data.append(d); lock.unlock() }
    func take() -> Data { lock.lock(); defer { lock.unlock() }; let d = data; data = Data(); return d }
}

@MainActor
final class VoiceRecorder {
    private nonisolated static let rate = 16000
    private static let minSeconds = 0.4

    private var engine: AVAudioEngine?
    private let box = PCMBox()
    private var running = false

    func start() throws {
        guard !running else { return }
        switch AVCaptureDevice.authorizationStatus(for: .audio) {
        case .authorized:
            break
        case .notDetermined:
            AVCaptureDevice.requestAccess(for: .audio) { _ in }
            throw VoiceError.permissionPending
        default:
            throw VoiceError.permissionDenied
        }
        let engine = AVAudioEngine()
        let input = engine.inputNode
        let inFormat = input.outputFormat(forBus: 0)
        guard inFormat.sampleRate > 0,
              inFormat.channelCount > 0,
              let outFormat = AVAudioFormat(commonFormat: .pcmFormatInt16, sampleRate: Double(Self.rate), channels: 1, interleaved: true),
              let converter = AVAudioConverter(from: inFormat, to: outFormat) else {
            engine.stop()
            throw VoiceError.engineFailure
        }
        _ = box.take()
        input.installTap(onBus: 0, bufferSize: 2048, format: inFormat,
                         block: Self.makeTap(converter: converter, inRate: inFormat.sampleRate, outFormat: outFormat, box: box))
        do {
            try engine.start()
        } catch {
            input.removeTap(onBus: 0)
            engine.stop()
            throw VoiceError.engineFailure
        }
        self.engine = engine
        running = true
        VoiceMeter.shared.isRecording = true
    }

    /// Ses iş parçacığında çalışır; MainActor'a bağlı olmamalı.
    private nonisolated static func makeTap(converter: AVAudioConverter, inRate: Double, outFormat: AVAudioFormat,
                                            box: PCMBox) -> AVAudioNodeTapBlock {
        return { buffer, _ in
            let capacity = AVAudioFrameCount(Double(buffer.frameLength) * Double(rate) / inRate) + 64
            guard let out = AVAudioPCMBuffer(pcmFormat: outFormat, frameCapacity: capacity) else { return }
            nonisolated(unsafe) var supplied = false
            var error: NSError?
            converter.convert(to: out, error: &error) { _, status in
                if supplied { status.pointee = .noDataNow; return nil }
                supplied = true
                status.pointee = .haveData
                return buffer
            }
            guard error == nil, out.frameLength > 0, let ch = out.int16ChannelData else { return }
            let samples = UnsafeBufferPointer(start: ch[0], count: Int(out.frameLength))
            box.append(Data(buffer: samples))
            let peak = samples.reduce(Int16(0)) { max($0, $1 == .min ? .max : abs($1)) }
            let level = min(1, Float(peak) / 12000)
            Task { @MainActor in VoiceMeter.shared.push(level) }
        }
    }

    /// Kaydı bitirir; 0,4 sn'den kısaysa ya da yazılamazsa nil.
    func stop() -> URL? {
        guard running else { return nil }
        running = false
        if let engine {
            engine.inputNode.removeTap(onBus: 0)
            engine.stop()
            self.engine = nil
        }
        VoiceMeter.shared.isRecording = false
        VoiceMeter.shared.levels = Array(repeating: 0, count: VoiceMeter.shared.levels.count)
        let pcm = box.take()
        let seconds = Double(pcm.count) / Double(Self.rate * 2)
        guard seconds >= Self.minSeconds else { return nil }
        let dir = FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent(".alterego/tmp")
        do {
            try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true,
                                                    attributes: [.posixPermissions: 0o700])
            let url = dir.appendingPathComponent("ses-\(UUID().uuidString.lowercased()).wav")
            var wav = WAVWriter.header(sampleRate: Self.rate, channels: 1, bitsPerSample: 16, dataBytes: pcm.count)
            wav.append(pcm)
            try wav.write(to: url, options: .atomic)
            try FileManager.default.setAttributes([.posixPermissions: 0o600], ofItemAtPath: url.path)
            return url
        } catch {
            return nil
        }
    }
}
