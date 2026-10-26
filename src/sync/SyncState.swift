import Foundation

public enum SyncPhase: String, CaseIterable, Sendable {
    case checking, upToDate, syncing, offline, paused, needsAttention

    public var title: String {
        switch self {
        case .checking: "Checking your files"
        case .upToDate: "Everything is up to date"
        case .syncing: "Bringing your files together"
        case .offline: "Your files are here"
        case .paused: "Taking a pause"
        case .needsAttention: "A little attention needed"
        }
    }

    public var symbol: String {
        switch self {
        case .checking: "ellipsis.circle"
        case .upToDate: "checkmark.circle"
        case .syncing: "arrow.triangle.2.circlepath"
        case .offline: "wifi.slash"
        case .paused: "pause.circle"
        case .needsAttention: "exclamationmark.circle"
        }
    }
}

public enum ConnectionKind: String, Sendable {
    case direct = "Direct connection", relay = "Encrypted relay", disconnected = "Disconnected", unknown = "Checking connection"

    public init(connected: Bool, type: String) {
        guard connected else { self = .disconnected; return }
        switch type {
        case "tcp-client", "tcp-server", "quic-client", "quic-server": self = .direct
        case "relay-client", "relay-server": self = .relay
        default: self = .unknown
        }
    }
}

public struct SyncIssue: Equatable, Identifiable, Sendable {
    public var id: String
    public var title: String
    public var detail: String
    public var action: String

    public init(id: String, title: String, detail: String, action: String) {
        self.id = id; self.title = title; self.detail = detail; self.action = action
    }
}

public struct FolderSnapshot: Identifiable, Sendable {
    public var id: String
    public var name: String
    public var localURL: URL
    public var phase: SyncPhase
    public var pendingItems: Int
    public var pendingBytes: Int64
    public var progress: Double?
    public var issues: [SyncIssue]

    public init(id: String, name: String, localURL: URL, phase: SyncPhase, pendingItems: Int = 0,
                pendingBytes: Int64 = 0, progress: Double? = nil, issues: [SyncIssue] = []) {
        self.id = id; self.name = name; self.localURL = localURL; self.phase = phase
        self.pendingItems = pendingItems; self.pendingBytes = pendingBytes; self.progress = progress; self.issues = issues
    }
}

public struct SyncSnapshot: Sendable {
    public var sampledAt: Date
    public var deviceName: String
    public var connection: ConnectionKind
    public var folders: [FolderSnapshot]
    public var paused: Bool
    public var downloadRate: Double?
    public var uploadRate: Double?

    public init(sampledAt: Date = .now, deviceName: String, connection: ConnectionKind,
                folders: [FolderSnapshot], paused: Bool = false, downloadRate: Double? = nil, uploadRate: Double? = nil) {
        self.sampledAt = sampledAt; self.deviceName = deviceName; self.connection = connection
        self.folders = folders; self.paused = paused; self.downloadRate = downloadRate; self.uploadRate = uploadRate
    }

    public func phase(at now: Date = .now) -> SyncPhase {
        guard now.timeIntervalSince(sampledAt) < 45 else { return .checking }
        if folders.contains(where: { !$0.issues.isEmpty || $0.phase == .needsAttention }) { return .needsAttention }
        if paused { return .paused }
        if connection == .disconnected { return .offline }
        guard connection != .unknown, !folders.isEmpty else { return .checking }
        if folders.contains(where: { $0.phase == .checking || $0.phase == .offline }) { return .checking }
        if folders.contains(where: { $0.phase == .paused }) { return .paused }
        if folders.contains(where: { $0.phase == .syncing || $0.pendingItems > 0 || $0.pendingBytes > 0 }) { return .syncing }
        return .upToDate
    }
}

public struct FolderMapping: Equatable, Sendable {
    public var id: String
    public var name: String
    public var localURL: URL

    public init(id: String, name: String, localURL: URL) {
        self.id = id; self.name = name; self.localURL = localURL
    }
}
