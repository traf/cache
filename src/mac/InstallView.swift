import AppKit
import SwiftUI

struct InstallView: View {
    let maximumHeight: CGFloat

    var body: some View {
        PanelPage(maximumHeight: maximumHeight) {
            HStack {
                Spacer()
                BrandIcon(.cache).accessibilityHidden(true)
                Spacer()
            }
        } content: {
            VStack(spacing: 12) {
                Text("Install Cache").cacheText(.hero)
                Text("Quit Cache, then drag it to Applications.\nOpen it there to get started.")
                    .cacheText(.body).foregroundStyle(.secondary)
                .multilineTextAlignment(.center)
                .fixedSize(horizontal: false, vertical: true)
            }.frame(maxWidth: .infinity)
        } footer: {
            Button { NSApp.terminate(nil) } label: {
                Text("Quit Cache").frame(maxWidth: .infinity)
            }.cacheAction(prominent: true).keyboardShortcut(.defaultAction)
        }
    }
}
