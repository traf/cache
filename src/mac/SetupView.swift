import SwiftUI

struct SetupView: View {
    @Bindable var model: AppModel
    let maximumHeight: CGFloat
    let back: () -> Void

    var body: some View {
        PanelPage(maximumHeight: maximumHeight) {
            PanelHeading(title: model.isConfigured ? "Load your folders" : "Connect Umbrel", back: {
                model.cancelBrowserPairing()
                back()
            }).disabled(model.changingSetup)
        } content: {
            Text(model.isConfigured
                 ? "Open Umbrel to load your Home folders.\nThen choose what to sync here."
                 : "Choose Allow this Mac on your Umbrel.\nCache returns here automatically.")
                .cacheText(.body).foregroundStyle(.secondary)
                .multilineTextAlignment(.center)
                .frame(maxWidth: .infinity)
        } footer: {
            Button {
                Task { await model.connectInBrowser(managingFolders: model.isConfigured) }
            } label: {
                Text(model.changingSetup ? "Connecting…" : model.browserPairing == nil ? "Open Umbrel" : "Reopen Umbrel")
                    .frame(maxWidth: .infinity)
            }.cacheAction(prominent: true).disabled(model.changingSetup)
        }
    }
}
