// Draws Cache's artwork as vectors, rendered straight at each output size so nothing is resampled.
// Shape, colours and light are measured from the original artwork. Usage:
//   swift scripts/mac/icon.swift
// writes src/mac/Resources/cache-dark.png (1024 px Dock icon with margin and shadow),
// cache-panel.png and @2x (48 and 96 px tile for the panel) and src/umbrel/web/icon.png (256 px tile).
import AppKit

let root = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
let srgb = CGColorSpace(name: CGColorSpace.sRGB)!

func color(_ hex: UInt32, _ alpha: CGFloat = 1) -> CGColor {
    CGColor(colorSpace: srgb, components: [CGFloat(hex >> 16 & 255) / 255, CGFloat(hex >> 8 & 255) / 255,
                                           CGFloat(hex & 255) / 255, alpha])!
}

func gradient(_ stops: [(CGColor, CGFloat)]) -> CGGradient {
    CGGradient(colorsSpace: srgb, colors: stops.map(\.0) as CFArray, locations: stops.map(\.1))!
}

/// Polygon with each corner rounded by its own radius, in tile units. Points run clockwise from the top left.
func rounded(_ corners: [(CGFloat, CGFloat, CGFloat)]) -> CGPath {
    let path = CGMutablePath()
    let points = corners.map { CGPoint(x: $0.0, y: $0.1) }
    path.move(to: CGPoint(x: (points.last!.x + points[0].x) / 2, y: (points.last!.y + points[0].y) / 2))
    for index in points.indices {
        path.addArc(tangent1End: points[index], tangent2End: points[(index + 1) % points.count], radius: corners[index].2)
    }
    path.closeSubpath()
    return path
}

// Geometry in tile units (0...1), measured from the original.
let tilePath = CGPath(roundedRect: CGRect(x: 0, y: 0, width: 1, height: 1), cornerWidth: 0.269, cornerHeight: 0.269, transform: nil)
let back = rounded([(0.203, 0.246, 0.06), (0.430, 0.246, 0.035), (0.520, 0.292, 0.035),
                    (0.785, 0.292, 0.06), (0.785, 0.62, 0), (0.203, 0.62, 0)])
let front = rounded([(0.153, 0.370, 0.055), (0.845, 0.370, 0.055), (0.770, 0.785, 0.07), (0.228, 0.785, 0.07)])

/// Draw the tile into `context`, whose coordinates are already one tile unit per point, top-left origin.
func drawTile(_ context: CGContext, pixelsPerUnit: CGFloat) {
    func fill(_ path: CGPath, _ shade: CGGradient, _ top: CGFloat, _ bottom: CGFloat) {
        context.saveGState(); context.addPath(path); context.clip()
        context.drawLinearGradient(shade, start: CGPoint(x: 0, y: top), end: CGPoint(x: 0, y: bottom), options: [])
        context.restoreGState()
    }
    func glow(_ path: CGPath, _ center: CGPoint, _ radius: CGSize, _ tint: CGColor) {
        context.saveGState(); context.addPath(path); context.clip()
        context.translateBy(x: center.x, y: center.y); context.scaleBy(x: 1, y: radius.height / radius.width)
        context.drawRadialGradient(gradient([(tint, 0), (tint.copy(alpha: 0)!, 1)]), startCenter: .zero, startRadius: 0,
                                   endCenter: .zero, endRadius: radius.width, options: [])
        context.restoreGState()
    }
    /// A shape blurred by `blur` tile units: drawn off-canvas so only its offset shadow lands in place.
    func soft(_ shape: CGPath, _ tint: CGColor, blur: CGFloat, within clip: CGPath, stroke: CGFloat? = nil) {
        context.saveGState(); context.addPath(clip); context.clip()
        context.setShadow(offset: CGSize(width: 0, height: -4 * pixelsPerUnit), blur: blur * pixelsPerUnit, color: tint)
        context.translateBy(x: 0, y: -4)
        if let stroke {
            context.addPath(shape); context.setLineWidth(stroke); context.setStrokeColor(color(0x000000)); context.strokePath()
        } else {
            context.addPath(shape); context.setFillColor(color(0x000000)); context.fillPath()
        }
        context.restoreGState()
    }
    /// A band of light just inside the shape's edge. Never thinner than one pixel, so small sizes stay crisp.
    func rim(_ path: CGPath, _ width: CGFloat, _ shade: CGGradient, _ top: CGFloat, _ bottom: CGFloat) {
        let width = max(width, 1 / pixelsPerUnit)
        context.saveGState(); context.addPath(path); context.clip()
        context.addPath(path.copy(strokingWithWidth: width * 2, lineCap: .round, lineJoin: .round, miterLimit: 10)); context.clip()
        context.drawLinearGradient(shade, start: CGPoint(x: 0, y: top), end: CGPoint(x: 0, y: bottom), options: [])
        context.restoreGState()
    }

    // Tile: soft graphite, lighter at the top, with a glassy light edge.
    fill(tilePath, gradient([(color(0x2C2C2E), 0), (color(0x252526), 0.2), (color(0x1D1D1E), 0.55), (color(0x121213), 1)]), 0, 1)
    // A soft glassy light just inside the edge, then a dark outline that defines the tile on any background.
    soft(tilePath, color(0xFFFFFF, 0.10), blur: 0.035, within: tilePath, stroke: 0.02)
    rim(tilePath, 0.005, gradient([(color(0x000000, 0.8), 0), (color(0x000000, 0.8), 1)]), 0, 1)
    // Violet light pooling under the folder, brightest along its lower edge.
    glow(tilePath, CGPoint(x: 0.5, y: 0.79), CGSize(width: 0.42, height: 0.10), color(0x6E66CC, 0.50))
    glow(tilePath, CGPoint(x: 0.5, y: 0.785), CGSize(width: 0.30, height: 0.035), color(0x9890E8, 0.45))

    // Back folder.
    fill(back, gradient([(color(0x6A6B72), 0), (color(0x4B4C53), 0.35), (color(0x3E3F45), 1)]), 0.246, 0.62)
    rim(back, 0.007, gradient([(color(0xFFFFFF, 0.55), 0), (color(0xFFFFFF, 0.14), 0.5)]), 0.246, 0.62)

    // Front folder: frosted glass with a violet dome of light and a lit lower edge.
    context.saveGState()
    context.setShadow(offset: CGSize(width: 0, height: -0.008 * pixelsPerUnit), blur: 0.03 * pixelsPerUnit, color: color(0x000000, 0.45))
    context.addPath(front); context.setFillColor(color(0x40404A)); context.fillPath()
    context.restoreGState()
    fill(front, gradient([(color(0x7A7A83), 0), (color(0x63636C), 0.22), (color(0x45454F), 0.5), (color(0x383842), 0.75), (color(0x3A3A46), 1)]), 0.370, 0.785)
    // The violet dome: a soft arc of light, brightest along its top, darker beneath.
    soft(CGPath(ellipseIn: CGRect(x: 0.28, y: 0.46, width: 0.44, height: 0.21), transform: nil), color(0x7470D0, 0.55), blur: 0.05, within: front)
    soft(CGPath(ellipseIn: CGRect(x: 0.32, y: 0.565, width: 0.36, height: 0.14), transform: nil), color(0x2C2C36, 0.35), blur: 0.05, within: front)
    glow(front, CGPoint(x: 0.5, y: 0.80), CGSize(width: 0.34, height: 0.08), color(0x8A84DC, 0.40))
    soft(front, color(0xFFFFFF, 0.18), blur: 0.015, within: front, stroke: 0.01)
    rim(front, 0.008, gradient([(color(0xFFFFFF, 0.6), 0), (color(0xFFFFFF, 0.3), 0.5), (color(0xE0DCFF, 0.6), 1)]), 0.370, 0.785)
}

