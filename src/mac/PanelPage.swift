import SwiftUI

/// All pages fit their content, with scrolling only when the screen requires it.
/// Navigation and primary actions stay outside the scrolling body.
struct PanelPage<Header: View, Content: View, Footer: View>: View {
    let maximumHeight: CGFloat
    @ViewBuilder var header: () -> Header
    @ViewBuilder var content: () -> Content
    @ViewBuilder var footer: () -> Footer

    var body: some View {
        VStack(alignment: .leading, spacing: 24) {
            // A page without a header starts its content at the top.
            if Header.self != EmptyView.self {
                // Same column as the content below; only the top sits closer to the panel edge.
                header()
                    .fixedSize(horizontal: false, vertical: true)
                    .padding(.top, CacheTheme.headerInset - CacheTheme.inset)
                    .layoutPriority(1)
            }
            ViewThatFits(in: .vertical) {
                content().fixedSize(horizontal: false, vertical: true)
                ScrollView {
                    content().frame(maxWidth: .infinity, alignment: .leading)
                        .padding(.vertical, 4).padding(.trailing, 6)
                }
                .scrollIndicators(.automatic)
                .scrollBounceBehavior(.basedOnSize)
            }
            footer().fixedSize(horizontal: false, vertical: true).layoutPriority(1)
        }
        .frame(maxHeight: maximumHeight, alignment: .top)
    }
}
