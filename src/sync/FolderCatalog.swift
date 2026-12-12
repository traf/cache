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
        /// The folder left Cache on the Mac. Umbrel moves its copy aside; it never deletes it.
        public var remove: Bool?
        public init(id: String, name: String, previousName: String?, remove: Bool? = nil) {
            token = UUID().uuidString.lowercased()
            self.id = id; self.name = name; self.previousName = previousName; self.remove = remove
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
        /// Request kinds this companion understands; older ones send none.
        public let features: [String]?
        /// Umbrel's shared folders, so this Mac follows renames made on another Mac.
        public let folders: [Shared]?
        /// Folders another Mac removed from Cache; this Mac sets its copy aside too.
        public let removed: [String]?
    }
    public struct Shared: Codable, Sendable {
        public let id: String
        public let name: String
    }
    public struct Identity: Codable, Equatable, Sendable {
        // Keep the old device number only to validate upgrades in the same mount.
        // macOS can assign a different number after a reboot or remount.
        public let volume: UInt64
        public let file: UInt64
        public let volumeUUID: UUID?

        public func matches(_ current: Self) -> Bool {
            guard file == current.file else { return false }
            if let volumeUUID { return volumeUUID == current.volumeUUID }
            return volume == current.volume
        }

        public static func read(_ url: URL) throws -> Self {
            guard FolderSafety.hasNoSymlinkComponents(url) else { throw FolderSafety.Violation.invalidRoot }
            let attributes = try FileManager.default.attributesOfItem(atPath: url.path)
            let fresh = URL(fileURLWithPath: url.path, isDirectory: true)
            let resources = try fresh.resourceValues(forKeys: [.volumeUUIDStringKey, .volumeSupportsPersistentIDsKey])
            guard attributes[.type] as? FileAttributeType == .typeDirectory,
                  let volume = attributes[.systemNumber] as? NSNumber,
                  let file = attributes[.systemFileNumber] as? NSNumber,
                  resources.volumeSupportsPersistentIDs == true,
                  let uuid = resources.volumeUUIDString.flatMap(UUID.init(uuidString:)) else { throw FolderSafety.Violation.invalidRoot }
            let after = try FileManager.default.attributesOfItem(atPath: url.path)
            guard FolderSafety.hasNoSymlinkComponents(url), after[.type] as? FileAttributeType == .typeDirectory,
                  after[.systemNumber] as? NSNumber == volume,
                  after[.systemFileNumber] as? NSNumber == file else { throw FolderSafety.Violation.invalidRoot }
            return Self(volume: volume.uint64Value, file: file.uint64Value, volumeUUID: uuid)
        }
    }

    public static func resolve(_ folder: PairingOffer.Folder, anchor: Identity?, in root: URL, marker: String) throws -> URL {
        let original = root.appendingPathComponent(folder.name, isDirectory: true)
        if let current = try? Identity.read(original) {
            guard anchor == nil || anchor!.matches(current) else { throw SetupError.unsafeConfiguration }
            let same = try directories(in: root).filter { path in
                (try? Identity.read(path)).map { current.matches($0) } == true
            }
            guard same.count == 1 else { throw SetupError.unsafeConfiguration }
            return same[0]
        }
        let candidates = try directories(in: root).filter { path in
            if let anchor { return (try? Identity.read(path)).map { anchor.matches($0) } == true }
            // Only older folder-specific markers carry an identity. Never create
            // a marker or use the generic .stfolder marker as proof of identity.
            guard marker == ".cache-source-" + folder.id else { return false }
            let file = path.appendingPathComponent(marker)
            return FolderSafety.hasNoSymlinkComponents(file) && (try? String(contentsOf: file, encoding: .utf8)) == folder.id
        }
        guard candidates.count == 1 else { throw EngineError.missingFolder(folder.name) }
        return candidates[0]
    }

    /// True only when a synced folder has provably left an intact Cache root.
    /// A missing, replaced or remounted root, another volume, a folder that still
    /// exists under any name, or anything at its old path is never a departure.
    public static func departed(_ folder: PairingOffer.Folder, anchor: Identity, from root: URL, rootAnchor: Identity) -> Bool {
        guard let volume = anchor.volumeUUID, let current = try? Identity.read(root),
              rootAnchor.matches(current), current.volumeUUID == volume,
              (try? FileManager.default.attributesOfItem(atPath: root.appendingPathComponent(folder.name).path)) == nil,
              // A rename to a name Cache can't sync (too long, leading dot, "/") is still a rename, not a removal.
              let children = try? directories(in: root, includingUnsupportedNames: true) else { return false }
        return !children.contains { (try? Identity.read($0)).map(anchor.matches) == true }
    }

    public static func prefix(for folderID: String) -> String? {
        guard folderID.count > 43, folderID.hasPrefix("cache-"),
              UUID(uuidString: String(folderID.dropFirst(6).prefix(36))) != nil,
              folderID.dropFirst(42).first == "-" else { return nil }
        return String(folderID.prefix(43))
    }

    public static func directories(in root: URL, includingUnsupportedNames: Bool = false) throws -> [URL] {
        guard FolderSafety.hasNoSymlinkComponents(root) else { throw FolderSafety.Violation.invalidRoot }
        return try FileManager.default.contentsOfDirectory(at: root, includingPropertiesForKeys: [.isDirectoryKey, .isSymbolicLinkKey])
            .filter { url in
                guard includingUnsupportedNames || PairingOffer.validFolderName(url.lastPathComponent) else { return false }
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
