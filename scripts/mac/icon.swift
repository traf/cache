// Draws Cache's app artwork as a sharp 1024 px PNG on Apple's macOS icon grid.
// Usage: swift scripts/mac/icon.swift src/mac/Resources/cache-dark.png
import AppKit

let canvas: CGFloat = 1024
let tile = CGRect(x: 100, y: 100, width: 824, height: 824)
let space = CGColorSpace(name: CGColorSpace.displayP3)!

func color(_ hex: UInt32, _ alpha: CGFloat = 1) -> CGColor {
    CGColor(colorSpace: space, components: [CGFloat(hex >> 16 & 255) / 255, CGFloat(hex >> 8 & 255) / 255,
                                            CGFloat(hex & 255) / 255, alpha])!
}

func gradient(_ stops: [(CGColor, CGFloat)]) -> CGGradient {
    CGGradient(colorsSpace: space, colors: stops.map(\.0) as CFArray, locations: stops.map(\.1))!
}

/// Apple's icon grid: straight sides and 185 px corners on an 824 px tile.
func iconShape(_ rect: CGRect) -> CGPath {
    CGPath(roundedRect: rect, cornerWidth: 185, cornerHeight: 185, transform: nil)
}

/// Polygon with each corner rounded by its own radius. Points run clockwise from the top left.
func rounded(_ corners: [(CGPoint, CGFloat)]) -> CGPath {
    let path = CGMutablePath()
    let count = corners.count
    let start = corners[count - 1].0, first = corners[0].0
    path.move(to: CGPoint(x: (start.x + first.x) / 2, y: (start.y + first.y) / 2))
    for index in 0..<count {
        let (corner, radius) = corners[index]
        path.addArc(tangent1End: corner, tangent2End: corners[(index + 1) % count].0, radius: radius)
    }
    path.closeSubpath()
    return path
}

let back = rounded([
    (CGPoint(x: 263, y: 300), 34), (CGPoint(x: 462, y: 300), 26), (CGPoint(x: 526, y: 352), 24),
    (CGPoint(x: 747, y: 352), 34), (CGPoint(x: 747, y: 560), 0), (CGPoint(x: 263, y: 560), 0),
])
let front = rounded([
    (CGPoint(x: 236, y: 404), 30), (CGPoint(x: 788, y: 404), 30),
    (CGPoint(x: 752, y: 742), 38), (CGPoint(x: 272, y: 742), 38),
])

let context = CGContext(data: nil, width: Int(canvas), height: Int(canvas), bitsPerComponent: 8, bytesPerRow: 0,
                        space: space, bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)!
// Draw in top-left coordinates, matching design tools.
context.translateBy(x: 0, y: canvas)
context.scaleBy(x: 1, y: -1)

func fill(_ path: CGPath, _ shade: CGGradient, from top: CGFloat, to bottom: CGFloat) {
    context.saveGState()
    context.addPath(path)
    context.clip()
    context.drawLinearGradient(shade, start: CGPoint(x: 0, y: top), end: CGPoint(x: 0, y: bottom), options: [])
    context.restoreGState()
}

func glow(_ center: CGPoint, radius: CGSize, _ tint: CGColor) {
    context.saveGState()
    context.translateBy(x: center.x, y: center.y)
    context.scaleBy(x: 1, y: radius.height / radius.width)
    context.drawRadialGradient(gradient([(tint, 0), (tint.copy(alpha: 0)!, 1)]), startCenter: .zero, startRadius: 0,
                               endCenter: .zero, endRadius: radius.width, options: [])
    context.restoreGState()
}

/// A light rim drawn just inside the shape's edge.
func rim(_ path: CGPath, width: CGFloat, _ shade: CGGradient, from top: CGFloat, to bottom: CGFloat) {
    context.saveGState()
    context.addPath(path)
    context.clip()
    context.addPath(path.copy(strokingWithWidth: width * 2, lineCap: .round, lineJoin: .round, miterLimit: 10))
    context.clip()
    context.drawLinearGradient(shade, start: CGPoint(x: 0, y: top), end: CGPoint(x: 0, y: bottom), options: [])
    context.restoreGState()
}

// Tile
let tilePath = iconShape(tile)
context.saveGState()
context.setShadow(offset: CGSize(width: 0, height: -10), blur: 28, color: color(0x000000, 0.35))
context.addPath(tilePath)
context.setFillColor(color(0x141416))
context.fillPath()
context.restoreGState()
fill(tilePath, gradient([(color(0x1E1E21), 0), (color(0x111113), 0.55), (color(0x0B0B0D), 1)]), from: tile.minY, to: tile.maxY)
rim(tilePath, width: 3, gradient([(color(0xFFFFFF, 0.22), 0), (color(0xFFFFFF, 0.06), 0.5), (color(0xFFFFFF, 0.1), 1)]),
    from: tile.minY, to: tile.maxY)

// Glow beneath the folder
context.saveGState()
context.addPath(tilePath)
context.clip()
glow(CGPoint(x: 512, y: 742), radius: CGSize(width: 330, height: 90), color(0x6E66C8, 0.42))
context.restoreGState()

// Back folder
fill(back, gradient([(color(0x75757D), 0), (color(0x4A4A52), 1)]), from: 300, to: 560)
rim(back, width: 2.5, gradient([(color(0xFFFFFF, 0.55), 0), (color(0xFFFFFF, 0.12), 0.6)]), from: 300, to: 560)

// Front folder, with a soft shadow onto the back folder
context.saveGState()
context.setShadow(offset: CGSize(width: 0, height: -6), blur: 18, color: color(0x000000, 0.4))
context.addPath(front)
context.setFillColor(color(0x55555D))
context.fillPath()
context.restoreGState()
fill(front, gradient([(color(0x74747D), 0), (color(0x44434E), 0.45), (color(0x25242E), 1)]), from: 404, to: 742)
context.saveGState()
context.addPath(front)
context.clip()
glow(CGPoint(x: 512, y: 575), radius: CGSize(width: 250, height: 125), color(0x5C55B0, 0.75))
glow(CGPoint(x: 512, y: 760), radius: CGSize(width: 300, height: 80), color(0x8A82E0, 0.35))
context.restoreGState()
rim(front, width: 3, gradient([(color(0xFFFFFF, 0.6), 0), (color(0xFFFFFF, 0.22), 0.5), (color(0xD9D4FF, 0.55), 1)]),
    from: 404, to: 742)

let output = URL(fileURLWithPath: CommandLine.arguments.count > 1 ? CommandLine.arguments[1] : "cache-dark.png")
let png = NSBitmapImageRep(cgImage: context.makeImage()!).representation(using: .png, properties: [:])!
// Drop the EXIF and text chunks AppKit adds; the release audit rejects embedded metadata.
var clean = png.prefix(8)
var offset = 8
while offset + 12 <= png.count {
    let size = png[offset..<offset + 4].reduce(0) { $0 << 8 | Int($1) }
    let kind = String(decoding: png[offset + 4..<offset + 8], as: UTF8.self)
    if !["eXIf", "tEXt", "iTXt", "zTXt"].contains(kind) { clean += png[offset..<offset + 12 + size] }
    offset += 12 + size
}
try Data(clean).write(to: output)
print("Drew \(output.path)")
