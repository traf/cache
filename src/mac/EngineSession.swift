import CacheCore
import Foundation

/// Owns Cache's private engine, authorized peer and explicit folder allowlist.
@MainActor
final class EngineSession {
    struct Record: Codable {
        var version = 1
        var deviceID = ""
        var offer: PairingOffer?
        var selected = Set<String>()
        var retained = Set<String>()
        var selectionConfirmed: Bool?
        var catalogLoaded: Bool?
        var folderIdentities: [String: FolderCatalog.Identity]?
        var folderRequests: [String: FolderCatalog.Request]?
        var failedFolderRequests: Set<String>?
        var catalogConfigured: Bool?
        /// The ~/Cache directory folders were synced in. A folder only counts as
        /// removed by the user while this exact directory is still in place.
        var rootIdentity: FolderCatalog.Identity?
        /// Local copies of folders another Mac removed, on their way to the Trash.
        var trashing: [String: FolderCatalog.Identity]?
        /// Folders made on another Mac that the user chose not to sync here.
        var declined: Set<String>?
    }
    private struct Provenance: Decodable { let binarySHA256: String }

    private let process = EngineProcess()
    private var sessionLock: SessionLock?
    let directory: URL
    let home: URL
    private let executable: URL
    private let checksum: String
    private let port: UInt16
    let localRoot: URL
    var record = Record()
    var identity: EngineBootstrap.Identity?
    var admin: EngineAdmin?
    /// When each synced folder was first seen missing, so moves can settle.
    var missingSince: [String: Date] = [:]

    var deviceID: String? { identity?.deviceID }
    var offer: PairingOffer? { record.offer }
    var selected: Set<String> { record.selected }
    var hasChosenFolders: Bool { record.selectionConfirmed ?? !record.retained.isEmpty }
    /// Folders leaving this Mac: removed here and waiting for Umbrel, or removed on
    /// another Mac and waiting for the Trash. Restore and reconcile skip them.
    var removing: Set<String> {
        let requested = record.folderRequests?.values.filter { $0.remove == true }.map(\.id) ?? []
        return Set(requested).union(record.trashing.map { Array($0.keys) } ?? [])
    }
    // Older releases could pair before any folders were offered. An empty saved
    // offer from those releases is not evidence that Umbrel Home is empty.
    var needsFolderRefresh: Bool { offer?.folders.isEmpty == true && record.catalogLoaded != true }
    var isRunning: Bool { process.isRunning }
    var exists: Bool { FileManager.default.fileExists(atPath: directory.appendingPathComponent("session.json").path) }

    convenience init() throws {
        let user = FileManager.default.homeDirectoryForCurrentUser
        guard let resources = Bundle.main.resourceURL else { throw SetupError.notReady }
        let checksum = try JSONDecoder().decode(Provenance.self, from: Data(contentsOf: resources.appendingPathComponent("Engine/provenance.json"))).binarySHA256
        self.init(directory: user.appendingPathComponent("Library/Application Support/Cache/Sync", isDirectory: true),
                  localRoot: user.appendingPathComponent("Cache", isDirectory: true),
                  executable: resources.appendingPathComponent("Engine/syncthing"), checksum: checksum, port: 8386)
    }

    init(directory: URL, localRoot: URL, executable: URL, checksum: String, port: UInt16) {
        self.directory = directory
        self.home = directory.appendingPathComponent("engine", isDirectory: true)
        self.localRoot = localRoot
        self.executable = executable
        self.checksum = checksum
        self.port = port
    }

