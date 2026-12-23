import AppKit
import ApplicationServices
import CoreGraphics
import SwiftUI
import AlterEgoCore

/// Computer use için eksik macOS izinlerini tek yerde gösterir ve doğru ayar sayfasını açar.
struct PermissionCard: View {
    let store: SessionStore
    let missing: [MacPermissions.Kind]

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
                    Text("Listede AlterEgo'yu açın. Kapalıysa ekrandaki işleri yapamam.")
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
                    Button("İzin Ver") { Self.request(kind) }
                        .buttonStyle(.borderedProminent)
                        .controlSize(.small)
                        .accessibilityIdentifier("permission-\(kind.rawValue)")
                }
            }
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

    static func relaunch() {
        let p = Process()
        p.executableURL = URL(fileURLWithPath: "/bin/sh")
        p.arguments = ["-c", "while kill -0 \"$1\" 2>/dev/null; do sleep 0.2; done; exec /usr/bin/open \"$2\"", "sh",
                       String(ProcessInfo.processInfo.processIdentifier), Bundle.main.bundlePath]
        try? p.run()
        NSApp.terminate(nil)
    }
}
