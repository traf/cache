import CacheCore
import Foundation

/// Follow local directory identities; coordinate names without replacing a
/// Syncthing folder ID, index, selection, marker or version history.
extension EngineSession {
    var catalogDirectory: URL { directory.appendingPathComponent("catalog", isDirectory: true) }

    func resolvedFolder(_ folder: PairingOffer.Folder, marker: String) throws -> URL {
        try FolderCatalog.resolve(folder, anchor: record.folderIdentities?[folder.id], in: localRoot, marker: marker)
    }

    @discardableResult
    func reconcileLocalFolders(includeCatalog: Bool = true) async throws -> Bool {
        guard let initial = offer, let identity, isRunning else { return false }
        var config = try await object("config")
        guard var folders = config["folders"] as? [[String: Any]] else { throw SetupError.unsafeConfiguration }
        var changed = false
        var saved = false
        record.folderIdentities = record.folderIdentities ?? [:]
        record.folderRequests = record.folderRequests ?? [:]
        let removing = self.removing
        var missing: [PairingOffer.Folder] = []
        // Record identities even before the companion supports the catalog. This
        // lets later renames be recognized for native .stfolder installations.
        for metadata in initial.folders where record.retained.contains(metadata.id) && !removing.contains(metadata.id) {
            guard let index = folders.firstIndex(where: { $0["id"] as? String == metadata.id }) else {
                // Only an interrupted removal of an unselected copy leaves this gap.
                guard !record.selected.contains(metadata.id) else { throw SetupError.unsafeConfiguration }
                missing.append(metadata)
                continue
            }
            guard let marker = folders[index]["markerName"] as? String,
                  folders[index]["path"] as? String == localRoot.appendingPathComponent(metadata.name).path else {
                throw SetupError.unsafeConfiguration
            }
            let path: URL
            do { path = try resolvedFolder(metadata, marker: marker) } catch EngineError.missingFolder {
                missing.append(metadata)
                continue
            }
            missingSince.removeValue(forKey: metadata.id)
            try verifyMarker(at: path, id: metadata.id, name: marker)
            if record.rootIdentity == nil {
                // A synced folder found inside ~/Cache proves this is the original root.
                record.rootIdentity = try FolderCatalog.Identity.read(localRoot)
                try persist()  // Saved now: a missing folder below stops this pass.
            }
            let anchor = try FolderCatalog.Identity.read(path)
            if record.folderIdentities?[metadata.id] == nil {
                record.folderIdentities?[metadata.id] = anchor
                saved = true
            }
            if path.lastPathComponent != metadata.name {
                // Finish an earlier operation before issuing another rename.
                let pending = record.folderRequests?[metadata.id]
                guard pending == nil || record.failedFolderRequests?.contains(pending!.token) == true else { continue }
                let request = FolderCatalog.Request(id: metadata.id, name: path.lastPathComponent, previousName: pending?.previousName ?? metadata.name)
                if let pending { record.failedFolderRequests?.remove(pending.token) }
                record.folderRequests?[metadata.id] = request
                record.offer = try offer?.replacing(.init(id: metadata.id, name: request.name, bytes: metadata.bytes))
                folders[index]["path"] = path.path
                folders[index]["label"] = request.name
                try installIgnoreRules(for: [path])
                changed = true
            }
        }
        for metadata in missing {
            try leaveCache(metadata, folders: &folders)
            changed = true
        }
        // Finish a removal interrupted before the engine forgot the folder.
        if folders.contains(where: { removing.contains($0["id"] as? String ?? "") }) {
            folders.removeAll { removing.contains($0["id"] as? String ?? "") }
            changed = true
        }
        if changed {
            config["folders"] = folders
            do {
                try await write("config", method: "PUT", object: config)
                try persist()
            } catch { _ = await stop(); throw error }
        } else if saved { try persist() }
        guard includeCatalog, let catalogID = offer?.catalogID else { return changed }
        guard try await configureCatalog(id: catalogID) else { return changed }
        let replyError = try await acceptFolderReplies()
        // A rejected new-folder request can be retried by choosing another local
        // name. Only a definite rejection permits changing the request in flight.
        for request in record.folderRequests?.values.map({ $0 }) ?? [] where request.previousName == nil && record.failedFolderRequests?.contains(request.token) == true {
            let path = try resolvedFolder(.init(id: request.id, name: request.name, bytes: nil), marker: ".stfolder")
            if path.lastPathComponent != request.name {
                record.folderRequests?[request.id] = FolderCatalog.Request(id: request.id, name: path.lastPathComponent, previousName: nil)
                record.failedFolderRequests?.remove(request.token)
                try persist()
            }
        }
        // Placing a new directory in Cache opts it in. Previously deselected
        // copies and existing Umbrel offers remain governed by the picker.
        if hasChosenFolders, let prefix = FolderCatalog.prefix(for: catalogID) {
            let known = Set((offer?.folders.map(\.name) ?? []) + (record.folderRequests?.values.map(\.name) ?? []))
            for path in try FolderCatalog.directories(in: localRoot) where !known.contains(path.lastPathComponent) {
                // A second rename while its first request is in flight is not a
                // new folder. Its stored directory identity still belongs to it.
                let anchor = try FolderCatalog.Identity.read(path)
                if record.folderIdentities?.values.contains(where: { $0.matches(anchor) }) == true { continue }
                guard (record.folderRequests?.count ?? 0) < 256 else { throw SetupError.unsafeConfiguration }
                let id = prefix + "local-" + UUID().uuidString.lowercased().replacingOccurrences(of: "-", with: "")
                record.folderRequests?[id] = FolderCatalog.Request(id: id, name: path.lastPathComponent, previousName: nil)
                record.folderIdentities?[id] = anchor
                try installIgnoreRules(for: [path])
                try persist()
            }
        }
        let requests = (record.folderRequests?.values.map { $0 } ?? []).sorted { $0.id < $1.id }
        try FolderCatalog.write(FolderCatalog.Message(deviceID: identity.deviceID, requests: requests),
                                to: catalogDirectory.appendingPathComponent("mac.json"))
        if let replyError { throw FolderChangeError(message: replyError) }
        return changed || initial != offer
    }

