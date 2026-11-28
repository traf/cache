// Draws the disk image window: a black field, an arrow from Cache to Applications
// and light names under both icons. Finder always draws its own names in dark
// text on custom backgrounds; those vanish into the black, so these names sit
// just below them. Positions must match dmg.py.
//
// Finder draws the picture at its own size from the top left and never stretches
// it, so the canvas is far larger than the window: a bigger window, or one that
// opens as a tab, stays black edge to edge.
//
// Usage: swift background.swift <output-folder>
//   writes background.png (2560×1600) and background@2x.png
import AppKit

let width: CGFloat = 2560, height: CGFloat = 1600
let appX: CGFloat = 150, applicationsX: CGFloat = 410, iconY: CGFloat = 139
let field = NSColor.black
let iconSize: CGFloat = 128

func render(scale: CGFloat) -> Data {
    let image = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: Int(width * scale), pixelsHigh: Int(height * scale),
                                 bitsPerSample: 8, samplesPerPixel: 4, hasAlpha: true, isPlanar: false,
                                 colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0)!
    image.size = NSSize(width: width, height: height)
    NSGraphicsContext.saveGraphicsState()
    NSGraphicsContext.current = NSGraphicsContext(bitmapImageRep: image)
    field.setFill()
    NSRect(x: 0, y: 0, width: width, height: height).fill()
    let style = NSImage.SymbolConfiguration(pointSize: 28, weight: .regular)
        .applying(.init(paletteColors: [NSColor(white: 1, alpha: 0.55)]))
    if let arrow = NSImage(systemSymbolName: "arrow.right", accessibilityDescription: nil)?.withSymbolConfiguration(style) {
        // AppKit draws from the bottom left; Finder positions are from the top left.
        let center = NSPoint(x: (appX + applicationsX) / 2, y: height - iconY)
        arrow.draw(in: NSRect(x: center.x - arrow.size.width / 2, y: center.y - arrow.size.height / 2,
                              width: arrow.size.width, height: arrow.size.height))
    }
    let label: [NSAttributedString.Key: Any] = [.font: NSFont.systemFont(ofSize: 13, weight: .medium),
                                                 .foregroundColor: NSColor(white: 1, alpha: 0.85)]
    for (name, x) in [("Cache", appX), ("Applications", applicationsX)] {
        let text = NSAttributedString(string: name, attributes: label)
        let top = iconY + iconSize / 2 + 26
        text.draw(at: NSPoint(x: x - text.size().width / 2, y: height - top - text.size().height))
    }
    NSGraphicsContext.restoreGraphicsState()
    return image.representation(using: .png, properties: [:])!
}

let folder = URL(fileURLWithPath: CommandLine.arguments[1], isDirectory: true)
try render(scale: 1).write(to: folder.appendingPathComponent("background.png"))
try render(scale: 2).write(to: folder.appendingPathComponent("background@2x.png"))
