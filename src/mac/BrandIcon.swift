import AppKit
import CacheCore
import SwiftUI

/// Product artwork in a shared, optically aligned icon frame.
struct BrandIcon: View {
    enum Brand: String {
        case cache = "Cache"
        case umbrel = "Umbrel"
    }

    let brand: Brand
    var size: CGFloat

    init(_ brand: Brand, size: CGFloat = 72) {
        self.brand = brand
        self.size = size
    }

    private static let cacheImage = artwork("cache-dark", extension: "png")
    private static let umbrelImage = artwork("umbrel-dark", extension: "png")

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
        Image(nsImage: brand == .cache ? Self.cacheImage : Self.umbrelImage)
            .renderingMode(.original).resizable().scaledToFit()
            // Both complete app icons have the same 10% transparent margin.
            .frame(width: size * 1.25, height: size * 1.25)
            .frame(width: size, height: size)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(brand.rawValue)
    }
}
