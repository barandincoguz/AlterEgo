import Foundation
import OSLog

public enum TransportDiagnostic: Sendable, Equatable {
    case oversizedLine(byteCount: Int)
    case malformedJSON
    case rejectedMissingRequestID(tur: String?)
    case rejectedMissingApprovalID
    case unknownEvent(tur: String)
}

public enum TransportOutput: Sendable, Equatable {
    case event(ServerEvent)
    case diagnostic(TransportDiagnostic)
    case terminated(exitCode: Int32)
}

public enum TransportError: Error, Sendable {
    case binaryNotFound
    case notRunning
    case writeFailed
}

public protocol StdioTransportProtocol: Sendable {
    func start() async throws -> AsyncStream<TransportOutput>
    func send(_ command: ClientCommand) async throws
    func shutdown() async
}

private final class LockedLineFramer: @unchecked Sendable {
    private let lock = NSLock()
    private var framer = JSONLLineBuffer(maxLineBytes: 262_144)

    func append(_ data: Data) -> [FramedLine] {
        lock.lock()
        defer { lock.unlock() }
        return framer.append(data)
    }

    func flush() -> [FramedLine] {
        lock.lock()
        defer { lock.unlock() }
        return framer.flushPending()
    }
}

/// Backend stderr'in son satırlarını 0600 izinli bir dosyada tutar (OSLog'a ham içerik yazılmaz).
final class StderrLogTail: @unchecked Sendable {
    static let defaultURL = FileManager.default.homeDirectoryForCurrentUser
        .appendingPathComponent(".alterego/ui-backend.log")

    private let lock = NSLock()
    private let url: URL
    private let maxLines: Int
    private var lines: [String] = []
    private var partial = ""

    init(url: URL = StderrLogTail.defaultURL, maxLines: Int = 200) {
        self.url = url
        self.maxLines = maxLines
        // Yeniden bağlanmada önceki sürecin (çökme) kaydı silinmesin.
        if let old = try? String(contentsOf: url, encoding: .utf8) {
            var prev = old.components(separatedBy: "\n")
            if prev.last == "" { prev.removeLast() }
            lines = Array(prev.suffix(maxLines))
        }
    }

    /// Süreç kapanınca yarım kalan son satırı da yazar.
    func close() {
        lock.lock()
        defer { lock.unlock() }
        guard !partial.isEmpty else { return }
        lines.append(partial)
        partial = ""
        if lines.count > maxLines { lines.removeFirst(lines.count - maxLines) }
        write()
    }

    func append(_ data: Data) {
        guard !data.isEmpty else { return }
        lock.lock()
        defer { lock.unlock() }
        partial += String(decoding: data, as: UTF8.self)
        var parts = partial.components(separatedBy: "\n")
        partial = parts.removeLast()
        guard !parts.isEmpty else { return }
        lines.append(contentsOf: parts)
        if lines.count > maxLines {
            lines.removeFirst(lines.count - maxLines)
        }
        write()
    }

    private func write() {
        let fm = FileManager.default
        try? fm.createDirectory(at: url.deletingLastPathComponent(), withIntermediateDirectories: true)
        if !fm.fileExists(atPath: url.path) {
            fm.createFile(atPath: url.path, contents: nil, attributes: [.posixPermissions: 0o600])
        }
        let body = Data((lines.joined(separator: "\n") + "\n").utf8)
        if (try? body.write(to: url)) != nil {
            try? fm.setAttributes([.posixPermissions: 0o600], ofItemAtPath: url.path)
        }
    }
}

