import Darwin
import XCTest
@testable import CacheCore

final class SessionLockTests: XCTestCase {
    func testExclusiveAccessReleasesWithoutRemovingTheLockFile() throws {
        let root = try fixture()
        defer { try? FileManager.default.removeItem(at: root) }
        let file = root.appendingPathComponent("session.json")
        try Data("Keep this existing state".utf8).write(to: file)
        var first: SessionLock? = try SessionLock(directory: root)
        XCTAssertNotNil(first)
        XCTAssertThrowsError(try SessionLock(directory: root)) { XCTAssertEqual($0 as? SessionLock.Failure, .inUse) }
        first = nil
        let second = try SessionLock(directory: root)
        withExtendedLifetime(second) {
            XCTAssertTrue(FileManager.default.fileExists(atPath: root.appendingPathComponent("session.lock").path))
        }
        XCTAssertEqual(try Data(contentsOf: file), Data("Keep this existing state".utf8))
    }

    func testLinkedLockCannotTouchAnotherFile() throws {
        let root = try fixture()
        defer { try? FileManager.default.removeItem(at: root) }
        let target = root.appendingPathComponent("keep.txt")
        let bytes = Data("Unrelated content".utf8)
        try bytes.write(to: target)
        try FileManager.default.createSymbolicLink(at: root.appendingPathComponent("session.lock"), withDestinationURL: target)
        XCTAssertThrowsError(try SessionLock(directory: root))
        XCTAssertEqual(try Data(contentsOf: target), bytes)
    }

    func testUncertainDirectoryPermissionsAreNotRepaired() throws {
        let root = try fixture()
        defer { try? FileManager.default.removeItem(at: root) }
        try FileManager.default.setAttributes([.posixPermissions: 0o755], ofItemAtPath: root.path)
        XCTAssertThrowsError(try SessionLock(directory: root))
        XCTAssertFalse(FileManager.default.fileExists(atPath: root.appendingPathComponent("session.lock").path))
        let attributes = try FileManager.default.attributesOfItem(atPath: root.path)
        XCTAssertEqual((attributes[.posixPermissions] as? NSNumber)?.intValue, 0o755)
    }

    private func fixture() throws -> URL {
        let canonical = try XCTUnwrap(realpath(NSTemporaryDirectory(), nil))
        defer { free(canonical) }
        let root = URL(fileURLWithPath: String(cString: canonical)).appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: root, withIntermediateDirectories: true, attributes: [.posixPermissions: 0o700])
        return root
    }
}
