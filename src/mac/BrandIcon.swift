import AppKit
import CacheCore
import SwiftUI

/// Cache's app icon in a shared, optically aligned frame.
struct BrandIcon: View {
    var size: CGFloat = 72

    private static let cacheImage: NSImage = {
        // cache-panel.png and @2x load together and draw at their exact pixel sizes.
        guard let image = Bundle.module.image(forResource: "cache-panel") else { preconditionFailure("Missing brand artwork: cache-panel") }
        return image
    }()

    private static let menuImages: [SyncPhase: NSImage] = {
        let source = artwork("cache-mark", extension: "svg")
        source.size = NSSize(width: 18, height: 18)
        return Dictionary(uniqueKeysWithValues: SyncPhase.allCases.map { phase in
            let color = phase.statusColor
            // Bake color into the artwork; status-item template tinting can discard it.
            let image = NSImage(size: source.size, flipped: false) { rect in
                source.draw(in: rect)
                color.setFill()
                rect.fill(using: .sourceIn)
                return true
            }
            image.isTemplate = false
            return (phase, image)
        })
    }()

    static func menuImage(for phase: SyncPhase) -> NSImage { menuImages[phase]! }

    private static func artwork(_ name: String, extension fileExtension: String) -> NSImage {
        guard let url = Bundle.module.url(forResource: name, withExtension: fileExtension),
              let image = NSImage(contentsOf: url) else {
            preconditionFailure("Missing brand artwork: \(name).\(fileExtension)")
        }
        image.isTemplate = false
        return image
    }

    var body: some View {
        Image(nsImage: Self.cacheImage)
            .renderingMode(.original).resizable().scaledToFit()
            .frame(width: size, height: size)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel("Cache")
    }
}
