import XCTest
@testable import CacheCore

final class PathSafetyTests: XCTestCase {
    func testMissingDirectoriesAreAllowedButSymlinkParentsAreRejected() throws {
        let manager = FileManager.default
        let root = manager.homeDirectoryForCurrentUser
            .appendingPathComponent(UUID().uuidString, isDirectory: true)
        try manager.createDirectory(at: root, withIntermediateDirectories: false)
        defer { try? manager.removeItem(at: root) }
        let missing = root.appendingPathComponent("Cache/Sync", isDirectory: true)
        XCTAssertTrue(FolderSafety.hasNoSymlinkComponents(missing))
        try manager.createDirectory(at: missing, withIntermediateDirectories: true)
        XCTAssertTrue(FolderSafety.hasNoSymlinkComponents(missing))
        let link = root.appendingPathComponent("alias", isDirectory: true)
        try manager.createSymbolicLink(at: link, withDestinationURL: missing)
        XCTAssertFalse(FolderSafety.hasNoSymlinkComponents(link))
        XCTAssertFalse(FolderSafety.hasNoSymlinkComponents(link.appendingPathComponent("new", isDirectory: true)))
    }
}