/// Render at an exact pixel size. With a margin, the tile sits on Apple's icon grid with a soft shadow.
func render(pixels: Int, margin: Bool) -> Data {
    let size = CGFloat(pixels)
    let context = CGContext(data: nil, width: pixels, height: pixels, bitsPerComponent: 8, bytesPerRow: 0,
                            space: srgb, bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)!
    context.translateBy(x: 0, y: size)
    context.scaleBy(x: 1, y: -1)
    let inset = margin ? size * 100 / 1024 : 0
    let unit = size - inset * 2
    context.translateBy(x: inset, y: inset)
    context.scaleBy(x: unit, y: unit)
    if margin {
        context.saveGState()
        context.setShadow(offset: CGSize(width: 0, height: -size * 10 / 1024), blur: size * 28 / 1024, color: color(0x000000, 0.35))
        context.addPath(tilePath); context.setFillColor(color(0x1F1F20)); context.fillPath()
        context.restoreGState()
    }
    drawTile(context, pixelsPerUnit: unit)
    let data = NSBitmapImageRep(cgImage: context.makeImage()!).representation(using: .png, properties: [:])!
    // Drop the EXIF and text chunks AppKit adds; the release audit rejects embedded metadata.
    var clean = data.prefix(8)
    var offset = 8
    while offset + 12 <= data.count {
        let length = data[offset..<offset + 4].reduce(0) { $0 << 8 | Int($1) }
        let kind = String(decoding: data[offset + 4..<offset + 8], as: UTF8.self)
        if !["eXIf", "tEXt", "iTXt", "zTXt"].contains(kind) { clean += data[offset..<offset + 12 + length] }
        offset += 12 + length
    }
    return Data(clean)
}

for (path, pixels, margin) in [("src/mac/Resources/cache-dark.png", 1024, true),
                               ("src/mac/Resources/cache-panel.png", 48, false),
                               ("src/mac/Resources/cache-panel@2x.png", 96, false),
                               ("src/umbrel/web/icon.png", 256, false)] {
    let target = CommandLine.arguments.count > 1 ? URL(fileURLWithPath: CommandLine.arguments[1]).appendingPathComponent(URL(fileURLWithPath: path).lastPathComponent)
                                                 : root.appendingPathComponent(path)
    try render(pixels: pixels, margin: margin).write(to: target)
    print("Drew \(target.path)")
}
