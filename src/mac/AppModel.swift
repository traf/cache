import AppKit
import CacheCore
import Observation
import ServiceManagement

/// The UI consumes actual session state, never engine JSON or sample transfers.
@MainActor @Observable
final class AppModel {
    let installation: AppInstallation
    let updates = AppUpdater()
    private(set) var updatesRequest = 0
    @ObservationIgnored var presentUpdates: () -> Void = {}
    @ObservationIgnored private let makeSession: () throws -> EngineSession
    private(set) var coordinator: SyncCoordinator?
    private(set) var catalog: [AvailableFolder] = []
    private(set) var selectedFolders: Set<String> = []
    private(set) var hasChosenFolders = false
    private(set) var needsFolderRefresh = false
    private(set) var changingSelection = false
    private(set) var changingPause = false
    private(set) var restoringFile = false
    private(set) var loginStatus = SMAppService.mainApp.status
    private(set) var changingLogin = false
    var actionError: String?
    private(set) var deviceID: String?
    private(set) var changingSetup = false
    private(set) var browserPairing: BrowserPairing?
    private(set) var setupRequest = 0
    private(set) var foldersRequest = 0
    @ObservationIgnored private var refreshingFolders = false
    @ObservationIgnored private var refreshingCatalog = false
    @ObservationIgnored private var browserPairingURL: URL?
    @ObservationIgnored private(set) var umbrelHost = AppIdentity.host()
    @ObservationIgnored private var session: EngineSession?
    @ObservationIgnored private var stopping = false
    @ObservationIgnored private var folderMonitor: Task<Void, Never>?
    private(set) var folderError: String?
    private(set) var pendingFolderChanges = false
    private(set) var supportsLocalFolders = false

    @ObservationIgnored private var updateSelection: ((Set<String>) async throws -> Void)?

    init(installation: AppInstallation = .current, makeSession: @escaping () throws -> EngineSession = { try EngineSession() }) {
        self.installation = installation
        self.makeSession = makeSession
        updates.mayUpdate = { [weak self] in
            guard let self else { return false }
            return !self.changingSetup && !self.changingSelection && !self.restoringFile && !self.stopping
        }
        updates.driver.present = { [weak self] in
            self?.updatesRequest += 1
            self?.presentUpdates()
        }
        updates.start(installation: installation)
    }

