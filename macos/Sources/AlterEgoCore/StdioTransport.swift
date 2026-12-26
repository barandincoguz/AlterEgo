import Darwin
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

/// Backend stderr'in son satırlarını 0600 izinli bir dosyada tutar (OSLog'a ham içerik yazılmaz).
final class StderrLogTail: @unchecked Sendable {
    static let defaultURL = FileManager.default.homeDirectoryForCurrentUser
        .appendingPathComponent(".alterego/ui-backend.log")

    private let lock = NSLock()
    private let url: URL
    private let maxLines: Int
    private var lines: [String] = []
    private var partial = Data()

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
        lines.append(String(decoding: partial, as: UTF8.self))
        partial.removeAll()
        if lines.count > maxLines { lines.removeFirst(lines.count - maxLines) }
        write()
    }

    func append(_ data: Data) {
        guard !data.isEmpty else { return }
        lock.lock()
        defer { lock.unlock() }
        partial.append(data)
        var added = false
        var cursor = partial.startIndex
        while let nl = partial[cursor...].firstIndex(of: 0x0A) {
            let lineData = partial[cursor..<nl]
            lines.append(String(decoding: lineData, as: UTF8.self))
            cursor = partial.index(after: nl)
            added = true
        }
        if cursor > partial.startIndex {
            partial = Data(partial[cursor...])
        }
        guard added else { return }
        if lines.count > maxLines {
            lines.removeFirst(lines.count - maxLines)
        }
        write()
    }

    private func write() {
        let fm = FileManager.default
        let dir = url.deletingLastPathComponent()
        try? fm.createDirectory(at: dir, withIntermediateDirectories: true, attributes: [.posixPermissions: 0o700])
        try? fm.setAttributes([.posixPermissions: 0o700], ofItemAtPath: dir.path)
        let body = Data((lines.joined(separator: "\n") + "\n").utf8)
        let tempURL = dir.appendingPathComponent(".\(url.lastPathComponent).\(UUID().uuidString).tmp")
        guard fm.createFile(atPath: tempURL.path, contents: nil, attributes: [.posixPermissions: 0o600]) else {
            return
        }
        do {
            try body.write(to: tempURL)
            try fm.setAttributes([.posixPermissions: 0o600], ofItemAtPath: tempURL.path)
            if fm.fileExists(atPath: url.path) {
                _ = try fm.replaceItemAt(url, withItemAt: tempURL)
            } else {
                try fm.moveItem(at: tempURL, to: url)
            }
            try fm.setAttributes([.posixPermissions: 0o600], ofItemAtPath: url.path)
        } catch {
            try? fm.removeItem(at: tempURL)
        }
    }
}

/// Serializes stdout/stderr reads, line framing, FD closing, and stream termination on one serial queue.
private final class ProcessIOMonitor: @unchecked Sendable {
    private let queue = DispatchQueue(label: "tr.alterego.stdio.io")
    private let logger: Logger
    private var framer = JSONLLineBuffer(maxLineBytes: 1_048_576)
    private let stderrTail: StderrLogTail
    private let continuation: AsyncStream<TransportOutput>.Continuation
    private let emitLine: @Sendable (FramedLine, AsyncStream<TransportOutput>.Continuation) -> Void

    private let inWriteHandle: FileHandle
    private let inReadHandle: FileHandle
    private let outReadHandle: FileHandle
    private let outWriteHandle: FileHandle
    private let errReadHandle: FileHandle
    private let errWriteHandle: FileHandle

    private let outFD: Int32
    private let errFD: Int32
    private var outSource: DispatchSourceRead?
    private var errSource: DispatchSourceRead?
    private var outOpen = true
    private var errOpen = true
    private var outCanceling = false
    private var errCanceling = false
    private var stdinClosed = false
    private var exitedStatus: Int32?
    private var suppressTerminationEvent = false
    private var finished = false
    private var shutdownWaiters: [CheckedContinuation<Void, Never>] = []
    private var onFinished: (@Sendable () -> Void)?

