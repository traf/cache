import Foundation

/// Public identity and folder metadata, exported after owner confirmation on Umbrel.
/// This is not a bearer credential. Both devices independently authorize the peer ID.
public struct PairingOffer: Codable, Sendable, Equatable {
    public let format: String
    public let version: Int
    public let deviceID: String
    public let deviceName: String
    public let macDeviceID: String
    public let folders: [Folder]
    public var catalogID: String? = nil

    public struct Folder: Codable, Sendable, Identifiable, Equatable {
        public let id: String
        public let name: String
        public let bytes: Int64?
        public init(id: String, name: String, bytes: Int64?) { self.id = id; self.name = name; self.bytes = bytes }
    }

    /// The Umbrel installation that issued these folder IDs. It survives a reinstall of Cache on
    /// Umbrel only when a Mac hands it back, which is how a new identity can resume the same folders.
    public var installationID: String? {
        guard let prefix = (catalogID ?? folders.first?.id).flatMap(FolderCatalog.prefix(for:)) else { return nil }
        return String(prefix.dropFirst(6).dropLast())
    }

    /// What this Mac tells a reinstalled Umbrel so it can reuse the same folder IDs. Not secret.
    public var reconnectHint: Data? {
        struct Hint: Encodable { let installationID: String; let folders: [[String]] }
        guard let installationID else { return nil }
        return try? JSONEncoder().encode(Hint(installationID: installationID, folders: folders.map { [$0.id, $0.name] }))
    }

    /// Syncthing authenticates the offering device. Refresh metadata only; accepting
    /// a folder and transferring files still requires the user's saved selection.
    public func refreshing(pending data: Data, sizes: [String: Int64] = [:]) throws -> Self {
        struct Pending: Decodable {
            struct Device: Decodable {
                let label: String
                let receiveEncrypted: Bool?
                let remoteEncrypted: Bool?
            }
            let offeredBy: [String: Device]
        }
        guard data.count <= 1_048_576 else { throw SetupError.invalidOffer }
        let pending = try JSONDecoder().decode([String: Pending].self, from: data)
        var catalogID = self.catalogID
        var updated = Dictionary(uniqueKeysWithValues: folders.map { ($0.id, $0) })
        for (id, folder) in pending {
            guard let peer = folder.offeredBy[deviceID] else { continue }
            if Self.isChannel(id) {
                // Only this Mac's own private channel; never another Mac's.
                let expected = self.catalogID ?? folders.first.flatMap { FolderCatalog.prefix(for: $0.id).map { $0 + "catalog" } }
                guard id == expected, peer.receiveEncrypted != true, peer.remoteEncrypted != true else { continue }
                catalogID = id
                continue
            }
            guard peer.receiveEncrypted != true, peer.remoteEncrypted != true else { throw SetupError.invalidOffer }
            // A pending folder isn't on this Mac yet, so Umbrel's current name wins
            // (another Mac may have renamed it).
            updated[id] = Folder(id: id, name: peer.label, bytes: updated[id]?.bytes)
        }
        let next = updated.values.map { Folder(id: $0.id, name: $0.name, bytes: sizes[$0.id] ?? $0.bytes) }
            .sorted { $0.name.localizedStandardCompare($1.name) == .orderedAscending }
        let offer = Self(format: format, version: version, deviceID: deviceID, deviceName: deviceName,
                         macDeviceID: macDeviceID, folders: next, catalogID: catalogID)
        // Apply the same path, identity, size and collision checks as initial pairing.
        return try Self.decode(JSONEncoder().encode(offer), for: macDeviceID)
    }

