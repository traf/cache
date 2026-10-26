import Foundation

/// Small configuration messages carried by the existing authenticated Syncthing
/// connection. File contents, markers, indexes and conflicts remain Syncthing's.
public enum FolderCatalog {
    /// Cheap change detection for a directory or small catalog file, not its contents.
    public struct ChangeStamp: Equatable, Sendable {
        let file: UInt64
        let modified: Date
        let size: UInt64
    }

    public static func changeStamp(at url: URL) -> ChangeStamp? {
        guard let values = try? FileManager.default.attributesOfItem(atPath: url.path),
              let file = values[.systemFileNumber] as? NSNumber,
              let modified = values[.modificationDate] as? Date,
              let size = values[.size] as? NSNumber else { return nil }
        return ChangeStamp(file: file.uint64Value, modified: modified, size: size.uint64Value)
    }

    public struct Request: Codable, Equatable, Sendable {
        public var token: String
        public var id: String
        public var name: String
        public var previousName: String?
        public init(id: String, name: String, previousName: String?) {
            token = UUID().uuidString.lowercased()
            self.id = id; self.name = name; self.previousName = previousName
        }
    }
    public struct Reply: Codable, Sendable {
        public let token: String
        public let id: String
        public let name: String
        public let error: String?
    }
    public struct Message: Codable, Sendable {
        public var version = 1
        public var deviceID: String
        public var requests: [Request]
        public init(deviceID: String, requests: [Request]) {
            self.deviceID = deviceID; self.requests = requests
        }
    }
    public struct Response: Codable, Sendable {
        public let version: Int
        public let deviceID: String
        public let replies: [Reply]
    }
    public struct Identity: Codable, Equatable, Sendable {
        public let volume: UInt64
        public let file: UInt64
        public static func read(_ url: URL) throws -> Self {
            guard FolderSafety.hasNoSymlinkComponents(url) else { throw FolderSafety.Violation.invalidRoot }
            let attributes = try FileManager.default.attributesOfItem(atPath: url.path)
            guard attributes[.type] as? FileAttributeType == .typeDirectory,
                  let volume = attributes[.systemNumber] as? NSNumber,
                  let file = attributes[.systemFileNumber] as? NSNumber else { throw FolderSafety.Violation.invalidRoot }
            return Self(volume: volume.uint64Value, file: file.uint64Value)
        }
    }

    public static func prefix(for folderID: String) -> String? {
        guard folderID.count > 43, folderID.hasPrefix("cache-"),
              UUID(uuidString: String(folderID.dropFirst(6).prefix(36))) != nil,
              folderID.dropFirst(42).first == "-" else { return nil }
        return String(folderID.prefix(43))
    }

    public static func directories(in root: URL) throws -> [URL] {
        guard FolderSafety.hasNoSymlinkComponents(root) else { throw FolderSafety.Violation.invalidRoot }
        return try FileManager.default.contentsOfDirectory(at: root, includingPropertiesForKeys: [.isDirectoryKey, .isSymbolicLinkKey])
            .filter { url in
                guard PairingOffer.validFolderName(url.lastPathComponent) else { return false }
                let values = try url.resourceValues(forKeys: [.isDirectoryKey, .isSymbolicLinkKey])
                return values.isDirectory == true && values.isSymbolicLink != true
            }
    }

    public static func write<T: Encodable>(_ value: T, to file: URL) throws {
        guard FolderSafety.hasNoSymlinkComponents(file) else { throw FolderSafety.Violation.invalidRoot }
        let encoder = JSONEncoder()
        encoder.outputFormatting = [.sortedKeys]
        let data = try encoder.encode(value)
        guard data.count <= 262_144 else { throw SetupError.unsafeConfiguration }
        if FileManager.default.fileExists(atPath: file.path) {
            guard try FileManager.default.attributesOfItem(atPath: file.path)[.type] as? FileAttributeType == .typeRegular else {
                throw SetupError.unsafeConfiguration
            }
            if try Data(contentsOf: file) == data { return }
        }
        try data.write(to: file, options: .atomic)
    }
}
