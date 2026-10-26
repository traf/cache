import Foundation

/// Explicit allowlist. New or unrecognized remote folders never become selected automatically.
public struct FolderSelection: Codable, Equatable, Sendable {
    public var ids: Set<String>

    public init(ids: Set<String> = []) { self.ids = ids }

    public func selected(from granted: [FolderMapping]) throws -> [FolderMapping] {
        let available = Set(granted.map(\.id))
        guard ids.isSubset(of: available), available.count == granted.count else { throw EngineError.notConfigured }
        return granted.filter { ids.contains($0.id) }
    }
}
