import AppKit
import CacheCore
import SwiftUI

/// Umbrel's charcoal palette, with one shared shape for each surface level.
enum CacheTheme {
    static let inset: CGFloat = 28
    static let headerInset: CGFloat = 16
    static let panelWidth: CGFloat = 400
    static let panelCorner: CGFloat = 36
    static let corner: CGFloat = 12
    static let groupedCorner: CGFloat = 20
    static let rowHeight: CGFloat = 56
    static let groupedRowHeight: CGFloat = 40
    static let groupedDetailRowHeight: CGFloat = 52
    static let groupedRowInset: CGFloat = 12
    static let groupedIconSize: CGFloat = 17
    static let groupedIconWidth: CGFloat = 20
    static let iconSize: CGFloat = 21
    static let iconWidth: CGFloat = 26
    static let accent = Color(red: 0.43, green: 0.37, blue: 1)
    static let placeholder = Color.white.opacity(0.2)
    static let canvas = Color(nsColor: windowColor)
    static let solidSurface = Color(white: 0.16)
    static let windowColor = NSColor(srgbRed: 32.0 / 255, green: 32.0 / 255, blue: 32.0 / 255, alpha: 1)
}

extension SyncPhase {
    var statusColor: NSColor {
        switch self {
        case .upToDate: .white
        case .syncing: .systemGreen
        case .needsAttention: .systemOrange
        case .checking, .offline, .paused: .systemGray
        }
    }

    var tint: Color { Color(nsColor: statusColor) }

    var shortTitle: String {
        switch self {
        case .checking: "Checking"
        case .upToDate: "Up to date"
        case .syncing: "Syncing"
        case .offline: "Offline"
        case .paused: "Paused"
        case .needsAttention: "Needs attention"
        }
    }
}

enum CacheText {
    case hero, title, brand, body, emphasis, detail, caption, badge

    var font: Font {
        switch self {
        case .hero: .system(size: 32, weight: .semibold)
        case .title: .system(size: 24, weight: .semibold)
        case .brand: .system(size: 15, weight: .semibold)
        case .body: .system(size: 13)
        case .emphasis: .system(size: 13, weight: .medium)
        case .detail: .system(size: 12)
        case .caption: .system(size: 11)
        case .badge: .system(size: 11, weight: .medium)
        }
    }

    var tracking: CGFloat {
        switch self {
        case .hero: -0.8
        case .title: -0.4
        default: 0
        }
    }

    var lineSpacing: CGFloat {
        switch self {
        case .body, .detail, .caption: 2
        default: 0
        }
    }
}

private struct CacheSurface<S: Shape>: ViewModifier {
    let shape: S
    @Environment(\.accessibilityReduceTransparency) private var reduceTransparency

    func body(content: Content) -> some View {
        if #available(macOS 26, *) {
            content
                .background(reduceTransparency ? CacheTheme.solidSurface : .clear, in: shape)
                .glassEffect(reduceTransparency ? .identity : .regular, in: shape)
        } else {
            content
                .background(reduceTransparency ? AnyShapeStyle(CacheTheme.solidSurface) : AnyShapeStyle(.ultraThinMaterial), in: shape)
        }
    }
}

enum CacheActionShape { case capsule, circle }

/// Draw the glass on the capsule itself, without an AppKit rectangular button bezel.
private struct CacheButtonStyle: ButtonStyle {
    var prominent: Bool
    var shape: CacheActionShape
    var compact: Bool

    func makeBody(configuration: Configuration) -> some View {
        CacheButtonLabel(label: configuration.label, pressed: configuration.isPressed,
                         prominent: prominent, shape: shape, compact: compact)
    }
}

private struct CacheButtonLabel<Label: View>: View {
    let label: Label
    let pressed: Bool
    let prominent: Bool
    let shape: CacheActionShape
    let compact: Bool
    @Environment(\.isEnabled) private var enabled
    @Environment(\.accessibilityReduceTransparency) private var reduceTransparency
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    private var height: CGFloat { compact ? 30 : 40 }

    var body: some View {
        surface
            .scaleEffect(pressed && !reduceMotion ? 0.98 : 1)
            .animation(reduceMotion ? nil : .easeOut(duration: 0.12), value: pressed)
    }

    private var content: some View {
        label
            .cacheText(compact ? .detail : .emphasis)
            .foregroundStyle(enabled ? Color.primary : Color.secondary)
            .padding(.horizontal, shape == .circle ? 0 : compact ? 12 : 16)
            .frame(width: shape == .circle ? height : nil)
            .frame(minHeight: height)
            .contentShape(Capsule())
    }

    @ViewBuilder
    private var surface: some View {
        if #available(macOS 26, *), !reduceTransparency {
            // Include the label in the glass effect so the container keeps it in
            // the foreground instead of sampling it beneath a separate glass layer.
            content.glassEffect(.regular.tint(prominent ? .white.opacity(enabled ? 0.2 : 0.08) : nil).interactive(enabled), in: Capsule())
        } else {
            content.background {
                Capsule().fill(reduceTransparency ? AnyShapeStyle(CacheTheme.solidSurface) : AnyShapeStyle(.ultraThinMaterial))
                    .overlay { Capsule().strokeBorder(.white.opacity(prominent ? 0.25 : 0.12), lineWidth: 1) }
            }
        }
    }
}

struct GlassActions<Content: View>: View {
    @ViewBuilder var content: () -> Content

    var body: some View {
        if #available(macOS 26, *) {
            GlassEffectContainer(spacing: 12) { content() }
        } else {
            content()
        }
    }
}

extension View {
    func cacheText(_ role: CacheText) -> some View {
        font(role.font).tracking(role.tracking).lineSpacing(role.lineSpacing)
    }
    func cacheSurface(corner: CGFloat = CacheTheme.corner) -> some View {
        cacheSurface(in: RoundedRectangle(cornerRadius: corner, style: .continuous))
    }
    func cacheSurface<S: Shape>(in shape: S) -> some View {
        modifier(CacheSurface(shape: shape))
    }
    func cacheAction(prominent: Bool = false, shape: CacheActionShape = .capsule, compact: Bool = false) -> some View {
        buttonStyle(CacheButtonStyle(prominent: prominent, shape: shape, compact: compact))
    }
}