    var localRoot: URL { FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Cache", isDirectory: true) }
    var isConfigured: Bool { coordinator != nil }
    var deviceName: String { coordinator?.snapshot?.deviceName ?? "Your Umbrel" }
    var phase: SyncPhase {
        guard let coordinator else { return .checking }
        guard coordinator.error == nil, folderError == nil else { return .needsAttention }
        guard coordinator.phase != .checking else { return .checking }
        let value = coordinator.snapshot?.phase() ?? .checking
        return value == .upToDate && pendingFolderChanges ? .syncing : value
    }
    var folders: [FolderSnapshot] {
        guard let coordinator else { return [] }
        let current = phase
        let snapshots = Dictionary(uniqueKeysWithValues: (coordinator.snapshot?.folders ?? []).map { ($0.id, $0) })
        // Folder identity comes from saved selection; status can arrive later.
        // Rebinding the engine must not empty the list or disable Finder access.
        return catalog.filter { selectedFolders.contains($0.id) }.map { folder in
            var value = snapshots[folder.id] ?? FolderSnapshot(id: folder.id, name: folder.name,
                localURL: localRoot.appendingPathComponent(folder.name, isDirectory: true), phase: .checking)
            if coordinator.error != nil || current == .checking {
                value.phase = .checking
                value.progress = nil
            } else if value.phase == .upToDate, current != .offline, current != .paused,
                      coordinator.recentlySyncingFolders.contains(value.id) {
                value.phase = .syncing
            }
            return value
        }
    }
    var issues: [SyncIssue] {
        let names = Dictionary(folders.map { ($0.id, $0.name) }, uniquingKeysWith: { first, _ in first })
        // Dropbox-style notice: deletions sync everywhere, and Umbrel can undo them in one step.
        let deleted = (coordinator?.massDeletions ?? [:]).sorted { $0.key < $1.key }.map { id, count in
            SyncIssue(id: "deleted-" + id, title: "\(count.formatted()) files deleted from \(names[id] ?? "a folder")",
                      detail: "The deletions synced to Umbrel and your other Macs. Umbrel keeps deleted files for 30 days.",
                      action: "If you didn’t mean to, open Cache on Umbrel, choose Recover files and restore files deleted in the last day.")
        }
        return folders.flatMap(\.issues) + deleted + (folderError.map {
            [SyncIssue(id: "folder-catalog", title: "Folder change needs attention", detail: $0,
                       action: "Open Cache on Umbrel to check the folder connection.")]
        } ?? [])
    }
    var paused: Bool { coordinator?.snapshot?.paused ?? false }
    var statusPhase: SyncPhase {
        let current = phase
        // Brief activity remains visible, but never masks an offline, paused or error state.
        return current == .upToDate && coordinator?.recentlySyncing == true ? .syncing : current
    }
    var statusTitle: String {
        if installation.required { return "Install Cache" }
        if statusPhase == .needsAttention { return statusPhase.shortTitle }
        if !isConfigured { return "Set up Cache" }
        if selectedFolders.isEmpty { return hasChosenFolders ? (pendingFolderChanges ? "Syncing" : "Add folders to Cache") : "Choose folders" }
        return statusPhase.shortTitle
    }
    var lastSuccessfulSync: Date? { coordinator?.lastSuccessfulSync }
    var canChooseFolders: Bool { updateSelection != nil }
    var launchAtLogin: Bool { loginStatus == .enabled || loginStatus == .requiresApproval }

    func restoreSession() async {
        guard !installation.required, session == nil, !changingSetup else { return }
        guard canOpenSession() else { return }
        changingSetup = true
        defer { changingSetup = false }
        do {
            let session = try makeSession()
            self.session = session
            guard session.exists else { return }
            try await session.restore()
            deviceID = session.deviceID
            if session.offer != nil { try bindSession() }
        } catch { actionError = error.localizedDescription }
    }

    func beginSetup() async {
        guard !installation.required, !changingSetup else { return }
        guard canOpenSession() else { return }
        changingSetup = true
        defer { changingSetup = false }
        do {
            if session == nil { session = try makeSession() }
            try await session?.prepare()
            deviceID = session?.deviceID
        } catch { actionError = error.localizedDescription }
    }

    private func canOpenSession() -> Bool {
        guard !AppIdentity.anotherCopyIsRunning() else {
            actionError = "Another copy of Cache is open. Quit it, then reopen this copy. Your files and setup remain in place."
            return false
        }
        return true
    }

    func connectInBrowser(host: String? = nil, managingFolders: Bool = false) async {
        let host = host ?? umbrelHost
        guard !installation.required, !changingSetup, !managingFolders || isConfigured else { return }
        if let request = browserPairing, request.expires > .now,
           refreshingFolders == managingFolders, host == umbrelHost, let url = browserPairingURL {
            if !NSWorkspace.shared.open(url) { actionError = "Could not open Umbrel. Try again." }
            return
        }
        await beginSetup()
        guard let deviceID else { return }
        do {
            let request = BrowserPairing(deviceID: deviceID)
            let url = try request.browserURL(host: host, name: Host.current().localizedName ?? "My Mac", managingFolders: managingFolders,
                                             remembering: session?.offer)
            browserPairing = request
            browserPairingURL = url
            refreshingFolders = managingFolders
            umbrelHost = host
            guard NSWorkspace.shared.open(url) else { throw SetupError.notReady }
        } catch { cancelBrowserPairing(); actionError = error.localizedDescription }
    }

    func selectUmbrel(host: String) {
        guard !installation.required, !isConfigured, !changingSetup else { return }
        if host != umbrelHost { cancelBrowserPairing() }
        umbrelHost = host
        setupRequest += 1
    }

    func receivePairing(_ url: URL) {
        guard !installation.required, browserPairing != nil, !changingSetup else { return }
        do {
            guard let offer = try browserPairing?.redeem(url) else { throw SetupError.notReady }
            // Clear before starting async work so repeated callbacks cannot pair twice.
            cancelBrowserPairing()
            Task { _ = await confirmPairing(offer) }
        } catch {
            actionError = "This approval is invalid or expired. Open Cache on Umbrel and try again."
        }
    }

    func cancelBrowserPairing() { browserPairing = nil; browserPairingURL = nil; refreshingFolders = false }

    func confirmPairing(_ offer: PairingOffer) async -> Bool {
        guard let session, !changingSetup else { return false }
        changingSetup = true
        defer { changingSetup = false }
        do {
            try await session.pair(offer)
            try bindSession()
            UserDefaults.standard.set(umbrelHost, forKey: "umbrelHost")
            foldersRequest += 1
            return true
        } catch { actionError = error.localizedDescription; return false }
    }

    private func bindSession() throws {
        guard let session, let offer = session.offer else { throw SetupError.notReady }
        if folderMonitor == nil {
            folderMonitor = Task { [weak self] in
                var observed: [FolderCatalog.ChangeStamp?] = []
                var nextRefresh = ContinuousClock.now
                while !Task.isCancelled {
                    if let session = self?.session {
                        let stamps = [session.localRoot, session.catalogDirectory.appendingPathComponent("umbrel.json")]
                            .map { FolderCatalog.changeStamp(at: $0) }
                        if stamps != observed || self?.pendingFolderChanges == true || ContinuousClock.now >= nextRefresh {
                            await self?.refreshCatalog()
                            observed = stamps
                            nextRefresh = .now.advanced(by: .seconds(5))
                        }
                    }
                    do { try await Task.sleep(for: .seconds(1)) } catch { return }
                }
            }
        }
        pendingFolderChanges = !(session.record.folderRequests ?? [:]).isEmpty
        supportsLocalFolders = session.offer?.catalogID != nil
        hasChosenFolders = session.hasChosenFolders
        needsFolderRefresh = session.needsFolderRefresh
        attach(coordinator: try session.coordinator(), folders: offer.folders.map {
            AvailableFolder(id: $0.id, name: $0.name, bytes: $0.bytes)
        }, selection: session.selected, updateSelection: { [weak self] selection in
            self?.coordinator?.stopMonitoring()
            do {
                try await session.apply(selection)
                try self?.bindSession()
            } catch {
                self?.coordinator?.start()
                throw error
            }
        })
    }

    /// Called only after pairing and storage grants have been confirmed.
    func attach(coordinator: SyncCoordinator, folders: [AvailableFolder], selection: Set<String>,
                updateSelection: @escaping (Set<String>) async throws -> Void) {
        self.coordinator?.stopMonitoring()
        self.coordinator = coordinator
        self.catalog = folders
        self.selectedFolders = selection
        self.updateSelection = updateSelection
        coordinator.start()
    }

    func applySelection(_ selection: Set<String>) async -> Bool {
        guard let updateSelection, !changingSelection, selection.isSubset(of: Set(catalog.map(\.id))) else { return false }
        changingSelection = true
        defer { changingSelection = false }
        while refreshingCatalog { try? await Task.sleep(for: .milliseconds(50)) }
        do {
            try await updateSelection(selection)
            selectedFolders = selection
            await coordinator?.refresh()
            return true
        } catch {
            actionError = error.localizedDescription
            return false
        }
    }

    func togglePause() async {
        guard let coordinator, !changingPause else { return }
        changingPause = true
        defer { changingPause = false }
        await coordinator.setPaused(!paused)
        if let error = coordinator.error { actionError = error }
    }

    func refresh() async {
        loginStatus = SMAppService.mainApp.status
        await coordinator?.refresh()
    }

    func refreshCatalog() async {
        guard let session, !stopping, !refreshingCatalog, !changingSelection, !changingSetup else { return }
        refreshingCatalog = true
        defer {
            pendingFolderChanges = !(session.record.folderRequests ?? [:]).isEmpty
            supportsLocalFolders = session.offer?.catalogID != nil
            refreshingCatalog = false
        }
        let oldFolders = catalog.map { ($0.id, $0.name) }
        do {
            try await session.refreshCatalog()
            folderError = session.offer?.catalogID == nil && !(session.record.folderRequests ?? [:]).isEmpty
                ? "Update Cache on Umbrel to finish syncing folder names. Your files remain in place." : nil
        } catch is CancellationError {
        } catch {
            folderError = error.localizedDescription
        }
        catalog = session.offer?.folders.map { AvailableFolder(id: $0.id, name: $0.name, bytes: $0.bytes) } ?? catalog
        if !oldFolders.elementsEqual(catalog.map { ($0.id, $0.name) }, by: { $0 == $1 }) || selectedFolders != session.selected {
            do { try bindSession() } catch { folderError = error.localizedDescription }
        }
    }

    func setLaunchAtLogin(_ enabled: Bool) async {
        guard !installation.required, !changingLogin else { return }
        changingLogin = true
        defer { changingLogin = false; loginStatus = SMAppService.mainApp.status }
        do {
            if enabled { try SMAppService.mainApp.register() }
            else { try await SMAppService.mainApp.unregister() }
        } catch {
            actionError = "macOS couldn’t update launch at login. Check System Settings → General → Login Items. Your sync settings haven’t changed."
        }
    }

    func openUmbrel(_ page: UmbrelPage) {
        guard let url = page.url(host: umbrelHost), NSWorkspace.shared.open(url) else {
            actionError = "Couldn’t open Umbrel. Open Cache from your Umbrel dashboard."
            return
        }
    }

    func recoveryFolders() async throws -> [RecoveryFolder] {
        guard let session else { throw SetupError.notReady }
        return try await session.recoveryFolders()
    }

    func recoveryVersions(folder: String) async throws -> [SavedFile] {
        guard let session else { throw SetupError.notReady }
        return try await session.recoveryVersions(folder: folder)
    }

    func restoreVersion(folder: String, path: String, version: String) async throws {
        guard let session, !restoringFile else { throw SetupError.notReady }
        restoringFile = true
        defer { restoringFile = false }
        try await session.restoreVersion(folder: folder, path: path, version: version)
    }

    func openFolder(_ url: URL? = nil) {
        guard isConfigured else { return }
        let target = url ?? localRoot
        var isDirectory: ObjCBool = false
        guard FileManager.default.fileExists(atPath: target.path, isDirectory: &isDirectory), isDirectory.boolValue else {
            actionError = "This local folder isn’t available. Check the folder’s location or reconnect its drive, then try again. Cache hasn’t removed any files."
            return
        }
        // Ask Finder to come forward so the folder shows even over a full-screen app.
        // Cache's panel then hides as the app deactivates.
        let failure = "Finder couldn’t open this folder. Try opening it directly in Finder. Cache hasn’t changed its files."
        guard let finder = NSWorkspace.shared.urlForApplication(withBundleIdentifier: "com.apple.finder") else {
            actionError = failure
            return
        }
        let configuration = NSWorkspace.OpenConfiguration()
        configuration.activates = true
        NSWorkspace.shared.open([target], withApplicationAt: finder, configuration: configuration) { [weak self] _, error in
            guard error != nil else { return }
            Task { @MainActor in self?.actionError = failure }
        }
    }

    func stopMonitoring() { folderMonitor?.cancel(); folderMonitor = nil; coordinator?.stopMonitoring() }

    func stop() async -> Bool {
        guard !restoringFile else {
            actionError = "Wait for the file restoration to finish before quitting."
            return false
        }
        guard !changingSetup, !changingSelection else {
            actionError = "Cache is saving your setup. Wait for that to finish, then quit again."
            return false
        }
        stopping = true
        folderMonitor?.cancel(); folderMonitor = nil
        while refreshingCatalog { try? await Task.sleep(for: .milliseconds(50)) }
        coordinator?.stopMonitoring()
        if let session, !(await session.stop()) {
            stopping = false
            actionError = SetupError.failedToStop.localizedDescription
            return false
        }
        return true
    }
}

struct AvailableFolder: Identifiable {
    let id: String
    let name: String
    let bytes: Int64?

    var size: String {
        bytes.map { ByteCountFormatter.string(fromByteCount: $0, countStyle: .file) } ?? "Size unavailable"
    }
}
