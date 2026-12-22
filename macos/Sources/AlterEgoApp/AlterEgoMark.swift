import AppKit

/// Menü çubuğu işareti: uygulama simgesindeki "tutulma"nın sade hâli (hilal + ikizin halkası).
/// Şablon görüntü olduğu için açık/koyu menü çubuğuna kendiliğinden uyar.
enum AlterEgoMark {
    static let menuBar: NSImage = {
        let image = NSImage(size: NSSize(width: 18, height: 18), flipped: false) { bounds in
            let self_ = NSRect(x: 1.2, y: 2.6, width: 12.4, height: 12.4)
            let twin = NSRect(x: 5.4, y: 3.8, width: 11.4, height: 11.4)
            NSGraphicsContext.current?.saveGraphicsState()
            let clip = NSBezierPath(rect: bounds)
            clip.appendOval(in: twin.insetBy(dx: -1.1, dy: -1.1))
            clip.windingRule = .evenOdd
            clip.addClip()
            NSColor.black.setFill()
            NSBezierPath(ovalIn: self_).fill()
            NSGraphicsContext.current?.restoreGraphicsState()
            let ring = NSBezierPath(ovalIn: twin.insetBy(dx: 0.6, dy: 0.6))
            ring.lineWidth = 1.3
            NSColor.black.setStroke()
            ring.stroke()
            return true
        }
        image.isTemplate = true
        image.accessibilityDescription = "AlterEgo"
        return image
    }()
}
