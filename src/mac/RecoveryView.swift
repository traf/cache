import SwiftUI

struct RecoveryView: View {
    let model: AppModel
    let maximumHeight: CGFloat
    let back: () -> Void
    @State private var folders: [RecoveryFolder] = []
    @State private var folderID = ""
    @State private var files: [SavedFile] = []
    @State private var search = ""
    @State private var expanded: String?
    @State private var loading = true
    @State private var message = ""
    @State private var confirmation: Choice?

    private struct Choice {
        let folder: String
        let path: String
        let displayPath: String
        let version: String
    }
    private var visibleFiles: [SavedFile] {
        files.filter { search.isEmpty || $0.displayPath.localizedStandardContains(search) }
    }

    var body: some View {
        PanelPage(maximumHeight: maximumHeight) {
            PanelHeading(title: "Recover files", back: back).disabled(model.restoringFile)
        } content: {
            VStack(alignment: .leading, spacing: 12) {
                Text("Versions saved on this Mac from changes on Umbrel.")
                    .cacheText(.body).foregroundStyle(.secondary)
                MenuRow(icon: "folder", title: folderID.isEmpty ? "Cache" : folders.first(where: { $0.id == folderID })?.name ?? "Folder", detail: folderID.isEmpty ? "All folders" : "Folder") {
                    Picker("Folder", selection: $folderID) {
                        Text("Cache").tag("")
                        ForEach(folders) { Text($0.name).tag($0.id) }
                    }.pickerStyle(.inline).labelsHidden()
                }.disabled(folders.isEmpty || model.restoringFile)
                TextField("", text: $search)
                    .textFieldStyle(.plain)
                    .overlay(alignment: .leading) {
                        if search.isEmpty {
                            Text("Search files").foregroundStyle(CacheTheme.placeholder)
                                .allowsHitTesting(false).accessibilityHidden(true)
                        }
                    }
                    .cacheText(.body)
                    .padding(.horizontal, 16).frame(height: 40).cacheSurface(in: Capsule())
                    .accessibilityLabel("Search files").disabled(model.restoringFile)
                if loading {
                    Text("Loading saved versions…").cacheText(.detail).foregroundStyle(.secondary)
                } else if visibleFiles.isEmpty && message.isEmpty {
                    Text(search.isEmpty ? "No saved versions." : "No matching files.")
                        .cacheText(.detail).foregroundStyle(.secondary)
                }
                RowGroup(items: visibleFiles) { file in
                    SavedFileRow(file: file, expanded: Binding(get: { expanded == file.id }, set: { expanded = $0 ? file.id : nil })) { version in
                        confirmation = Choice(folder: file.folderID, path: file.path, displayPath: file.displayPath, version: version)
                    }
                }.disabled(model.restoringFile || loading)
                if !message.isEmpty {
                    Text(message).cacheText(.caption).foregroundStyle(.secondary)
                }
                if folders.first(where: { $0.id == folderID })?.versioning == false {
                    Text("Version history is off for this folder.").cacheText(.caption).foregroundStyle(.secondary)
                }
            }
        } footer: {
            HStack(spacing: 12) {
                Button { model.openUmbrel(.recovery) } label: {
                    Text("Saved on Umbrel ↗").frame(maxWidth: .infinity)
                }.cacheAction(compact: true)
                Button { model.openUmbrel(.backups) } label: {
                    Text("Backups ↗").frame(maxWidth: .infinity)
                }.cacheAction(compact: true)
            }.disabled(!model.isConfigured || model.restoringFile)
        }
        .task(id: folderID) { await load() }
        .alert("Restore this file?", isPresented: Binding(get: { confirmation != nil }, set: { if !$0 { confirmation = nil } }), presenting: confirmation) { choice in
            Button("Cancel", role: .cancel) {}
            Button("Restore") { Task { await restore(choice) } }
        } message: { choice in
            Text("\(choice.displayPath)\n\nSyncthing will replace any current file at this location. The restored file syncs to Umbrel when connected and this folder is enabled.")
        }
    }

    private func load() async {
        loading = true; files = []; expanded = nil; message = ""
        do {
            let available = try await model.recoveryFolders()
            try Task.checkCancellation()
            folders = available
            var result: [SavedFile] = []
            var unavailable: [String] = []
            for folder in available where folderID.isEmpty || folder.id == folderID {
                do { result += try await model.recoveryVersions(folder: folder.id) }
                catch {
                    try Task.checkCancellation()
                    if !folderID.isEmpty { throw error }
                    unavailable.append(folder.name)
                }
                try Task.checkCancellation()
            }
            try Task.checkCancellation()
            files = result.sorted { $0.versions[0].date > $1.versions[0].date }
            message = unavailable.isEmpty ? "" : "Couldn’t load versions from: \(unavailable.joined(separator: ", "))."
            loading = false
        } catch is CancellationError {} catch { loading = false; message = error.localizedDescription }
    }

    private func restore(_ choice: Choice) async {
        message = "Restoring…"
        do {
            try await model.restoreVersion(folder: choice.folder, path: choice.path, version: choice.version)
            await load()
            message = ["Restored on this Mac. Syncthing will sync it when connected.", message].filter { !$0.isEmpty }.joined(separator: "\n")
        } catch { message = ""; model.actionError = error.localizedDescription }
    }
}

private struct SavedFileRow: View {
    let file: SavedFile
    @Binding var expanded: Bool
    let restore: (String) -> Void
    @State private var version = ""

    var body: some View {
        DisclosureGroup(isExpanded: $expanded) {
            VStack(alignment: .leading, spacing: 12) {
                if file.versions.count > 1 {
                    MenuRow(icon: "clock.arrow.circlepath", title: "Version",
                            detail: (file.versions.first(where: { $0.id == version }) ?? file.versions[0]).label) {
                        Picker("Version", selection: Binding(get: { version.isEmpty ? file.versions[0].id : version }, set: { version = $0 })) {
                            ForEach(file.versions) { Text($0.label).tag($0.id) }
                        }.pickerStyle(.inline).labelsHidden()
                    }
                } else {
                    Text(file.versions[0].label).cacheText(.caption).foregroundStyle(.secondary)
                }
                Button { restore(version.isEmpty ? file.versions[0].id : version) } label: {
                    Text("Restore").frame(maxWidth: .infinity)
                }.cacheAction(prominent: true)
            }.padding(.vertical, 8)
        } label: {
            HStack(spacing: 10) {
                Image(systemName: "doc").foregroundStyle(.secondary)
                RowText(title: file.name, detail: file.directory)
            }.frame(minHeight: CacheTheme.groupedDetailRowHeight)
        }
        .padding(.horizontal, CacheTheme.groupedRowInset)
        .tint(.secondary)
    }
}
