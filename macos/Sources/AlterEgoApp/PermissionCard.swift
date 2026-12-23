import AppKit
import ApplicationServices
import CoreGraphics
import SwiftUI
import AlterEgoCore

/// Computer use için eksik macOS izinlerini tek yerde gösterir ve doğru ayar sayfasını açar.
struct PermissionCard: View {
    let store: SessionStore
    let missing: [MacPermissions.Kind]

    @State private var repair: MacPermissions.Kind?
    @State private var repairing = false
    @State private var notice: String?

    var body: some View {
        VStack(alignment: .leading, spacing: Spacing.md) {
            HStack(spacing: Spacing.md) {
                Image(systemName: "lock.shield")
                    .font(.title2)
                    .foregroundStyle(Color(nsColor: .systemOrange))
                    .accessibilityHidden(true)
                VStack(alignment: .leading, spacing: 2) {
                    Text("Bilgisayarı kullanabilmem için izin gerekiyor")
                        .font(.headline)
                    Text("İzin zaten açık görünüyorsa Onar ile eski kaydı yenileyin.")
                        .font(.callout)
                        .foregroundStyle(Color.secondary)
                }
                Spacer()
                Button("Yeniden Başlat") { Self.relaunch() }
                    .controlSize(.small)
                    .help("İzni verdikten sonra hâlâ eksik görünüyorsa")
                    .accessibilityIdentifier("permission-relaunch")
            }
            ForEach(missing) { kind in
                HStack(spacing: Spacing.sm) {
                    Image(systemName: "circle")
                        .foregroundStyle(Color(nsColor: .systemOrange))
                        .accessibilityHidden(true)
                    VStack(alignment: .leading, spacing: 0) {
                        Text(kind.titleTR).font(.callout.weight(.medium))
                        Text(kind.reasonTR).font(.caption).foregroundStyle(Color.secondary)
                    }
                    Spacer()
                    Button("Onar") { repair = kind }
                        .accessibilityLabel("\(kind.titleTR) iznini onar")
                        .disabled(store.isBusy || repairing)
                    Button("İzin Ver") { Self.request(kind) }
                        .buttonStyle(.borderedProminent)
                        .controlSize(.small)
                        .accessibilityIdentifier("permission-\(kind.rawValue)")
                }
            }
            if let notice {
                Text(notice).font(.callout)
            }
        }
        .disabled(repairing)
        .alert("İzin kaydı yenilensin mi?", isPresented: Binding(
            get: { repair != nil }, set: { if !$0 { repair = nil } }
        ), presenting: repair) { kind in
            Button("Vazgeç", role: .cancel) {}
            Button("Kaydı Yenile", role: .destructive) {
                guard !store.isBusy, missing.contains(kind) else { return }
                repairing = true
                Task {
                    let ok = await Self.reset(kind)
                    repairing = false
                    if ok {
                        notice = "Ayarlar’da AlterEgo’yu açın. macOS isterse uygulamayı yeniden başlatın."
                        Self.request(kind)
                    } else {
                        notice = "Kayıt yenilenemedi. Ayarlar’da eski AlterEgo kaydını kaldırıp İzin Ver’e basın."
                    }
                    await store.refreshSystemStatus()
                }
            }
        } message: { kind in
            Text("Yalnızca AlterEgo’nun “\(kind.titleTR)” kaydı silinecek. Ardından macOS’te yeniden izin vermeniz gerekecek.")
        }
        .padding(Spacing.lg)
        .background(Color(nsColor: .systemOrange).opacity(0.10))
        .overlay(alignment: .bottom) { Divider() }
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("permission-card")
        .task {
            // Kart görünürken izin verildiği an kapanması için sık yoklama.
            while !Task.isCancelled {
                try? await Task.sleep(for: .seconds(3))
                if Task.isCancelled { break }
                await store.refreshSystemStatus()
            }
        }
    }

    /// Uygulamayı izin listesine ekletir (macOS yalnız ilk istekte sorar) ve ilgili ayar sayfasını açar.
    static func request(_ kind: MacPermissions.Kind) {
        switch kind {
        case .screenRecording:
            _ = CGRequestScreenCaptureAccess()
        case .accessibility:
            _ = AXIsProcessTrustedWithOptions(["AXTrustedCheckOptionPrompt": true] as CFDictionary)
        }
        if let url = URL(string: kind.settingsURL) { NSWorkspace.shared.open(url) }
    }

    private nonisolated static func reset(_ kind: MacPermissions.Kind) async -> Bool {
        await Task.detached {
            let process = Process()
            process.executableURL = URL(fileURLWithPath: "/usr/bin/tccutil")
            process.arguments = kind.resetArguments
            do { try process.run() } catch { return false }
            process.waitUntilExit()
            return process.terminationStatus == 0
        }.value
    }

    static func relaunch() {
        let p = Process()
        p.executableURL = URL(fileURLWithPath: "/bin/sh")
        p.arguments = ["-c", "while kill -0 \"$1\" 2>/dev/null; do sleep 0.2; done; exec /usr/bin/open \"$2\"", "sh",
                       String(ProcessInfo.processInfo.processIdentifier), Bundle.main.bundlePath]
        try? p.run()
        NSApp.terminate(nil)
    }
}
