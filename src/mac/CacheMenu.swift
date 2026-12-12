import AppKit
import SwiftUI

/// Native menu items, separators and keyboard behavior inside the shared glass trigger.
struct CacheMenu: View {
    let model: AppModel
    let navigate: (MenuBarPanel.Page) -> Void
    @State private var confirmQuit = false

    var body: some View {
        Menu {
            if model.isConfigured {
                Button(model.paused ? "Resume sync" : "Pause sync") { Task { await model.togglePause() } }
                    .disabled(model.folders.isEmpty || model.changingPause || model.coordinator?.snapshot == nil)
                Button("Recent activity") { navigate(.activity) }
                Menu("Recover files") {
                    Button("Saved on Umbrel…") { model.openUmbrel(.recovery) }
                    Button("Saved on this Mac…") { navigate(.recovery) }
                }
            } else {
                Button("Set up Cache…") { navigate(.setup) }
            }
            Divider()
            Button("Settings…") { navigate(.settings) }.keyboardShortcut(",")
            if model.updates.enabled {
                Button("Check for updates…") {
                    navigate(.updates)
                    model.updates.check()
                }
            }
            Divider()
            Button("Quit Cache") {
                if model.isConfigured { confirmQuit = true }
                else { NSApplication.shared.terminate(nil) }
            }.keyboardShortcut("q")
        } label: {
            Image(systemName: "ellipsis").font(.system(size: 14, weight: .medium))
                .frame(width: 18, height: 18)
        }
        .menuStyle(.button).menuIndicator(.hidden)
        .cacheAction(shape: .circle, compact: true)
        .help("More options").accessibilityLabel("More options")
        .alert("Quit Cache?", isPresented: $confirmQuit) {
            Button("Cancel", role: .cancel) {}
            Button("Quit") { NSApplication.shared.terminate(nil) }
        } message: {
            Text("Synchronization stops when Cache quits. Your local files remain available.")
        }
    }
}
