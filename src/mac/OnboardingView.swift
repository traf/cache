import AppKit
import SwiftUI

struct OnboardingView: View {
    let model: AppModel
    let maximumHeight: CGFloat
    let navigate: (MenuBarPanel.Page) -> Void

    var body: some View {
        PanelPage(maximumHeight: maximumHeight) {
            HStack {
                Spacer()
                CacheMenu(model: model, navigate: navigate)
            }
        } content: {
            VStack(spacing: 24) {
                HStack(spacing: 20) {
                    BrandIcon(.umbrel)
                    Image(systemName: "arrow.left.arrow.right")
                        .font(.system(size: 14)).foregroundStyle(.secondary)
                    BrandIcon(.cache)
                }.accessibilityHidden(true)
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
    }
}