    func prepare() async throws {
        guard !process.isRunning else { return }
        if exists { try await restore(); return }
        guard FolderSafety.hasNoSymlinkComponents(directory) else { throw SetupError.unsafeConfiguration }
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true, attributes: [.posixPermissions: 0o700])
        if sessionLock == nil { sessionLock = try SessionLock(directory: directory) }
        identity = try await EngineBootstrap.create(executable: executable, sha256: checksum, home: home, port: port)
        record.deviceID = identity!.deviceID
        try persist()
        try await start()
    }

    func restore() async throws {
        guard exists, !process.isRunning else { return }
        if sessionLock == nil { sessionLock = try SessionLock(directory: directory) }
        let file = directory.appendingPathComponent("session.json")
        let attributes = try FileManager.default.attributesOfItem(atPath: file.path)
        guard FolderSafety.hasNoSymlinkComponents(directory),
              attributes[.type] as? FileAttributeType == .typeRegular,
              (attributes[.posixPermissions] as? NSNumber)?.intValue == 0o600 else { throw SetupError.unsafeConfiguration }
        record = try JSONDecoder().decode(Record.self, from: Data(contentsOf: file))
        guard record.version == 1 else { throw SetupError.unsafeConfiguration }
        identity = try EngineBootstrap.identity(at: home, expectedID: record.deviceID)
        if let offer = record.offer {
            record.offer = try PairingOffer.decode(JSONEncoder().encode(offer), for: identity!.deviceID)
            guard record.selected.isSubset(of: Set(offer.folders.map(\.id))), record.selected.isSubset(of: record.retained) else { throw SetupError.unsafeConfiguration }
        } else if !record.selected.isEmpty { throw SetupError.unsafeConfiguration }
        let paths = try auditConfiguration()
        try upgradeFolderIdentities()
        try installIgnoreRules(for: paths)
        try await start()
        // A folder that left ~/Cache is reported by the running session, not a
        // reason to drop back to setup. Every other failure still stops here.
        do { try await reconcileLocalFolders(includeCatalog: false) }
        catch EngineError.missingFolder {} catch is FolderChangeError {}
    }

    private func start() async throws {
        guard let identity else { throw SetupError.notReady }
        admin = try EngineAdmin(port: port, apiKey: identity.apiKey)
        try process.start(executable: executable, expectedSHA256: checksum, home: home, adminPort: port)
        for _ in 0..<50 {
            if !process.isRunning { throw SetupError.engineStopped }
            if let status = try? await object("system/status"), status["myID"] as? String == identity.deviceID { return }
            try await Task.sleep(for: .milliseconds(200))
        }
        await process.stop()
        throw SetupError.notReady
    }

    func readOffer(_ data: Data) throws -> PairingOffer {
        guard let deviceID else { throw SetupError.notReady }
        return try PairingOffer.decode(data, for: deviceID)
    }

    func pair(_ offer: PairingOffer) async throws {
        guard let identity else { throw SetupError.unsafeConfiguration }
        let verified = try PairingOffer.decode(JSONEncoder().encode(offer), for: identity.deviceID)
        if let previous = record.offer, previous.deviceID != verified.deviceID {
            // Cache was reinstalled on Umbrel: a new identity for the same installation, which reused
            // this Mac's folder IDs. Any other Umbrel identity is refused.
            guard let installation = previous.installationID, installation == verified.installationID else { throw SetupError.invalidOffer }
            try await moveToReinstalledUmbrel(from: previous, to: verified)
            return
        }
        if let previous = record.offer {
            // An authenticated refresh may add offers, never swap peers or rename/remove existing roots.
            guard previous.deviceID == verified.deviceID,
                  previous.folders.allSatisfy({ old in verified.folders.contains { $0.id == old.id && $0.name == old.name } }) else {
                throw SetupError.invalidOffer
            }
            record.offer = verified
            record.catalogLoaded = true
            try persist()
            return
        }
        var device = try await object("config/defaults/device")
        device["deviceID"] = verified.deviceID
        device["name"] = verified.deviceName
        device["addresses"] = ["dynamic"]
        device["introducer"] = false
        device["autoAcceptFolders"] = false
        do {
            try await write("config/devices", method: "POST", object: device)
            record.offer = verified
            record.catalogLoaded = true
            try persist()
        }
        catch { await process.stop(); throw error }
    }

    /// Point every folder at Umbrel's new identity after Cache was reinstalled there.
    ///
    /// Folder IDs, indexes, markers, selections and versions stay, so nothing is downloaded again and
    /// nothing is merged as new. A folder Umbrel no longer has stops syncing here and keeps its files.
    private func moveToReinstalledUmbrel(from previous: PairingOffer, to verified: PairingOffer) async throws {
        var config = try await object("config")
        guard var folders = config["folders"] as? [[String: Any]], var devices = config["devices"] as? [[String: Any]] else {
            throw SetupError.unsafeConfiguration
        }
        let kept = Set(verified.folders.map(\.id))
        var device = try await object("config/defaults/device")
        device["deviceID"] = verified.deviceID
        device["name"] = verified.deviceName
        device["addresses"] = ["dynamic"]
        device["introducer"] = false
        device["autoAcceptFolders"] = false
        devices.removeAll { $0["deviceID"] as? String == previous.deviceID }
        devices.append(device)
        folders = folders.compactMap { folder in
            guard let id = folder["id"] as? String, id == previous.catalogID || kept.contains(id) else { return nil }
            var folder = folder
            folder["devices"] = (folder["devices"] as? [[String: Any]] ?? []).map {
                $0["deviceID"] as? String == previous.deviceID ? ["deviceID": verified.deviceID] : $0
            }
            return folder
        }
        config["folders"] = folders
        config["devices"] = devices
        var next = verified
        if next.catalogID == nil { next.catalogID = previous.catalogID }
        let dropped = record.retained.subtracting(kept)
        do {
            try await write("config", method: "PUT", object: config)
            record.offer = next
            record.catalogLoaded = true
            record.selected.formIntersection(kept)
            record.retained.formIntersection(kept)
            for id in dropped {
                record.folderIdentities?.removeValue(forKey: id)
                record.folderRequests?.removeValue(forKey: id)
            }
            try persist()
        }
        catch { await process.stop(); throw error }
    }

    func coordinator() throws -> SyncCoordinator {
        guard let offer, let identity else { throw SetupError.notReady }
        let mappings = offer.folders.filter { selected.contains($0.id) }.map {
            FolderMapping(id: $0.id, name: $0.name, localURL: localRoot.appendingPathComponent($0.name, isDirectory: true))
        }
        return SyncCoordinator(engine: try SyncthingAdapter(baseURL: URL(string: "http://127.0.0.1:\(port)")!,
                               apiKey: identity.apiKey, peerID: offer.deviceID, peerName: offer.deviceName, mappings: mappings))
    }

    func refreshCatalog() async throws {
        guard let admin, let peerID = offer?.deviceID else { return }
        let pending = try await admin.request("cluster/pending/folders", query: ["device": peerID])
        var sizes: [String: Int64] = [:]
        for id in selected {
            // Unselected folders have no local index. Keep their last known size;
            // never accept a folder just to find out how large it is.
            if let status = try? await object("db/status", query: ["folder": id]),
               status["state"] as? String == "idle", status["pullErrors"] as? Int == 0,
               let bytes = status["globalBytes"] as? Int64 {
                sizes[id] = bytes
            }
        }
        try Task.checkCancellation()
        guard let current = offer, current.deviceID == peerID else { return }
        let updated = try current.refreshing(pending: pending, sizes: sizes)
        if updated != current {
            record.offer = updated
            do { try persist() }
            catch { record.offer = current; throw error }
        }
        try await reconcileLocalFolders()
        try await adoptFoldersFromOtherMacs()
    }

    /// Folders created in ~/Cache on another Mac sync here too, like Dropbox, unless
    /// the user turned one off here. Umbrel-only folders still wait for the picker.
    /// A name already taken in ~/Cache is left for the picker; nothing is merged.
    private func adoptFoldersFromOtherMacs() async throws {
        guard hasChosenFolders, let offer else { return }
        let incoming = offer.folders.filter { folder in
            folder.id.contains("-local-") && !record.selected.contains(folder.id) && !record.retained.contains(folder.id)
                && record.declined?.contains(folder.id) != true && record.folderRequests?[folder.id] == nil
                && (try? FileManager.default.attributesOfItem(atPath: localRoot.appendingPathComponent(folder.name).path)) == nil
        }
        guard !incoming.isEmpty else { return }
        try await apply(record.selected.union(incoming.map(\.id)))
    }

    func apply(_ selection: Set<String>) async throws {
        guard let offer, let identity, selection.isSubset(of: Set(offer.folders.map(\.id))) else { throw SetupError.invalidOffer }
        let additions = selection.subtracting(record.selected)
        let folders = offer.folders.filter { selection.contains($0.id) }
        let paths = folders.map { localRoot.appendingPathComponent($0.name, isDirectory: true) }
        try FolderSafety.validate(roots: paths, engineHome: directory)
        guard FolderSafety.hasNoSymlinkComponents(localRoot) else { throw FolderSafety.Violation.invalidRoot }
        var config = try await object("config")
        guard let current = config["folders"] as? [[String: Any]] else { throw SetupError.unsafeConfiguration }
        let configured = Set(current.filter { $0["id"] as? String != offer.catalogID }.compactMap { $0["id"] as? String })
        let active = Set(current.filter { $0["paused"] as? Bool != true && $0["id"] as? String != offer.catalogID }.compactMap { $0["id"] as? String })
        guard configured.isSubset(of: record.retained), active == record.selected else { throw SetupError.unsafeConfiguration }
        let pending = try await object("cluster/pending/folders", query: ["device": offer.deviceID])
        // Unknown sizes must not block the picker while Umbrel hashes its catalog.
        // Check known bytes plus working space; Syncthing also enforces its free-space floor.
        var requestedBytes: Int64 = 0
        for folder in folders where additions.contains(folder.id) {
            if !configured.contains(folder.id) {
                guard let pendingFolder = pending[folder.id] as? [String: Any],
                      let offeredBy = pendingFolder["offeredBy"] as? [String: Any], offeredBy[offer.deviceID] != nil else { throw SetupError.folderUnavailable }
            }
            let (total, overflow) = requestedBytes.addingReportingOverflow(folder.bytes ?? 0)
            guard !overflow else { throw FolderSafety.Violation.insufficientSpace }
            requestedBytes = total
            let path = localRoot.appendingPathComponent(folder.name, isDirectory: true)
            guard FolderSafety.hasNoSymlinkComponents(path) else { throw FolderSafety.Violation.invalidRoot }
            if record.retained.contains(folder.id) {
                let marker = current.first { $0["id"] as? String == folder.id }?["markerName"] as? String ?? ".cache-source-" + folder.id
                try verifyMarker(at: path, id: folder.id, name: marker)
            }
            if FileManager.default.fileExists(atPath: path.path) {
                let contents = try FileManager.default.contentsOfDirectory(atPath: path.path)
                // An ignore file is setup configuration, not a populated destination.
                if contents.contains(where: { $0 != ".stignore" }) && !record.retained.contains(folder.id) {
                    throw SetupError.occupiedFolder(folder.name)
                }
            }
        }
        if !additions.isEmpty {
            let volume = FileManager.default.fileExists(atPath: localRoot.path) ? localRoot : localRoot.deletingLastPathComponent()
            let available = try volume.resourceValues(forKeys: [.volumeAvailableCapacityForImportantUsageKey]).volumeAvailableCapacityForImportantUsage
            try FolderSafety.preflight(remoteBytes: requestedBytes, availableBytes: available, bothPopulated: false, mergeConfirmed: false)
        }
        // Pause deselected folders through Syncthing; keep its index and marker so
        // selecting them again never needs marker repair or a new folder identity.
        try FileManager.default.createDirectory(at: localRoot, withIntermediateDirectories: true)
        var next = current.map { value -> [String: Any] in
            var value = value
            if value["id"] as? String == offer.catalogID { return value }
            value["paused"] = !selection.contains(value["id"] as? String ?? "")
            return value
        }
        for folder in folders where !configured.contains(folder.id) {
            let path = localRoot.appendingPathComponent(folder.name, isDirectory: true)
            try FileManager.default.createDirectory(at: path, withIntermediateDirectories: true)
            var value = try await object("config/defaults/folder")
            value["id"] = folder.id
            value["label"] = folder.name
            value["path"] = path.path
            // Existing private installs keep their verified legacy marker. New
            // folders use Syncthing's standard marker and creation behavior.
            value["markerName"] = record.retained.contains(folder.id) ? ".cache-source-" + folder.id : ".stfolder"
            value["type"] = "sendreceive"
            value["paused"] = false
            value["devices"] = [["deviceID": identity.deviceID], ["deviceID": offer.deviceID]]
            value["fsWatcherEnabled"] = true
            value["minDiskFree"] = ["value": 1, "unit": "%"]
            value["versioning"] = ["type": "simple", "params": ["keep": "5"]]
            // Keep every conflict copy; Syncthing deletes those beyond 10 by default.
            value["maxConflicts"] = -1
            next.append(value)
        }
        try installIgnoreRules(for: next.filter { $0["id"] as? String != offer.catalogID }.compactMap { $0["path"] as? String }.map { URL(fileURLWithPath: $0, isDirectory: true) })
        config["folders"] = next
        do {
            try await write("config", method: "PUT", object: config)
            record.declined = (record.declined ?? []).union(record.selected.subtracting(selection)).subtracting(selection)
            record.selected = selection
            record.retained.formUnion(selection)
            record.selectionConfirmed = true
            if record.rootIdentity == nil { record.rootIdentity = try FolderCatalog.Identity.read(localRoot) }
            for folder in folders {
                record.folderIdentities = record.folderIdentities ?? [:]
                record.folderIdentities?[folder.id] = try FolderCatalog.Identity.read(localRoot.appendingPathComponent(folder.name))
            }
            try persist()
        }
        catch { await process.stop(); throw error }
    }

    func stop() async -> Bool {
        await process.stop()
        if !process.isRunning { sessionLock = nil }
        return !process.isRunning
    }

    // UI access only: Syncthing lists and restores its own versions. Include
    // retained folders without accepting new offers or changing sync selection.
    func recoveryFolders() async throws -> [RecoveryFolder] {
        guard isRunning, let admin, let offer else { throw SetupError.notReady }
        let data = try await admin.request("config/folders")
        guard let config = try JSONSerialization.jsonObject(with: data) as? [[String: Any]] else { throw EngineError.invalidResponse }
        return try config.filter { $0["id"] as? String != offer.catalogID }.map { value in
            guard let id = value["id"] as? String, record.retained.contains(id),
                  let folder = offer.folders.first(where: { $0.id == id }),
                  value["path"] as? String == localRoot.appendingPathComponent(folder.name).path else { throw SetupError.unsafeConfiguration }
            let type = (value["versioning"] as? [String: Any])?["type"] as? String ?? ""
            return RecoveryFolder(id: id, name: folder.name, versioning: !type.isEmpty, paused: value["paused"] as? Bool ?? false)
        }.sorted { $0.name.localizedStandardCompare($1.name) == .orderedAscending }
    }

    func recoveryVersions(folder: String) async throws -> [SavedFile] {
        guard let current = try await recoveryFolders().first(where: { $0.id == folder }), let admin else { throw RecoveryError.unavailable }
        guard !current.paused else { throw RecoveryError.paused }
        guard current.versioning else { return [] }
        let data = try await admin.request("folder/versions", query: ["folder": folder])
        return try JSONDecoder().decode([String: [SavedVersion]].self, from: data).compactMap { path, versions in
            versions.isEmpty ? nil : SavedFile(folderID: current.id, folderName: current.name, path: path, versions: versions.sorted { $0.date > $1.date })
        }.sorted { $0.versions[0].date > $1.versions[0].date }
    }

    func restoreVersion(folder: String, path: String, version: String) async throws {
        guard !path.contains("\\"), !path.contains("\0"),
              path.split(separator: "/", omittingEmptySubsequences: false).allSatisfy({ !$0.isEmpty && $0 != "." && $0 != ".." }) else { throw RecoveryError.unavailable }
        let files = try await recoveryVersions(folder: folder)
        guard files.contains(where: { $0.path == path && $0.versions.contains(where: { $0.versionTime == version }) }), let admin else { throw RecoveryError.expired }
        let body = try JSONEncoder().encode([path: version])
        let data: Data
        do {
            data = try await admin.request("folder/versions", method: "POST", body: body, query: ["folder": folder], timeout: 60)
        } catch { throw RecoveryError.unconfirmed }
        guard let errors = try? JSONDecoder().decode([String: String].self, from: data) else { throw RecoveryError.unconfirmed }
        guard errors.isEmpty else { throw RecoveryError.failed }
    }

    func installIgnoreRules(for paths: [URL]) throws {
        guard !paths.isEmpty else { return }
        guard let file = Bundle.module.url(forResource: "cacheignore", withExtension: nil) else { throw SetupError.unsafeConfiguration }
        try IgnoreRules.install(defaults: String(contentsOf: file, encoding: .utf8), root: localRoot, folders: paths)
    }

    private func auditConfiguration() throws -> [URL] {
        let document = try XMLDocument(contentsOf: home.appendingPathComponent("config.xml"), options: [.nodeLoadExternalEntitiesNever])
        guard document.dtd == nil, let root = document.rootElement(), let ownID = identity?.deviceID else { throw SetupError.unsafeConfiguration }
        let allowedIDs = Set([ownID] + (offer.map { [$0.deviceID] } ?? []))
        let devices = root.elements(forName: "device")
        guard Set(devices.compactMap { $0.attribute(forName: "id")?.stringValue }) == allowedIDs,
              devices.allSatisfy({ $0.attribute(forName: "introducer")?.stringValue != "true" && $0.elements(forName: "autoAcceptFolders").first?.stringValue != "true" }) else { throw SetupError.unsafeConfiguration }
        let allFolders = root.elements(forName: "folder")
        if let catalog = allFolders.first(where: { $0.attribute(forName: "id")?.stringValue == offer?.catalogID }) {
            guard record.catalogConfigured == true,
                  catalog.attribute(forName: "path")?.stringValue == catalogDirectory.path,
                  catalog.attribute(forName: "type")?.stringValue == "sendreceive",
                  catalog.elements(forName: "markerName").first?.stringValue == ".stfolder",
                  Set(catalog.elements(forName: "device").compactMap { $0.attribute(forName: "id")?.stringValue }) == allowedIDs,
                  FolderSafety.hasNoSymlinkComponents(catalogDirectory) else { throw SetupError.unsafeConfiguration }
        }
        let folders = allFolders.filter { $0.attribute(forName: "id")?.stringValue != offer?.catalogID }
        let configured = Set(folders.compactMap { $0.attribute(forName: "id")?.stringValue })
        let active = Set(folders.filter { $0.elements(forName: "paused").first?.stringValue != "true" }.compactMap { $0.attribute(forName: "id")?.stringValue })
        guard configured.isSubset(of: record.retained), active.subtracting(removing) == selected else { throw SetupError.unsafeConfiguration }
        var paths: [URL] = []
        for folder in folders {
            guard let id = folder.attribute(forName: "id")?.stringValue, let metadata = offer?.folders.first(where: { $0.id == id }),
                  folder.attribute(forName: "path")?.stringValue == localRoot.appendingPathComponent(metadata.name).path,
                  folder.attribute(forName: "type")?.stringValue == "sendreceive",
                  let marker = folder.elements(forName: "markerName").first?.stringValue,
                  Set(folder.elements(forName: "device").compactMap { $0.attribute(forName: "id")?.stringValue }) == allowedIDs else { throw SetupError.unsafeConfiguration }
            if removing.contains(id) { continue }
            let path: URL
            // Syncthing never syncs a folder without its marker. Start the rest;
            // reconcileLocalFolders decides whether this one left Cache.
            do { path = try resolvedFolder(metadata, marker: marker) } catch EngineError.missingFolder { continue }
            try verifyMarker(at: path, id: id, name: marker)
            paths.append(path)
        }
        try FolderSafety.validate(roots: paths, engineHome: directory)
        for path in paths where !FolderSafety.hasNoSymlinkComponents(path) { throw FolderSafety.Violation.invalidRoot }
        return paths
    }

    func verifyMarker(at path: URL, id: String, name: String) throws {
        guard name == ".stfolder" || name == ".cache-source-" + id else { throw SetupError.unsafeConfiguration }
        let marker = path.appendingPathComponent(name)
        guard FolderSafety.hasNoSymlinkComponents(marker), FileManager.default.fileExists(atPath: marker.path) else { throw SetupError.unsafeConfiguration }
        if name != ".stfolder", try String(contentsOf: marker, encoding: .utf8) != id { throw SetupError.unsafeConfiguration }
    }

    private func upgradeFolderIdentities() throws {
        let legacy = (record.folderIdentities ?? [:]).filter { $0.value.volumeUUID == nil }
        guard !legacy.isEmpty else { return }
        var upgraded = record.folderIdentities ?? [:]
        for (id, anchor) in legacy {
            let metadata = offer?.folders.first { $0.id == id }
                ?? record.folderRequests?[id].map { PairingOffer.Folder(id: id, name: $0.name, bytes: nil) }
            guard let metadata else { throw SetupError.unsafeConfiguration }
            let path = try FolderCatalog.resolve(metadata, anchor: anchor, in: localRoot, marker: ".stfolder")
            upgraded[id] = try FolderCatalog.Identity.read(path)
        }
        let previous = record.folderIdentities
        record.folderIdentities = upgraded
        do { try persist(preservingOriginal: true) }
        catch { record.folderIdentities = previous; throw error }
    }

    func persist(preservingOriginal: Bool = false) throws {
        let file = directory.appendingPathComponent("session.json")
        if preservingOriginal {
            let recovery = directory.appendingPathComponent("recovery", isDirectory: true)
            guard FolderSafety.hasNoSymlinkComponents(file), FolderSafety.hasNoSymlinkComponents(recovery) else { throw SetupError.unsafeConfiguration }
            try FileManager.default.createDirectory(at: recovery, withIntermediateDirectories: false, attributes: [.posixPermissions: 0o700])
            let saved = recovery.appendingPathComponent("folder-identities-\(UUID().uuidString.lowercased()).json")
            try Data(contentsOf: file).write(to: saved, options: [.withoutOverwriting])
            try FileManager.default.setAttributes([.posixPermissions: 0o600], ofItemAtPath: saved.path)
        }
        try JSONEncoder().encode(record).write(to: file, options: .atomic)
        try FileManager.default.setAttributes([.posixPermissions: 0o600], ofItemAtPath: file.path)
    }

    func object(_ endpoint: String, query: [String: String] = [:]) async throws -> [String: Any] {
        guard let admin else { throw SetupError.notReady }
        let data = try await admin.request(endpoint, query: query)
        guard let object = try JSONSerialization.jsonObject(with: data) as? [String: Any] else { throw EngineError.invalidResponse }
        return object
    }

    func write(_ endpoint: String, method: String, object: [String: Any]) async throws {
        guard let admin else { throw SetupError.notReady }
        let data = try JSONSerialization.data(withJSONObject: object)
        _ = try await admin.request(endpoint, method: method, body: data)
    }
}
