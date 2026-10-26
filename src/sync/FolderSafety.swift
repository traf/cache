import Foundation

public enum FolderSafety {
    /// Compare filesystem paths, not URL directory hints (a missing folder loses its trailing slash).
    public static func hasNoSymlinkComponents(_ url: URL) -> Bool {
        guard url.isFileURL else { return false }
        var path = ""
        // Inspect each component: resolving a missing leaf can leave symlink parents unresolved.
        for component in url.pathComponents.dropFirst() {
            path += "/" + component
            if let attributes = try? FileManager.default.attributesOfItem(atPath: path),
               attributes[.type] as? FileAttributeType == .typeSymbolicLink { return false }
        }
        return true
    }

    public enum Violation: Error, Equatable, LocalizedError {
        case invalidRoot, overlappingRoots, populatedDestination, insufficientSpace, unknownCapacity
        public var errorDescription: String? {
            switch self {
            case .invalidRoot: "Choose an ordinary local folder outside Cache’s engine data."
            case .overlappingRoots: "These folders overlap. Choose separate folders so files cannot sync into themselves."
            case .populatedDestination: "Both folders contain files. Review the merge and deletion behavior before continuing."
            case .insufficientSpace: "There is not enough space for a complete local copy and working space. Choose fewer folders or free up space."
            case .unknownCapacity: "Cache could not check available space. Try again before starting synchronization."
            }
        }
    }

    public static func validate(roots: [URL], engineHome: URL) throws {
        let canonical = roots.map { $0.resolvingSymlinksInPath().standardizedFileURL }
        let engine = engineHome.resolvingSymlinksInPath().standardizedFileURL
        for (offset, root) in canonical.enumerated() {
            guard root.isFileURL, root.path != "/", !overlaps(root, engine) else { throw Violation.invalidRoot }
            if canonical.dropFirst(offset + 1).contains(where: { overlaps(root, $0) }) { throw Violation.overlappingRoots }
        }
    }

    public static func preflight(remoteBytes: Int64, availableBytes: Int64?, bothPopulated: Bool, mergeConfirmed: Bool) throws {
        guard remoteBytes >= 0, let availableBytes, availableBytes >= 0 else { throw Violation.unknownCapacity }
        // Allow 10% working space, with a 1 GiB floor. Version history needs additional space.
        let headroom = max(remoteBytes / 10, 1_073_741_824)
        let (required, overflow) = remoteBytes.addingReportingOverflow(headroom)
        guard !overflow, availableBytes >= required else { throw Violation.insufficientSpace }
        guard !bothPopulated || mergeConfirmed else { throw Violation.populatedDestination }
    }

    private static func overlaps(_ lhs: URL, _ rhs: URL) -> Bool {
        let a = lhs.pathComponents.map { $0.precomposedStringWithCanonicalMapping.lowercased() }
        let b = rhs.pathComponents.map { $0.precomposedStringWithCanonicalMapping.lowercased() }
        return a.starts(with: b) || b.starts(with: a)
    }
}