public actor SubprocessStdioTransport: StdioTransportProtocol {
    private static let logger = Logger(subsystem: "tr.alterego.app", category: "stdio")

    private let executableURL: URL
    private let arguments: [String]
    private let environmentOverrides: [String: String]

    private var process: Process?
    private var stdinPipe: Pipe?
    private var stdoutPipe: Pipe?
    private var stderrPipe: Pipe?
    private var continuation: AsyncStream<TransportOutput>.Continuation?
    private var isShuttingDown = false

    public init(
        executableURL: URL,
        arguments: [String] = ["stdio"],
        environmentOverrides: [String: String] = [:]
    ) {
        self.executableURL = executableURL
        self.arguments = arguments
        self.environmentOverrides = environmentOverrides
    }

    public static func resolveDefaultAjanURL() -> URL? {
        let fm = FileManager.default
        if let envBin = ProcessInfo.processInfo.environment["ALTEREGO_BIN"], !envBin.isEmpty {
            let url = URL(fileURLWithPath: envBin)
            if fm.isExecutableFile(atPath: url.path) {
                return url
            }
        }
        // Check relative to app bundle / executable (walk up parents for bin/alterego)
        var cursor = Bundle.main.bundleURL.deletingLastPathComponent()
        for _ in 0..<6 {
            let candidate = cursor.appendingPathComponent("bin/alterego")
            if fm.isExecutableFile(atPath: candidate.path) {
                return candidate
            }
            let parent = cursor.deletingLastPathComponent()
            if parent.path == cursor.path { break }
            cursor = parent
        }
        // Fallback to standard ~/AlterEgo/bin/alterego
        let homeCandidate = fm.homeDirectoryForCurrentUser.appendingPathComponent("AlterEgo/bin/alterego")
        if fm.isExecutableFile(atPath: homeCandidate.path) {
            return homeCandidate
        }
        return nil
    }

    public func start() async throws -> AsyncStream<TransportOutput> {
        await shutdown()
        guard FileManager.default.isExecutableFile(atPath: executableURL.path) else {
            Self.logger.error("transport_start_failed reason=binary_not_found")
            throw TransportError.binaryNotFound
        }

        isShuttingDown = false
        let proc = Process()
        let inPipe = Pipe()
        let outPipe = Pipe()
        let errPipe = Pipe()

        proc.executableURL = executableURL
        proc.arguments = arguments
        proc.standardInput = inPipe
        proc.standardOutput = outPipe
        proc.standardError = errPipe

        var env = ProcessInfo.processInfo.environment
        for (key, value) in environmentOverrides {
            env[key] = value
        }
        proc.environment = env

        let framer = LockedLineFramer()
        let stream = AsyncStream<TransportOutput>(bufferingPolicy: .unbounded) { cont in
            self.continuation = cont
        }
        let cont = self.continuation

        outPipe.fileHandleForReading.readabilityHandler = { handle in
            let chunk = handle.availableData
            if chunk.isEmpty {
                handle.readabilityHandler = nil
                for item in framer.flush() {
                    Self.emitFramed(item, to: cont)
                }
                return
            }
            for item in framer.append(chunk) {
                Self.emitFramed(item, to: cont)
            }
        }

        // Drain stderr; raw content goes only to the private 0600 log file, never to OSLog.
        let tail = StderrLogTail()
        errPipe.fileHandleForReading.readabilityHandler = { handle in
            let chunk = handle.availableData
            if chunk.isEmpty {
                handle.readabilityHandler = nil
                tail.close()
            } else {
                tail.append(chunk)
            }
        }

        proc.terminationHandler = { [weak self] finished in
            let status = finished.terminationStatus
            outPipe.fileHandleForReading.readabilityHandler = nil
            errPipe.fileHandleForReading.readabilityHandler = nil
            // Drain any remaining buffered stdout bytes before signaling termination.
            let tail = (try? outPipe.fileHandleForReading.readToEnd()) ?? Data()
            if !tail.isEmpty {
                for item in framer.append(tail) {
                    Self.emitFramed(item, to: cont)
                }
            }
            for item in framer.flush() {
                Self.emitFramed(item, to: cont)
            }
            Self.logger.notice("transport_process_terminated status=\(status, privacy: .public)")
            cont?.yield(.terminated(exitCode: status))
            cont?.finish()
            Task { [weak self] in
                await self?.markExited()
            }
        }

        do {
            try proc.run()
        } catch {
            outPipe.fileHandleForReading.readabilityHandler = nil
            errPipe.fileHandleForReading.readabilityHandler = nil
            try? inPipe.fileHandleForWriting.close()
            try? outPipe.fileHandleForReading.close()
            try? errPipe.fileHandleForReading.close()
            cont?.finish()
            self.continuation = nil
            Self.logger.error("transport_launch_error")
            throw error
        }

        self.process = proc
        self.stdinPipe = inPipe
        self.stdoutPipe = outPipe
        self.stderrPipe = errPipe
        Self.logger.notice("transport_started pid=\(proc.processIdentifier, privacy: .public)")
        return stream
    }

    public func send(_ command: ClientCommand) async throws {
        guard let proc = process, proc.isRunning, let inPipe = stdinPipe else {
            throw TransportError.notRunning
        }
        let line = try command.encodedLine()
        do {
            try inPipe.fileHandleForWriting.write(contentsOf: line)
            Self.logger.debug("transport_tx type=\(command.typeLabel, privacy: .public) req=\(command.requestID, privacy: .public)")
        } catch {
            Self.logger.error("transport_tx_failed type=\(command.typeLabel, privacy: .public)")
            throw TransportError.writeFailed
        }
    }

    public func shutdown() async {
        isShuttingDown = true
        let proc = process
        let inPipe = stdinPipe
        let outPipe = stdoutPipe
        let errPipe = stderrPipe
        let cont = continuation

        process = nil
        stdinPipe = nil
        stdoutPipe = nil
        stderrPipe = nil
        continuation = nil

        outPipe?.fileHandleForReading.readabilityHandler = nil
        errPipe?.fileHandleForReading.readabilityHandler = nil
        proc?.terminationHandler = nil

        // Closing stdin notifies `alterego stdio` to cancel active work and exit cleanly.
        try? inPipe?.fileHandleForWriting.close()

        if let proc, proc.isRunning {
            let pid = proc.processIdentifier
            let exitedGracefully = await waitForExit(proc, timeoutSeconds: 2.0)
            if !exitedGracefully && proc.isRunning {
                proc.terminate()
                let exitedAfterTerm = await waitForExit(proc, timeoutSeconds: 1.0)
                if !exitedAfterTerm && proc.isRunning {
                    kill(pid, SIGKILL)
                    _ = await waitForExit(proc, timeoutSeconds: 0.5)
                }
            }
            Self.logger.notice("transport_shutdown_complete pid=\(pid, privacy: .public)")
        }

        try? inPipe?.fileHandleForReading.close()
        try? outPipe?.fileHandleForReading.close()
        try? outPipe?.fileHandleForWriting.close()
        try? errPipe?.fileHandleForReading.close()
        try? errPipe?.fileHandleForWriting.close()
        cont?.finish()
    }

    public func activeProcessID() -> Int32? {
        guard let proc = process, proc.isRunning else { return nil }
        return proc.processIdentifier
    }

    private func markExited() {
        if !isShuttingDown {
            try? stdinPipe?.fileHandleForWriting.close()
            try? stdoutPipe?.fileHandleForReading.close()
            try? stderrPipe?.fileHandleForReading.close()
            process = nil
            stdinPipe = nil
            stdoutPipe = nil
            stderrPipe = nil
            continuation = nil
        }
    }

    private func waitForExit(_ proc: Process, timeoutSeconds: Double) async -> Bool {
        let deadline = Date().addingTimeInterval(timeoutSeconds)
        while proc.isRunning && Date() < deadline {
            try? await Task.sleep(for: .milliseconds(50))
        }
        return !proc.isRunning
    }

    private static func emitFramed(_ item: FramedLine, to cont: AsyncStream<TransportOutput>.Continuation?) {
        switch item {
        case .oversized(let byteCount):
            logger.warning("transport_rx_oversized bytes=\(byteCount, privacy: .public)")
            cont?.yield(.diagnostic(.oversizedLine(byteCount: byteCount)))
        case .line(let lineData):
            switch StdioDecoder.decode(lineData: lineData) {
            case .event(let event):
                logger.debug("transport_rx type=\(event.typeLabel, privacy: .public) req=\(event.requestID, privacy: .public)")
                cont?.yield(.event(event))
            case .rejectedMissingRequestID(let tur):
                logger.warning("transport_rx_rejected reason=missing_istek type=\(tur ?? "nil", privacy: .public)")
                cont?.yield(.diagnostic(.rejectedMissingRequestID(tur: tur)))
            case .rejectedMissingApprovalID:
                logger.warning("transport_rx_rejected reason=missing_soru")
                cont?.yield(.diagnostic(.rejectedMissingApprovalID))
            case .malformedJSON:
                logger.warning("transport_rx_rejected reason=malformed_json")
                cont?.yield(.diagnostic(.malformedJSON))
            case .unknownEvent(let tur, _):
                logger.debug("transport_rx_ignored type=\(tur, privacy: .public)")
                cont?.yield(.diagnostic(.unknownEvent(tur: tur)))
            }
        }
    }
}
