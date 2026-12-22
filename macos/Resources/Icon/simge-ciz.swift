// AlterEgo simgesi: "tutulma" — parlayan benlik ve ışık halkalı karanlık ikizi.
// Kullanım: swift simge-ciz.swift <çıktı.png>   (1024×1024, macOS simge ızgarası)
import AppKit
import CoreGraphics

let boyut: CGFloat = 1024
let cs = CGColorSpace(name: CGColorSpace.displayP3)!
let ctx = CGContext(data: nil, width: Int(boyut), height: Int(boyut), bitsPerComponent: 8, bytesPerRow: 0,
                    space: cs, bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)!
func renk(_ r: CGFloat, _ g: CGFloat, _ b: CGFloat, _ a: CGFloat = 1) -> CGColor {
    CGColor(colorSpace: cs, components: [r / 255, g / 255, b / 255, a])!
}
func gradyan(_ renkler: [CGColor], _ konumlar: [CGFloat]) -> CGGradient {
    CGGradient(colorsSpace: cs, colors: renkler as CFArray, locations: konumlar)!
}

// Gövde: macOS ızgarası (824 pt, köşe yarıçapı 185), hafif gölge.
let govde = CGRect(x: 100, y: 100, width: 824, height: 824)
let yol = CGPath(roundedRect: govde, cornerWidth: 185, cornerHeight: 185, transform: nil)
ctx.saveGState()
ctx.setShadow(offset: CGSize(width: 0, height: -12), blur: 28, color: renk(0, 0, 0, 0.35))
ctx.addPath(yol); ctx.setFillColor(renk(12, 14, 38)); ctx.fillPath()
ctx.restoreGState()

ctx.saveGState()
ctx.addPath(yol); ctx.clip()
// Zemin: gece mavisinden mora.
ctx.drawLinearGradient(gradyan([renk(10, 16, 44), renk(30, 18, 72), renk(52, 20, 92)], [0, 0.55, 1]),
                       start: CGPoint(x: 512, y: 924), end: CGPoint(x: 512, y: 100), options: [])
// Ortada yumuşak hale.
ctx.drawRadialGradient(gradyan([renk(110, 90, 255, 0.35), renk(110, 90, 255, 0)], [0, 1]),
                       startCenter: CGPoint(x: 470, y: 520), startRadius: 0,
                       endCenter: CGPoint(x: 470, y: 520), endRadius: 420, options: [])

let r: CGFloat = 235
let benlik = CGPoint(x: 452, y: 512)
let ikiz = CGPoint(x: 572, y: 548)

// Benlik: parlayan küre (dış ışıma + camgöbeği→mor gradyan).
ctx.saveGState()
ctx.setShadow(offset: .zero, blur: 90, color: renk(90, 220, 255, 0.85))
ctx.addEllipse(in: CGRect(x: benlik.x - r, y: benlik.y - r, width: 2 * r, height: 2 * r))
ctx.setFillColor(renk(90, 200, 255)); ctx.fillPath()
ctx.restoreGState()
ctx.saveGState()
ctx.addEllipse(in: CGRect(x: benlik.x - r, y: benlik.y - r, width: 2 * r, height: 2 * r)); ctx.clip()
ctx.drawLinearGradient(gradyan([renk(120, 240, 255), renk(96, 165, 250), renk(139, 92, 246)], [0, 0.5, 1]),
                       start: CGPoint(x: benlik.x - r, y: benlik.y + r), end: CGPoint(x: benlik.x + r, y: benlik.y - r), options: [])
ctx.restoreGState()

// İkiz: benliği örten karanlık disk.
ctx.saveGState()
ctx.addEllipse(in: CGRect(x: ikiz.x - r, y: ikiz.y - r, width: 2 * r, height: 2 * r)); ctx.clip()
ctx.drawLinearGradient(gradyan([renk(24, 16, 58), renk(14, 10, 36)], [0, 1]),
                       start: CGPoint(x: ikiz.x, y: ikiz.y + r), end: CGPoint(x: ikiz.x, y: ikiz.y - r), options: [])
// Benlikten yansıyan hafif ışık: ikize derinlik verir.
ctx.drawRadialGradient(gradyan([renk(140, 120, 255, 0.28), renk(140, 120, 255, 0)], [0, 1]),
                       startCenter: CGPoint(x: ikiz.x - r * 0.75, y: ikiz.y - r * 0.15), startRadius: 0,
                       endCenter: CGPoint(x: ikiz.x - r * 0.75, y: ikiz.y - r * 0.15), endRadius: r * 1.1, options: [])
ctx.restoreGState()

// İkizin ışık halkası: macentadan mora, ince ve parlak.
ctx.saveGState()
ctx.setShadow(offset: .zero, blur: 26, color: renk(255, 110, 199, 0.9))
let halka = CGRect(x: ikiz.x - r, y: ikiz.y - r, width: 2 * r, height: 2 * r)
ctx.addEllipse(in: halka); ctx.setLineWidth(8); ctx.replacePathWithStrokedPath(); ctx.clip()
ctx.drawLinearGradient(gradyan([renk(255, 120, 210), renk(168, 85, 247), renk(110, 200, 255)], [0, 0.55, 1]),
                       start: CGPoint(x: ikiz.x + r, y: ikiz.y + r), end: CGPoint(x: ikiz.x - r, y: ikiz.y - r), options: [])
ctx.restoreGState()

// Hilal ucunda küçük kıvılcım.
func kivilcim(_ m: CGPoint, _ u: CGFloat) {
    let p = CGMutablePath()
    p.move(to: CGPoint(x: m.x, y: m.y + u))
    p.addQuadCurve(to: CGPoint(x: m.x + u, y: m.y), control: m)
    p.addQuadCurve(to: CGPoint(x: m.x, y: m.y - u), control: m)
    p.addQuadCurve(to: CGPoint(x: m.x - u, y: m.y), control: m)
    p.addQuadCurve(to: CGPoint(x: m.x, y: m.y + u), control: m)
    ctx.saveGState()
    ctx.setShadow(offset: .zero, blur: 18, color: renk(255, 255, 255, 0.9))
    ctx.addPath(p); ctx.setFillColor(renk(255, 255, 255)); ctx.fillPath()
    ctx.restoreGState()
}
kivilcim(CGPoint(x: 300, y: 742), 46)
kivilcim(CGPoint(x: 352, y: 690), 16)

// Üst kenarda ince cam parıltısı.
ctx.drawLinearGradient(gradyan([renk(255, 255, 255, 0.10), renk(255, 255, 255, 0)], [0, 1]),
                       start: CGPoint(x: 512, y: 924), end: CGPoint(x: 512, y: 700), options: [])
ctx.restoreGState()
ctx.addPath(yol); ctx.setStrokeColor(renk(255, 255, 255, 0.10)); ctx.setLineWidth(2); ctx.strokePath()

let rep = NSBitmapImageRep(cgImage: ctx.makeImage()!)
try! rep.representation(using: .png, properties: [:])!.write(to: URL(fileURLWithPath: CommandLine.arguments[1]))
