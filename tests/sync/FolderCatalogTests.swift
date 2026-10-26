import XCTest
@testable import CacheCore

final class FolderCatalogTests: XCTestCase {
    func testChangeStampTracksAtomicReplacementWithoutReadingContents() throws {
        let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: root, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: root) }
        let file = root.appendingPathComponent("umbrel.json")
        XCTAssertNil(FolderCatalog.changeStamp(at: file))
        try Data("first".utf8).write(to: file, options: .atomic)
        let first = FolderCatalog.changeStamp(at: file)
        XCTAssertNotNil(first)
        XCTAssertEqual(first, FolderCatalog.changeStamp(at: file))
        try Data("replacement".utf8).write(to: file, options: .atomic)
        XCTAssertNotEqual(first, FolderCatalog.changeStamp(at: file))
    }

    func testDirectoryIdentitySurvivesRenameButNotReplacement() throws {
        let root = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent().appendingPathComponent(".build/fixtures", isDirectory: true).appendingPathComponent(UUID().uuidString)
        let old = root.appendingPathComponent("documents")
        let renamed = root.appendingPathComponent("docs")
        try FileManager.default.createDirectory(at: old, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: root) }
        let identity = try FolderCatalog.Identity.read(old)
        try FileManager.default.moveItem(at: old, to: renamed)
        try FileManager.default.createDirectory(at: old, withIntermediateDirectories: false)
        XCTAssertEqual(identity, try FolderCatalog.Identity.read(renamed))
        XCTAssertNotEqual(identity, try FolderCatalog.Identity.read(old))
    }

    func testDirectoryDiscoveryDoesNotFollowShortcutsOrHiddenFolders() throws {
        let root = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent().appendingPathComponent(".build/fixtures", isDirectory: true).appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: root.appendingPathComponent("code"), withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: root) }
        try FileManager.default.createDirectory(at: root.appendingPathComponent(".private"), withIntermediateDirectories: false)
        try FileManager.default.createSymbolicLink(at: root.appendingPathComponent("shortcut"), withDestinationURL: root.appendingPathComponent("code"))
        XCTAssertEqual(try FolderCatalog.directories(in: root).map(\.lastPathComponent), ["code"])
    }

    func testManifestWriteIsStableAndRejectsSymlink() throws {
        let root = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent().appendingPathComponent(".build/fixtures", isDirectory: true).appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: root, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: root) }
        let file = root.appendingPathComponent("mac.json")
        let message = FolderCatalog.Message(deviceID: "Mac", requests: [.init(id: "folder", name: "code", previousName: nil)])
        try FolderCatalog.write(message, to: file)
        let original = try Data(contentsOf: file)
        try FolderCatalog.write(message, to: file)
        XCTAssertEqual(original, try Data(contentsOf: file))
        let link = root.appendingPathComponent("link.json")
        try FileManager.default.createSymbolicLink(at: link, withDestinationURL: file)
        XCTAssertThrowsError(try FolderCatalog.write(message, to: link))
    }
}
