import CacheCore
import SwiftUI

struct StatusView: View {
    @Bindable var model: AppModel
    let maximumHeight: CGFloat
    let navigate: (MenuBarPanel.Page) -> Void

    var body: some View {
        PanelPage(maximumHeight: maximumHeight) {
            HStack(alignment: .center, spacing: 14) {
                BrandIcon(size: 48)
                VStack(alignment: .leading, spacing: 5) {
                    Text("Cache").cacheText(.title).lineLimit(1)
                    HStack(spacing: 6) {
                        StatusDot(color: model.statusPhase.tint)
                        Text(model.statusTitle)
                            .cacheText(.detail).foregroundStyle(.primary).lineLimit(1)
                    }
                }
                Spacer(minLength: 0)
                HStack(spacing: 8) {
                    if model.updates.driver.offersUpdate, let version = model.updates.driver.availableVersion {
                        Button {
                            navigate(.updates)
                            model.updates.driver.install()
                        } label: {
                            Label("Update available", systemImage: "arrow.down.circle")
                                .lineLimit(1).fixedSize()  // One line; the status text beside it gives way instead.
                        }.cacheAction(compact: true).help("Update to Cache \(version)")
                    }
                    CacheMenu(model: model, navigate: navigate)
                }
            }
        } content: {
            VStack(spacing: 12) {
                HStack {
                    Text("Folders").cacheText(.emphasis).foregroundStyle(.secondary)
                    Spacer()
                    Button("Choose") { navigate(.folders) }
                        .cacheAction(compact: true).disabled(!model.canChooseFolders)
                }
                RowGroup(items: model.folders + (Preview.enabled ? Preview.folders : []), maximumRows: 4.5) { folder in
                    FolderRow(folder: folder) { model.openFolder(folder.localURL) }
                }
                if model.phase == .needsAttention {
                    Button("View sync issues") { navigate(.activity) }
                        .cacheAction(compact: true)
                }
            }
        } footer: {
            Button { model.openFolder() } label: {
                Label("Open folder", systemImage: "folder").frame(maxWidth: .infinity)
            }.cacheAction(prominent: true).disabled(model.folders.isEmpty)
        }
    }

}

private struct FolderRow: View {
    let folder: FolderSnapshot
    let open: () -> Void

    var body: some View {
        Button(action: open) {
            HStack(spacing: 10) {
                Image(systemName: "folder")
                    .font(.system(size: CacheTheme.groupedIconSize)).foregroundStyle(.secondary)
                    .frame(width: CacheTheme.groupedIconWidth)
                Text(folder.name).cacheText(.emphasis).lineLimit(1)
                Spacer()
                Image(systemName: folder.phase == .upToDate ? "checkmark" : folder.phase.symbol)
                    .font(.system(size: 11)).foregroundStyle(folder.phase.tint).frame(width: 40)
            }.frame(maxWidth: .infinity).frame(height: CacheTheme.groupedRowHeight)
                .padding(.horizontal, CacheTheme.groupedRowInset)
                .contentShape(Rectangle())
        }.buttonStyle(.plain)
            .help("\(folder.name) · \(status)\nOpen in Finder")
            .accessibilityLabel(folder.name).accessibilityValue(status)
    }

    private var status: String {
        if folder.phase == .syncing, let progress = folder.progress {
            return "Syncing, \(Int(progress * 100)) percent"
        }
        return folder.pendingItems > 0 ? "\(folder.pendingItems) changes remaining" : folder.phase.shortTitle
    }
}