    /// Stop syncing a folder the user moved or deleted out of ~/Cache.
    ///
    /// Throws until the departure is certain and has lasted a few seconds, so an
    /// unmounted disk, replaced root or move in progress never looks like a removal.
    /// A selected folder is then journaled for Umbrel, which moves its copy aside.
    /// An unselected copy only left this Mac, so Umbrel keeps its folder.
    private func leaveCache(_ metadata: PairingOffer.Folder, folders: inout [[String: Any]]) throws {
        guard record.folderRequests?[metadata.id] == nil,
              let anchor = record.folderIdentities?[metadata.id], let root = record.rootIdentity,
              FolderCatalog.departed(metadata, anchor: anchor, from: localRoot, rootAnchor: root) else {
            missingSince.removeValue(forKey: metadata.id)
            throw EngineError.missingFolder(metadata.name)
        }
        let since = missingSince[metadata.id] ?? Date()
        missingSince[metadata.id] = since
        guard Date().timeIntervalSince(since) >= 10 else { throw EngineError.missingFolder(metadata.name) }
        missingSince.removeValue(forKey: metadata.id)
        if record.selected.contains(metadata.id) {
            guard try umbrelResponse()?.features?.contains("remove") == true else {
                throw FolderChangeError(message: "\(metadata.name) left ~/Cache. Update Cache on Umbrel to finish removing it. Files remain in place.")
            }
            record.folderRequests?[metadata.id] = FolderCatalog.Request(id: metadata.id, name: metadata.name, previousName: metadata.name, remove: true)
            record.selected.remove(metadata.id)
            try persist()  // Journal first; restore finishes removing it from the engine.
        } else {
            record.retained.remove(metadata.id)
            record.folderIdentities?.removeValue(forKey: metadata.id)
        }
        folders.removeAll { $0["id"] as? String == metadata.id }
    }

    private func configureCatalog(id: String) async throws -> Bool {
        guard let identity, let offer else { throw SetupError.notReady }
        guard FolderSafety.hasNoSymlinkComponents(catalogDirectory) else { throw SetupError.unsafeConfiguration }
        try FileManager.default.createDirectory(at: catalogDirectory, withIntermediateDirectories: true, attributes: [.posixPermissions: 0o700])
        let ignores = catalogDirectory.appendingPathComponent(".stignore")
        let expected = "!/mac.json\n!/umbrel.json\n*\n"
        guard FolderSafety.hasNoSymlinkComponents(ignores) else { throw SetupError.unsafeConfiguration }
        if FileManager.default.fileExists(atPath: ignores.path) {
            guard try String(contentsOf: ignores, encoding: .utf8) == expected else { throw SetupError.unsafeConfiguration }
        } else { try Data(expected.utf8).write(to: ignores, options: .withoutOverwriting) }
        var config = try await object("config")
        guard var folders = config["folders"] as? [[String: Any]] else { throw SetupError.unsafeConfiguration }
        if let index = folders.firstIndex(where: { $0["id"] as? String == id }) {
            let existing = folders[index]
            guard existing["path"] as? String == catalogDirectory.path,
                  existing["type"] as? String == "sendreceive", existing["markerName"] as? String == ".stfolder",
                  existing["paused"] as? Bool == false,
                  let devices = existing["devices"] as? [[String: Any]],
                  Set(devices.compactMap { $0["deviceID"] as? String }) == Set([identity.deviceID, offer.deviceID]) else {
                throw SetupError.unsafeConfiguration
            }
            if existing["fsWatcherDelayS"] as? Double != 1 {
                folders[index]["fsWatcherDelayS"] = 1
                config["folders"] = folders
                try await write("config", method: "PUT", object: config)
            }
            return true
        }
        let pending = try await object("cluster/pending/folders", query: ["device": offer.deviceID])
        guard let item = pending[id] as? [String: Any], let peers = item["offeredBy"] as? [String: Any],
              peers[offer.deviceID] != nil else { return false }
        var folder = try await object("config/defaults/folder")
        folder["id"] = id; folder["label"] = "Cache folder catalog"
        folder["path"] = catalogDirectory.path; folder["markerName"] = ".stfolder"
        folder["type"] = "sendreceive"; folder["paused"] = false; folder["fsWatcherEnabled"] = true
        folder["fsWatcherDelayS"] = 1
        folder["devices"] = [["deviceID": identity.deviceID], ["deviceID": offer.deviceID]]
        record.catalogConfigured = true
        try persist()
        folders.append(folder); config["folders"] = folders
        try await write("config", method: "PUT", object: config)
        return true
    }

