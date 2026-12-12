import XCTest
@testable import CacheCore

final class FolderCatalogTests: XCTestCase {
    func testPersistentIdentitySurvivesDeviceRenumberingButRejectsOtherVolumes() throws {
        let uuid = UUID()
        let saved = FolderCatalog.Identity(volume: 10, file: 42, volumeUUID: uuid)
        let restarted = FolderCatalog.Identity(volume: 20, file: 42, volumeUUID: uuid)
        let restored = try JSONDecoder().decode(FolderCatalog.Identity.self, from: JSONEncoder().encode(saved))
        XCTAssertTrue(restored.matches(restarted))
        XCTAssertFalse(restored.matches(.init(volume: 10, file: 42, volumeUUID: UUID())))
        XCTAssertFalse(restored.matches(.init(volume: 10, file: 43, volumeUUID: uuid)))
        XCTAssertFalse(restored.matches(.init(volume: 10, file: 42, volumeUUID: nil)))
    }

    func testLegacyIdentityRequiresItsOriginalDeviceAndFileUntilUpgraded() throws {
        let legacy = try JSONDecoder().decode(FolderCatalog.Identity.self, from: Data(#"{"volume":10,"file":42}"#.utf8))
        XCTAssertNil(legacy.volumeUUID)
        XCTAssertTrue(legacy.matches(.init(volume: 10, file: 42, volumeUUID: UUID())))
        XCTAssertFalse(legacy.matches(.init(volume: 20, file: 42, volumeUUID: UUID())))
        XCTAssertFalse(legacy.matches(.init(volume: 10, file: 43, volumeUUID: UUID())))
    }

    func testResolveFollowsRenamesAndRefusesReplacementEvenWithCopiedMarker() throws {
        let root = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
            .appendingPathComponent(".build/fixtures/" + UUID().uuidString)
        let original = root.appendingPathComponent("documents")
        let renamed = root.appendingPathComponent("renamed")
        try FileManager.default.createDirectory(at: original, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: root) }
        let sentinel = Data("existing contents".utf8)
        try sentinel.write(to: original.appendingPathComponent("file.txt"))
        let identity = try FolderCatalog.Identity.read(original)
        XCTAssertNotNil(identity.volumeUUID)
        let metadata = PairingOffer.Folder(id: "fixture", name: "documents", bytes: nil)
        try FileManager.default.moveItem(at: original, to: renamed)
        XCTAssertEqual(try FolderCatalog.resolve(metadata, anchor: identity, in: root, marker: ".stfolder").path, renamed.path)
        try FileManager.default.createDirectory(at: original.appendingPathComponent(".stfolder"), withIntermediateDirectories: true)
        try Data("replacement contents".utf8).write(to: original.appendingPathComponent("file.txt"))
        XCTAssertThrowsError(try FolderCatalog.resolve(metadata, anchor: identity, in: root, marker: ".stfolder"))
        XCTAssertEqual(try Data(contentsOf: renamed.appendingPathComponent("file.txt")), sentinel)
        XCTAssertEqual(try String(contentsOf: original.appendingPathComponent("file.txt"), encoding: .utf8), "replacement contents")
        XCTAssertThrowsError(try FolderCatalog.Identity.read(renamed.appendingPathComponent("file.txt")))
        let link = root.appendingPathComponent("shortcut")
        try FileManager.default.createSymbolicLink(at: link, withDestinationURL: renamed)
        XCTAssertThrowsError(try FolderCatalog.Identity.read(link))
    }

    func testDepartureRequiresTheOriginalRootAndAFolderThatIsReallyGone() throws {
        let base = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
            .appendingPathComponent(".build/fixtures/" + UUID().uuidString)
        let root = base.appendingPathComponent("Cache")
        let folder = root.appendingPathComponent("life-backups")
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: base) }
        try Data("keep".utf8).write(to: folder.appendingPathComponent("notes.txt"))
        let metadata = PairingOffer.Folder(id: "fixture", name: "life-backups", bytes: nil)
        let anchor = try FolderCatalog.Identity.read(folder)
        let rootAnchor = try FolderCatalog.Identity.read(root)
        func departed() -> Bool { FolderCatalog.departed(metadata, anchor: anchor, from: root, rootAnchor: rootAnchor) }

        XCTAssertFalse(departed(), "still in place")
        let renamed = root.appendingPathComponent("backups")
        try FileManager.default.moveItem(at: folder, to: renamed)
        XCTAssertFalse(departed(), "a rename inside Cache is followed, not removed")
        for unsupported in [".hidden", String(repeating: "a", count: 61), "a:b"] {
            let moved = root.appendingPathComponent(unsupported)
            try FileManager.default.moveItem(at: renamed, to: moved)
            XCTAssertFalse(departed(), "a rename to \(unsupported) is still a rename, not a removal")
            try FileManager.default.moveItem(at: moved, to: renamed)
        }
        let outside = base.appendingPathComponent("life-backups")
        try FileManager.default.moveItem(at: renamed, to: outside)
        XCTAssertTrue(departed(), "moved out of Cache")

        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: false)
        XCTAssertFalse(departed(), "something else now uses its name")
        try FileManager.default.removeItem(at: folder)

        let unmounted = base.appendingPathComponent("Cache-original")
        try FileManager.default.moveItem(at: root, to: unmounted)
        XCTAssertFalse(departed(), "the Cache root itself is missing")
        try FileManager.default.createDirectory(at: root, withIntermediateDirectories: false)
        XCTAssertFalse(departed(), "a replacement Cache root proves nothing")
        try FileManager.default.removeItem(at: root)
        try FileManager.default.moveItem(at: unmounted, to: root)
        XCTAssertTrue(departed())
        XCTAssertEqual(try String(contentsOf: outside.appendingPathComponent("notes.txt"), encoding: .utf8), "keep")
    }

    func testRemovalRequestsStayCompatibleWithOlderCompanions() throws {
        let rename = try JSONSerialization.jsonObject(with: JSONEncoder().encode(FolderCatalog.Request(id: "a", name: "b", previousName: "c"))) as! [String: Any]
        XCTAssertNil(rename["remove"])
        let removal = try JSONDecoder().decode(FolderCatalog.Request.self, from: JSONEncoder().encode(FolderCatalog.Request(id: "a", name: "b", previousName: "b", remove: true)))
        XCTAssertEqual(removal.remove, true)
    }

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
