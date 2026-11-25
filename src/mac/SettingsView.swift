import ServiceManagement
import SwiftUI

struct SettingsView: View {
    @Bindable var model: AppModel
    let maximumHeight: CGFloat
    let navigate: (MenuBarPanel.Page) -> Void
    let back: () -> Void

    var body: some View {
        PanelPage(maximumHeight: maximumHeight) {
            PanelHeading(title: "Settings", back: back)
        } content: {
            VStack(alignment: .leading, spacing: 14) {
                if model.isConfigured {
                    Button { model.openFolder() } label: {
                        RowLabel(icon: "folder", title: "Local folder", detail: "~/Cache", accessory: "arrow.up.right")
                    }.cacheAction()
                } else {
                    Button { navigate(.setup) } label: {
                        RowLabel(icon: "externaldrive", title: "Connect your Umbrel", detail: "Pair this Mac to start", accessory: "chevron.right")
                    }.cacheAction()
                }

                SwitchRow(icon: "power", title: "Launch at login",
                          detail: "Start Cache when you sign in",
                          onValue: "Enabled", offValue: "Disabled",
                          isOn: Binding(get: { model.launchAtLogin }, set: { enabled in
                              Task { await model.setLaunchAtLogin(enabled) }
                          }))
                    .padding(.horizontal, 20).padding(.vertical, 6)
                    .cacheSurface(in: Capsule()).disabled(model.changingLogin)

                if model.loginStatus == .requiresApproval {
                    Button("Allow in System Settings…") { SMAppService.openSystemSettingsLoginItems() }
                        .cacheAction(compact: true)
                }

                Button { navigate(.connections) } label: {
                    RowLabel(icon: "network", title: "Connections", detail: "Nearby & remote access", accessory: "chevron.right")
                }.cacheAction()

                Button { navigate(.recovery) } label: {
                    RowLabel(icon: "clock.arrow.circlepath", title: "Recover files", detail: "Deleted files & older versions", accessory: "chevron.right")
                }.cacheAction()
            }
        } footer: {
            Text("Closing this panel keeps Cache running.\nQuitting or sleeping your Mac pauses transfers.")
                .cacheText(.caption).foregroundStyle(.secondary)
        }
        .task { await model.refresh() }
    }

}

struct ConnectionsView: View {
    let model: AppModel
    let maximumHeight: CGFloat
    let back: () -> Void

    var body: some View {
        PanelPage(maximumHeight: maximumHeight) {
            PanelHeading(title: "Connections", back: back)
        } content: {
            VStack(spacing: 14) {
                Button { model.openUmbrel(.connection) } label: {
                    RowLabel(icon: "externaldrive", title: "Manage this Mac", detail: "Revoke access on Umbrel", accessory: "arrow.up.right")
                }.cacheAction()
                Button { Task { await model.connectInBrowser() } } label: {
                    RowLabel(icon: "arrow.triangle.2.circlepath", title: "Reconnect this Mac", detail: "Approve again; keep your folders", accessory: "arrow.up.right")
                }.cacheAction().disabled(model.changingSetup)
                DetailRow(icon: "wifi", title: "On the same network",
                          detail: "Find nearby devices automatically")
                DetailRow(icon: "globe", title: "Away from home",
                          detail: "Find devices with public discovery")
                DetailRow(icon: "arrow.triangle.branch", title: "Relay fallback",
                          detail: "Encrypted, but may be slower")
            }
        } footer: {
            VStack(alignment: .leading, spacing: 10) {
                Text("Both devices must be awake and reachable.\nTailscale isn’t required for synchronization.")
                Text("Public discovery sees device IDs and IP addresses. Relays see connection metadata, never file contents.")
            }.cacheText(.caption).foregroundStyle(.secondary)
        }
    }
}

