import Foundation

struct RecoveryFolder: Identifiable {
    let id: String
    let name: String
    let versioning: Bool
    let paused: Bool
}

struct SavedVersion: Decodable, Identifiable {
    let versionTime: String
    let size: Int64
    var id: String { versionTime }
    var date: Date {
        let parser = ISO8601DateFormatter()
        parser.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        if let date = parser.date(from: versionTime) { return date }
        parser.formatOptions = [.withInternetDateTime]
        return parser.date(from: versionTime) ?? .distantPast
    }
    var label: String {
        "\(date.formatted(date: .abbreviated, time: .shortened)) · \(ByteCountFormatter.string(fromByteCount: size, countStyle: .file))"
    }
}

struct SavedFile: Identifiable {
    let folderID: String
    let folderName: String
    let path: String
    let versions: [SavedVersion]
    var id: String { folderID + "/" + path }
    var displayPath: String { folderName + "/" + path }
    var name: String { (path as NSString).lastPathComponent }
    var directory: String { (displayPath as NSString).deletingLastPathComponent }
}

enum RecoveryError: LocalizedError {
    case unavailable, paused, expired, failed, unconfirmed
    var errorDescription: String? {
        switch self {
        case .unavailable: "This folder is no longer available to Cache."
        case .paused: "Resume this folder before recovering files."
        case .expired: "That version is no longer available. Reopen recovery to refresh the list."
        case .failed: "Syncthing could not restore this version. Check folder access and available space."
        case .unconfirmed: "Restore could not be confirmed. Check the file before trying again."
        }
    }
}
