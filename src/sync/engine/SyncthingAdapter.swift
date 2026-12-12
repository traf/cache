import Foundation

public actor SyncthingAdapter: EngineClient {
    private let admin: EngineAdmin
    private let peerID: String
    private let peerName: String
    private let mappings: [FolderMapping]
    private var previous: (date: Date, incoming: Int64, outgoing: Int64)?
    private var conflicts: [String: (sequence: Int64?, scanned: Date, issues: [SyncIssue])] = [:]

    public init(baseURL: URL, apiKey: String, peerID: String, peerName: String,
                mappings: [FolderMapping], transport: any HTTPTransport = LocalHTTPTransport()) throws {
        self.admin = try EngineAdmin(baseURL: baseURL, apiKey: apiKey, transport: transport)
        self.peerID = peerID; self.peerName = peerName; self.mappings = mappings
    }

    public func snapshot() async throws -> SyncSnapshot {
        let connections: Connections = try await get("system/connections")
        let configuration: [ConfiguredFolder] = try await get("config/folders")
        let peer = connections.connections[peerID]
        let connection = peer.map { ConnectionKind(connected: $0.connected, type: $0.type) } ?? .unknown
        var folders: [FolderSnapshot] = []
        for mapping in mappings {
            guard let configured = configuration.first(where: { $0.id == mapping.id }),
                  URL(fileURLWithPath: configured.path).resolvingSymlinksInPath().standardizedFileURL == mapping.localURL.resolvingSymlinksInPath().standardizedFileURL,
                  configured.devices.contains(where: { $0.deviceID == peerID }) else { throw EngineError.missingFolder(mapping.name) }
            if configured.paused {
                folders.append(FolderSnapshot(id: mapping.id, name: mapping.name, localURL: mapping.localURL, phase: .paused))
                continue
            }
            let local: FolderStatus = try await get("db/status", query: ["folder": mapping.id])
            let remote: Completion = try await get("db/completion", query: ["folder": mapping.id, "device": peerID])
            var issues: [SyncIssue] = []
            if local.pullErrors > 0 || local.state == "error" {
                issues.append(SyncIssue(id: "engine-\(mapping.id)", title: "Some files could not sync",
                                        detail: local.error?.isEmpty == false ? "\(mapping.name): \(local.error!)" : "\(mapping.name) has pending changes. Its current files remain available.",
                                        action: local.error == "folder path missing" ? "Cache is checking whether this folder was renamed or removed from ~/Cache." : "Check the folder’s access and available space."))
            }
            if remote.remoteState == "notSharing" {
                issues.append(SyncIssue(id: "sharing-\(mapping.id)", title: "Confirm this folder on Umbrel",
                                        detail: "Umbrel has not accepted this folder. No successful synchronization is confirmed.",
                                        action: "Open Cache on Umbrel and review the folder request."))
            }
            // Conflict names are created by Syncthing; preserve every copy and never resolve automatically.
            issues.append(contentsOf: try conflictIssues(for: mapping, status: local))
            let pending = local.needTotalItems + remote.needItems
            let pendingBytes = local.needBytes + remote.needBytes
            let phase: SyncPhase
            if !issues.isEmpty { phase = .needsAttention }
            else if remote.remoteState == "paused" { phase = .paused }
            else if connection == .disconnected { phase = .offline }
            else if remote.remoteState != "valid" { phase = .checking }
            else if local.state == "idle", pending == 0, pendingBytes == 0 { phase = .upToDate }
            else if ["idle", "syncing", "scanning", "scan-waiting", "sync-waiting", "sync-preparing", "cleaning"].contains(local.state) { phase = .syncing }
            else { phase = .checking }
            let localCompletion = local.globalBytes > 0 ? 1 - Double(local.needBytes) / Double(local.globalBytes) : 1
            let progress = pendingBytes > 0 ? min(max(0, min(localCompletion, remote.completion / 100)), 1) : nil
            folders.append(FolderSnapshot(id: mapping.id, name: mapping.name, localURL: mapping.localURL,
                                          phase: phase, pendingItems: pending, pendingBytes: pendingBytes,
                                          progress: progress, issues: issues))
        }
        let now = Date()
        var down: Double?, up: Double?
        if let peer, peer.connected {
            if let previous, now.timeIntervalSince(previous.date) > 0,
               peer.inBytesTotal >= previous.incoming, peer.outBytesTotal >= previous.outgoing {
                let seconds = now.timeIntervalSince(previous.date)
                down = Double(peer.inBytesTotal - previous.incoming) / seconds
                up = Double(peer.outBytesTotal - previous.outgoing) / seconds
            }
            previous = (now, peer.inBytesTotal, peer.outBytesTotal)
        } else { previous = nil }
        return SyncSnapshot(sampledAt: now, deviceName: peerName, connection: connection, folders: folders,
                            paused: peer?.paused ?? false, downloadRate: down, uploadRate: up)
    }

    public func setPaused(_ paused: Bool) async throws {
        // Scope the action to Cache's paired peer. Never pause unrelated devices.
        _ = try await request("system/\(paused ? "pause" : "resume")", method: "POST", query: ["device": peerID])
    }

    public func events(since: Int) async throws -> [EngineEvent] {
        // LocalChangeDetected (file deletions on this Mac) is left out of Syncthing's default feed.
        try await get("events", query: ["since": String(since), "timeout": "20", "events": Self.events])
    }

    static let events = ["StateChanged", "LocalIndexUpdated", "RemoteIndexUpdated", "ItemStarted", "ItemFinished",
                         "FolderSummary", "FolderCompletion", "FolderErrors", "FolderPaused", "FolderResumed",
                         "DeviceConnected", "DeviceDisconnected", "DevicePaused", "DeviceResumed", "ConfigSaved",
                         "LocalChangeDetected"].joined(separator: ",")

    public func shutdown() async throws { _ = try await request("system/shutdown", method: "POST") }

    private func get<T: Decodable>(_ path: String, query: [String: String] = [:]) async throws -> T {
        let data = try await request(path, query: query)
        do { return try JSONDecoder().decode(T.self, from: data) }
        catch { throw EngineError.invalidResponse }
    }

    private func request(_ path: String, method: String = "GET", query: [String: String] = [:]) async throws -> Data {
        // The event stream long-polls for 20 seconds; allow it to finish normally.
        try await admin.request(path, method: method, query: query, timeout: 30)
    }

    /// Walking every file is costly in large folders, so rescan only after Syncthing's local index
    /// changes: right away once the folder is idle, and at most once a minute while it is busy.
    private func conflictIssues(for mapping: FolderMapping, status: FolderStatus) throws -> [SyncIssue] {
        var isDirectory: ObjCBool = false
        guard FileManager.default.fileExists(atPath: mapping.localURL.path, isDirectory: &isDirectory), isDirectory.boolValue
        else { throw EngineError.missingFolder(mapping.localURL.lastPathComponent) }
        if let cached = conflicts[mapping.id], let sequence = status.sequence,
           cached.sequence == sequence || (status.state != "idle" && Date().timeIntervalSince(cached.scanned) < 60) {
            return cached.issues
        }
        let issues = try scanConflicts(in: mapping.localURL)
        conflicts[mapping.id] = (status.sequence, Date(), issues)
        return issues
    }

    private func scanConflicts(in root: URL) throws -> [SyncIssue] {
        var enumerationFailed = false
        guard let files = FileManager.default.enumerator(at: root, includingPropertiesForKeys: [.isRegularFileKey], errorHandler: { _, _ in
            enumerationFailed = true; return false
        }) else { throw EngineError.missingFolder(root.lastPathComponent) }
        var conflicts: [SyncIssue] = []
        for case let file as URL in files {
            if [".stversions", ".stfolder"].contains(file.lastPathComponent) { files.skipDescendants(); continue }
            if file.lastPathComponent.contains(".sync-conflict-") {
                conflicts.append(SyncIssue(id: file.path, title: "Two versions of \(file.lastPathComponent)",
                                           detail: "Both edits have been kept. Neither copy has been removed by Cache.",
                                           action: "Compare the files in Finder and keep the changes you need."))
            }
        }
        if enumerationFailed { throw EngineError.missingFolder(root.lastPathComponent) }
        return conflicts
    }
}

private struct Connections: Decodable {
    var connections: [String: PeerConnection]
}
private struct PeerConnection: Decodable {
    var connected: Bool
    var paused: Bool
    var type: String
    var inBytesTotal: Int64
    var outBytesTotal: Int64
}
private struct ConfiguredFolder: Decodable {
    var id: String
    var path: String
    var paused: Bool
    var devices: [Device]
    struct Device: Decodable { var deviceID: String }
}
private struct FolderStatus: Decodable {
    var state: String
    var globalBytes: Int64
    var needBytes: Int64
    var needTotalItems: Int
    var pullErrors: Int
    var error: String?
    /// Local index sequence; it advances whenever a file in the folder changes.
    var sequence: Int64?
}
private struct Completion: Decodable {
    var completion: Double
    var needBytes: Int64
    var needItems: Int
    var remoteState: String
}
