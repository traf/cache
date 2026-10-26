import SwiftUI

struct FolderSelectionList: View {
    let folders: [AvailableFolder]
    @Binding var selection: Set<String>

    private var selectedSize: String? {
        let selected = folders.filter { selection.contains($0.id) }
        guard selected.allSatisfy({ $0.bytes != nil }) else { return nil }
        let total = selected.reduce(Int64(0)) { result, folder in
            let (sum, overflow) = result.addingReportingOverflow(folder.bytes ?? 0)
            return overflow ? Int64.max : sum
        }
        return ByteCountFormatter.string(fromByteCount: total, countStyle: .file)
    }

    var body: some View {
        VStack(spacing: 16) {
            RowGroup(items: folders) { folder in
                SwitchRow(icon: "folder", title: folder.name, detail: folder.size,
                    onValue: "Selected for automatic sync", offValue: "Stays on Umbrel",
                    isOn: Binding(get: { selection.contains(folder.id) }, set: { selected in
                        if selected { selection.insert(folder.id) } else { selection.remove(folder.id) }
                    }), grouped: true)
            }
            HStack {
                Text("\(selection.count) selected")
                Spacer()
                Text(selectedSize.map { "\($0) on this Mac" } ?? "Size not available yet")
            }.cacheText(.detail).foregroundStyle(.secondary).monospacedDigit()
        }
    }
}

struct FolderSettingsView: View {
    let model: AppModel
    let maximumHeight: CGFloat
    @Binding var selection: Set<String>
    let cancel: () -> Void
    let save: () -> Void
    var body: some View {
        PanelPage(maximumHeight: maximumHeight) {
            ScreenHeading(title: "Choose your folders", subtitle: "Keep these Umbrel folders in ~/Cache.")
        } content: {
            if model.catalog.isEmpty {
                DetailRow(icon: "folder", title: "No folders yet", detail: model.supportsLocalFolders ? "Add folders to ~/Cache after starting" : "Add a folder to Home on Umbrel")
            } else {
                FolderSelectionList(folders: model.catalog, selection: $selection)
                    .disabled(model.changingSelection)
            }
        } footer: {
            VStack(spacing: 14) {
                Text(model.supportsLocalFolders
                     ? "New folders added to ~/Cache sync automatically.\nChanges sync both ways; unchecked copies stay in place."
                     : "Changes and deletions sync both ways.\nUnselected folders stay on Umbrel; existing Mac copies are kept.")
                    .cacheText(.caption).foregroundStyle(.secondary)
                GlassActions {
                    HStack(spacing: 12) {
                        Button(action: cancel) {
                            Text("Cancel").frame(maxWidth: .infinity)
                        }.cacheAction().keyboardShortcut(.cancelAction).disabled(model.changingSelection)
                        Button(action: save) {
                            Text(model.changingSelection ? "Applying…" : model.hasChosenFolders ? "Save changes" : "Start syncing")
                                .frame(maxWidth: .infinity)
                        }
                        .cacheAction(prominent: true).keyboardShortcut(.defaultAction)
                        .disabled(!model.canChooseFolders || model.changingSelection ||
                                  (model.hasChosenFolders && selection == model.selectedFolders) ||
                                  (!model.hasChosenFolders && !model.supportsLocalFolders && selection.isEmpty))
                    }
                }
            }
        }
        .task { await model.refreshCatalog() }
        .onChange(of: model.coordinator?.snapshot?.sampledAt) { _, _ in
            Task { await model.refreshCatalog() }
        }
    }
}