    init(
        inPipe: Pipe,
        outPipe: Pipe,
        errPipe: Pipe,
        stderrTail: StderrLogTail,
        continuation: AsyncStream<TransportOutput>.Continuation,
        logger: Logger,
        emitLine: @escaping @Sendable (FramedLine, AsyncStream<TransportOutput>.Continuation) -> Void,
        onFinished: @escaping @Sendable () -> Void
    ) {
        self.inWriteHandle = inPipe.fileHandleForWriting
        self.inReadHandle = inPipe.fileHandleForReading
        self.outReadHandle = outPipe.fileHandleForReading
        self.outWriteHandle = outPipe.fileHandleForWriting
        self.errReadHandle = errPipe.fileHandleForReading
        self.errWriteHandle = errPipe.fileHandleForWriting
        self.outFD = outReadHandle.fileDescriptor
        self.errFD = errReadHandle.fileDescriptor
        self.stderrTail = stderrTail
        self.continuation = continuation
        self.logger = logger
        self.emitLine = emitLine
        self.onFinished = onFinished
    }

    func activate() {
        Self.setNonBlocking(outFD)
        Self.setNonBlocking(errFD)

        let outSrc = DispatchSource.makeReadSource(fileDescriptor: outFD, queue: queue)
        outSrc.setEventHandler { [weak self] in
            self?.drainStdout()
        }
        outSrc.setCancelHandler { [self] in
            try? self.outReadHandle.close()
            self.outOpen = false
            self.outSource = nil
            self.maybeFinish()
        }
        self.outSource = outSrc

        let errSrc = DispatchSource.makeReadSource(fileDescriptor: errFD, queue: queue)
        errSrc.setEventHandler { [weak self] in
            self?.drainStderr()
        }
        errSrc.setCancelHandler { [self] in
            try? self.errReadHandle.close()
            self.errOpen = false
            self.errSource = nil
            self.maybeFinish()
        }
        self.errSource = errSrc

        outSrc.resume()
        errSrc.resume()
    }

    func closeStdin() {
        queue.sync {
            closeStdinLocked()
        }
    }

    func childExited(status: Int32) {
        queue.async { [self] in
            self.exitedStatus = status
            self.drainStdout()
            self.drainStderr()
            self.maybeFinish()
            if !self.finished && (self.outOpen || self.errOpen) {
                // If an orphaned grandchild still holds stdout/stderr open, finish after a short grace drain.
                self.queue.asyncAfter(deadline: .now() + .milliseconds(250)) { [weak self] in
                    guard let self, !self.finished else { return }
                    self.drainStdout()
                    self.drainStderr()
                    self.requestCancelOpenSources()
                    self.maybeFinish()
                }
            }
        }
    }

    func finishForShutdown() async {
        await withCheckedContinuation { cont in
            queue.async { [self] in
                self.suppressTerminationEvent = true
                self.closeStdinLocked()
                if self.finished {
                    cont.resume()
                    return
                }
                self.shutdownWaiters.append(cont)
                self.drainStdout()
                self.drainStderr()
                self.requestCancelOpenSources()
                self.maybeFinish()
            }
        }
    }

    private func closeStdinLocked() {
        guard !stdinClosed else { return }
        stdinClosed = true
        try? inWriteHandle.close()
    }

    private func requestCancelOpenSources() {
        if outOpen && !outCanceling {
            outCanceling = true
            flushStdout()
            outSource?.cancel()
        }
        if errOpen && !errCanceling {
            errCanceling = true
            stderrTail.close()
            errSource?.cancel()
        }
    }

    private func drainStdout() {
        guard outOpen, !outCanceling else { return }
        var buf = [UInt8](repeating: 0, count: 65_536)
        while true {
            let n = buf.withUnsafeMutableBytes { ptr in
                Darwin.read(outFD, ptr.baseAddress, ptr.count)
            }
            if n > 0 {
                let chunk = Data(buf[0..<n])
                for item in framer.append(chunk) {
                    emitLine(item, continuation)
                }
            } else if n == 0 {
                outCanceling = true
                flushStdout()
                outSource?.cancel()
                return
            } else {
                let err = errno
                if err == EINTR { continue }
                if err == EAGAIN || err == EWOULDBLOCK { return }
                outCanceling = true
                flushStdout()
                outSource?.cancel()
                return
            }
        }
    }