    public static func decode(_ data: Data, for macID: String) throws -> PairingOffer {
        guard data.count <= 65_536 else { throw SetupError.invalidOffer }
        let offer = try JSONDecoder().decode(Self.self, from: data)
        guard offer.format == "cache-pairing", offer.version == 1,
              validDeviceID(macID), validDeviceID(offer.deviceID), offer.deviceID != macID, offer.macDeviceID == macID,
              validFolderName(offer.deviceName),
              (0...256).contains(offer.folders.count),
              Set(offer.folders.map(\.id)).count == offer.folders.count,
              Set(offer.folders.map { $0.name.precomposedStringWithCanonicalMapping.folding(options: .caseInsensitive, locale: Locale(identifier: "en_US_POSIX")) }).count == offer.folders.count else { throw SetupError.invalidOffer }
        for folder in offer.folders {
            guard folder.id.range(of: "^cache-[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}-(?:[1-4]|home-[a-f0-9]{32}|local-[a-f0-9]{32})\\z", options: .regularExpression) != nil,
                  validFolderName(folder.name), folder.bytes.map({ $0 >= 0 }) ?? true else { throw SetupError.invalidOffer }
        }
        if let catalog = offer.catalogID {
            guard let prefix = FolderCatalog.prefix(for: catalog), isChannel(catalog),
                  offer.folders.allSatisfy({ FolderCatalog.prefix(for: $0.id) == prefix }) else { throw SetupError.invalidOffer }
        }
        return offer
    }

    public func replacing(_ folder: Folder) throws -> Self {
        try with(folders.filter { $0.id != folder.id } + [folder])
    }

    public func removing(_ id: String) throws -> Self {
        try with(folders.filter { $0.id != id })
    }

    private func with(_ values: [Folder]) throws -> Self {
        let result = Self(format: format, version: version, deviceID: deviceID, deviceName: deviceName,
                          macDeviceID: macDeviceID, folders: values.sorted { $0.name.localizedStandardCompare($1.name) == .orderedAscending }, catalogID: catalogID)
        return try Self.decode(JSONEncoder().encode(result), for: macDeviceID)
    }

    public static func validDeviceID(_ id: String) -> Bool {
        id.range(of: "^[A-Z2-7]{7}(-[A-Z2-7]{7}){7}\\z", options: .regularExpression) != nil
    }

    /// A Mac's private request channel: `<prefix>catalog`, or `<prefix>catalog-<8 hex>` per Mac.
    static func isChannel(_ id: String) -> Bool {
        guard let prefix = FolderCatalog.prefix(for: id) else { return false }
        let rest = id.dropFirst(prefix.count)
        return rest == "catalog" || rest.range(of: "^catalog-[a-f0-9]{8}\\z", options: .regularExpression) != nil
    }

    public static func validFolderName(_ name: String) -> Bool {
        !name.isEmpty && name.count <= 60 && !name.hasPrefix(".") && !name.hasSuffix(" ") &&
        name == name.trimmingCharacters(in: .whitespacesAndNewlines) &&
        !name.contains(where: { $0 == "/" || $0 == ":" || $0 == "\\" || $0.isNewline || $0.asciiValue.map { $0 < 32 || $0 == 127 } == true })
    }
}

public enum SetupError: Error, LocalizedError {
    case invalidOffer, notReady, unsafeConfiguration, occupiedFolder(String), folderUnavailable, engineStopped, failedToStop
    public var errorDescription: String? {
        switch self {
        case .invalidOffer: "This approval isn’t valid for this Mac. Open Cache on Umbrel and try again."
        case .notReady: "The sync engine hasn’t finished starting. Try again in a moment."
        case .unsafeConfiguration: "Cache’s private configuration could not be verified. No synchronization was started. Keep the configuration in place for recovery."
        case .occupiedFolder(let name): "\(name) already contains files. Cache won’t combine them automatically. Choose a different name on Umbrel or an empty destination before continuing."
        case .folderUnavailable: "Umbrel hasn’t offered this folder yet. Check that both devices are connected and that the folder is still allowed in Cache on Umbrel."
        case .engineStopped: "The sync engine stopped. Local files remain available. Reopen Cache to retry."
        case .failedToStop: "The sync engine is still shutting down. Wait a moment and try quitting again."
        }
    }
}
