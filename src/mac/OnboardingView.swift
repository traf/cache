import AppKit
import SwiftUI

struct OnboardingView: View {
    let model: AppModel
    let maximumHeight: CGFloat
    let navigate: (MenuBarPanel.Page) -> Void

    var body: some View {
        PanelPage(maximumHeight: maximumHeight) {
            EmptyView()
        } content: {
            VStack(spacing: 24) {
                BrandIcon(size: 96).accessibilityHidden(true)
                VStack(spacing: 12) {
                    Text("Your Umbrel.\nOn your Mac.").cacheText(.hero)
                    Text("The folders you choose, available in Finder.\nReady to use offline.")
                        .cacheText(.body).foregroundStyle(.secondary)
                }
                .multilineTextAlignment(.center)
                .fixedSize(horizontal: false, vertical: true)
            }.frame(maxWidth: .infinity)
        } footer: {
            Button {
                navigate(.setup)
                Task { await model.connectInBrowser() }
            } label: {
                Text("Set up Cache").frame(maxWidth: .infinity)
            }.cacheAction(prominent: true).keyboardShortcut(.defaultAction)
        }
        // The menu floats in the corner, where other pages put it in their header,
        // so the welcome content isn't pushed down by an otherwise empty row.
        .overlay(alignment: .topTrailing) {
            CacheMenu(model: model, navigate: navigate)
                .padding([.top, .trailing], CacheTheme.headerInset - CacheTheme.inset)
        }
    }
}