    private func drainStderr() {
        guard errOpen, !errCanceling else { return }
        var buf = [UInt8](repeating: 0, count: 65_536)
        while true {
            let n = buf.withUnsafeMutableBytes { ptr in
                Darwin.read(errFD, ptr.baseAddress, ptr.count)
            }
            if n > 0 {
                stderrTail.append(Data(buf[0..<n]))
            } else if n == 0 {
                errCanceling = true
                stderrTail.close()
                errSource?.cancel()
                return
            } else {
                let err = errno
                if err == EINTR { continue }
                if err == EAGAIN || err == EWOULDBLOCK { return }
                errCanceling = true
                stderrTail.close()
                errSource?.cancel()
                return
            }
        }
    }

    private func flushStdout() {
        for item in framer.flushPending() {
            emitLine(item, continuation)
        }
    }

    private func maybeFinish() {
        guard !finished else { return }
        let readyToFinish = shutdownWaiters.isEmpty
            ? (exitedStatus != nil && !outOpen && !errOpen)
            : (!outOpen && !errOpen)
        guard readyToFinish else { return }
        finished = true
        flushStdout()
        stderrTail.close()
        closeStdinLocked()
        try? inReadHandle.close()
        try? outWriteHandle.close()
        try? errWriteHandle.close()
        if !suppressTerminationEvent, let status = exitedStatus {
            logger.notice("transport_process_terminated status=\(status, privacy: .public)")
            continuation.yield(.terminated(exitCode: status))
        }
        continuation.finish()
        let waiters = shutdownWaiters
        shutdownWaiters.removeAll()
        for waiter in waiters {
            waiter.resume()
        }
        let cb = onFinished
        onFinished = nil
        cb?()
    }

    private static func setNonBlocking(_ fd: Int32) {
        let flags = fcntl(fd, F_GETFL, 0)
        if flags >= 0 {
            _ = fcntl(fd, F_SETFL, flags | O_NONBLOCK)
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
    private var monitor: ProcessIOMonitor?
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
        _ = fcntl(inPipe.fileHandleForWriting.fileDescriptor, F_SETNOSIGPIPE, 1)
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

        var capturedCont: AsyncStream<TransportOutput>.Continuation?
        let stream = AsyncStream<TransportOutput>(bufferingPolicy: .unbounded) { cont in
            capturedCont = cont
        }
        guard let cont = capturedCont else {
            throw TransportError.notRunning
        }

        // Drain stderr; raw content goes only to the private 0600 log file, never to OSLog.
        // Günlük arka planın veri klasöründedir; ALTEREGO_EV ile başka klasörde çalışan süreç kullanıcının kaydını ezmez.
        let tail = StderrLogTail(url: env["ALTEREGO_EV"].map { URL(fileURLWithPath: $0).appendingPathComponent("ui-backend.log") }
            ?? StderrLogTail.defaultURL)
        let ioMonitor = ProcessIOMonitor(
            inPipe: inPipe,
            outPipe: outPipe,
            errPipe: errPipe,
            stderrTail: tail,
            continuation: cont,
            logger: Self.logger,
            emitLine: { item, target in
                Self.emitFramed(item, to: target)
            },
            onFinished: { [weak self] in
                Task { [weak self] in
                    await self?.markExited()
                }
            }
        )

        proc.terminationHandler = { [weak ioMonitor] finished in
            ioMonitor?.childExited(status: finished.terminationStatus)
        }

        do {
            try proc.run()
        } catch {
            proc.terminationHandler = nil
            try? inPipe.fileHandleForWriting.close()
            try? inPipe.fileHandleForReading.close()
            try? outPipe.fileHandleForReading.close()
            try? outPipe.fileHandleForWriting.close()
            try? errPipe.fileHandleForReading.close()
            try? errPipe.fileHandleForWriting.close()
            cont.finish()
            Self.logger.error("transport_launch_error")
            throw error
        }

        ioMonitor.activate()
        self.process = proc
        self.stdinPipe = inPipe
        self.monitor = ioMonitor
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
        let ioMonitor = monitor

        process = nil
        stdinPipe = nil
        monitor = nil

        proc?.terminationHandler = nil

        // Closing stdin notifies `alterego stdio` to cancel active work and exit cleanly.
        ioMonitor?.closeStdin()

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

        await ioMonitor?.finishForShutdown()
    }

    public func activeProcessID() -> Int32? {
        guard let proc = process, proc.isRunning else { return nil }
        return proc.processIdentifier
    }

    private func markExited() {
        if !isShuttingDown {
            process = nil
            stdinPipe = nil
            monitor = nil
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
