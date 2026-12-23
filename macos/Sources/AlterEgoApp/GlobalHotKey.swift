import Carbon.HIToolbox
import Foundation
import OSLog

/// Carbon `RegisterEventHotKey` sarmalayıcısı; Erişilebilirlik izni gerektirmez.
@MainActor
final class GlobalHotKey {
    private static let logger = Logger(subsystem: "tr.alterego.app", category: "hotkey")

    var onPress: (() -> Void)?
    var onRelease: (() -> Void)?

    nonisolated(unsafe) private var hotKeyRef: EventHotKeyRef?
    nonisolated(unsafe) private var handlerRef: EventHandlerRef?

    deinit {
        unregister()
    }

    nonisolated func unregister() {
        if let hotKeyRef {
            UnregisterEventHotKey(hotKeyRef)
            self.hotKeyRef = nil
        }
        if let handlerRef {
            RemoveEventHandler(handlerRef)
            self.handlerRef = nil
        }
    }

    /// Kaydı dener; başka bir uygulama kısayolu almışsa false döner.
    func register(keyCode: UInt32 = UInt32(kVK_Space), modifiers: UInt32 = UInt32(controlKey)) -> Bool {
        unregister()
        var spec = [
            EventTypeSpec(eventClass: OSType(kEventClassKeyboard), eventKind: UInt32(kEventHotKeyPressed)),
            EventTypeSpec(eventClass: OSType(kEventClassKeyboard), eventKind: UInt32(kEventHotKeyReleased)),
        ]
        let selfPtr = Unmanaged.passUnretained(self).toOpaque()
        let installStatus = InstallEventHandler(
            GetApplicationEventTarget(),
            { _, event, userData in
                guard let event, let userData else { return OSStatus(eventNotHandledErr) }
                let kind = GetEventKind(event)
                let hotKey = Unmanaged<GlobalHotKey>.fromOpaque(userData).takeUnretainedValue()
                MainActor.assumeIsolated {
                    if kind == UInt32(kEventHotKeyPressed) {
                        hotKey.onPress?()
                    } else if kind == UInt32(kEventHotKeyReleased) {
                        hotKey.onRelease?()
                    }
                }
                return noErr
            },
            spec.count, &spec, selfPtr, &handlerRef
        )
        guard installStatus == noErr else {
            Self.logger.error("Olay işleyicisi kurulamadı: \(installStatus)")
            return false
        }
        let id = EventHotKeyID(signature: OSType(0x59414A56), id: 1)
        let status = RegisterEventHotKey(keyCode, modifiers, id, GetApplicationEventTarget(), 0, &hotKeyRef)
        if status != noErr {
            Self.logger.error("⌃Space kaydedilemedi: \(status)")
            unregister()
            return false
        }
        return true
    }
}
