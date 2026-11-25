import SwiftUI

struct UpdateView: View {
    let driver: UpdateDriver
    let maximumHeight: CGFloat
    let back: () -> Void

    var body: some View {
        PanelPage(maximumHeight: maximumHeight) {
            PanelHeading(title: "Updates", back: back)
        } content: {
            VStack(spacing: 20) {
                BrandIcon(.cache).accessibilityHidden(true)
                Text(driver.detail).cacheText(.body).foregroundStyle(.secondary)
                    .multilineTextAlignment(.center).frame(minHeight: 60)
                ProgressView(value: driver.progress ?? 0)
                    .opacity(driver.progress == nil ? 0 : 1)
                    .accessibilityHidden(driver.progress == nil)
            }.frame(maxWidth: .infinity)
        } footer: {
            Button { driver.performAction() } label: {
                Text(driver.actionTitle).frame(maxWidth: .infinity)
            }.cacheAction(prominent: true).disabled(!driver.canPerformAction)
        }
    }
}