    /// Umbrel's latest replies, verified to come from the paired companion.
    private func umbrelResponse() throws -> FolderCatalog.Response? {
        let file = catalogDirectory.appendingPathComponent("umbrel.json")
        guard FileManager.default.fileExists(atPath: file.path) else { return nil }
        guard FolderSafety.hasNoSymlinkComponents(file),
              try FileManager.default.attributesOfItem(atPath: file.path)[.type] as? FileAttributeType == .typeRegular,
              let size = try file.resourceValues(forKeys: [.fileSizeKey]).fileSize, size <= 262_144 else { throw SetupError.invalidOffer }
        let response = try JSONDecoder().decode(FolderCatalog.Response.self, from: Data(contentsOf: file))
        guard response.version == 1, response.deviceID == offer?.deviceID, response.replies.count <= 256 else { throw SetupError.invalidOffer }
        return response
    }

    private func acceptFolderReplies() async throws -> String? {
        guard let response = try umbrelResponse() else { return nil }
        var problem: String?
        for reply in response.replies {
            guard let request = record.folderRequests?[reply.id], request.token == reply.token, request.name == reply.name else { continue }
            if let error = reply.error {
                problem = "\(request.name): \(String(error.prefix(300)))"
                if record.failedFolderRequests?.contains(request.token) != true {
                    record.failedFolderRequests = record.failedFolderRequests ?? []
                    record.failedFolderRequests?.insert(request.token)
                    try persist()
                }
                continue
            }
            if request.previousName == nil, try await !acceptLocalFolder(request) { continue }
            if request.remove == true {
                // Umbrel has set its copy aside. Forget the folder on this Mac too.
                record.retained.remove(request.id)
                record.folderIdentities?.removeValue(forKey: request.id)
                record.offer = try offer?.removing(request.id)
            }
            record.failedFolderRequests?.remove(request.token)
            if record.folderRequests?[request.id]?.token == request.token { record.folderRequests?.removeValue(forKey: request.id) }
            try persist()
        }
        return problem
    }

    private func acceptLocalFolder(_ request: FolderCatalog.Request) async throws -> Bool {
        guard let offer, let identity else { throw SetupError.notReady }
        let path = try resolvedFolder(.init(id: request.id, name: request.name, bytes: nil), marker: ".stfolder")
        guard try record.folderIdentities?[request.id]?.matches(FolderCatalog.Identity.read(path)) == true else { throw SetupError.unsafeConfiguration }
        try FolderSafety.validate(roots: [path], engineHome: directory)
        try installIgnoreRules(for: [path])
        var config = try await object("config")
        guard var folders = config["folders"] as? [[String: Any]],
              !folders.contains(where: { $0["id"] as? String == request.id }) else { throw SetupError.unsafeConfiguration }
        let pending = try await object("cluster/pending/folders", query: ["device": offer.deviceID])
        guard let item = pending[request.id] as? [String: Any], let peers = item["offeredBy"] as? [String: Any],
              let peer = peers[offer.deviceID] as? [String: Any], peer["label"] as? String == request.name else {
            return false
        }
        var folder = try await object("config/defaults/folder")
        folder["id"] = request.id; folder["label"] = path.lastPathComponent; folder["path"] = path.path
        folder["markerName"] = ".stfolder"; folder["type"] = "sendreceive"; folder["paused"] = false
        folder["fsWatcherEnabled"] = true
        folder["devices"] = [["deviceID": identity.deviceID], ["deviceID": offer.deviceID]]
        folder["minDiskFree"] = ["value": 1, "unit": "%"]
        folder["versioning"] = ["type": "simple", "params": ["keep": "5"]]
        let updated = try offer.replacing(.init(id: request.id, name: path.lastPathComponent, bytes: nil))
        folders.append(folder); config["folders"] = folders
        do {
            try await write("config", method: "PUT", object: config)
            record.offer = updated
            if path.lastPathComponent != request.name {
                record.folderRequests?[request.id] = FolderCatalog.Request(id: request.id, name: path.lastPathComponent, previousName: request.name)
            }
            record.selected.insert(request.id); record.retained.insert(request.id)
            try persist()
        } catch { _ = await stop(); throw error }
        return true
    }
}

struct FolderChangeError: LocalizedError {
    let message: String
    var errorDescription: String? { message }
}
