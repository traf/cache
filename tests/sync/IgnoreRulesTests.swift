import XCTest
@testable import CacheCore

final class IgnoreRulesTests: XCTestCase {
    private var root: URL!
    private var code: URL!

    override func setUpWithError() throws {
        root = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent().appendingPathComponent(".build/fixtures", isDirectory: true)
            .appendingPathComponent("cache-ignores-" + UUID().uuidString, isDirectory: true)
        code = root.appendingPathComponent("Code", isDirectory: true)
        try FileManager.default.createDirectory(at: code, withIntermediateDirectories: true)
    }

    override func tearDownWithError() throws { try FileManager.default.removeItem(at: root) }

    func testInstallsBeforeSyncWithoutCreatingMarkersOrTouchingFiles() throws {
        let source = code.appendingPathComponent("draft.txt")
        try Data("keep me".utf8).write(to: source)
        try IgnoreRules.install(defaults: "node_modules\n.next\n", root: root, folders: [code])
        XCTAssertEqual(try String(contentsOf: root.appendingPathComponent(".cacheignore"), encoding: .utf8), "node_modules\n.next\n")
        XCTAssertTrue(try String(contentsOf: code.appendingPathComponent(".stignore"), encoding: .utf8).contains("#include ../.cacheignore\n"))
        XCTAssertEqual(try String(contentsOf: source, encoding: .utf8), "keep me")
        XCTAssertFalse(FileManager.default.fileExists(atPath: code.appendingPathComponent(".stfolder").path))
    }

    func testPreservesCustomRulesAndDoesNotReapplyDefaultsOnRestart() throws {
        let shared = root.appendingPathComponent(".cacheignore")
        let native = code.appendingPathComponent(".stignore")
        try Data("!/node_modules/keep.txt\nnode_modules\n".utf8).write(to: shared)
        try Data("// Local rule\n!/special.txt\nprivate-output".utf8).write(to: native)
        try IgnoreRules.install(defaults: "new-default\n", root: root, folders: [code])
        let once = try Data(contentsOf: native)
        try IgnoreRules.install(defaults: "another-default\n", root: root, folders: [code])
        XCTAssertEqual(try Data(contentsOf: native), once)
        XCTAssertTrue(String(decoding: once, as: UTF8.self).hasPrefix("// Local rule\n!/special.txt\nprivate-output\n"))
        XCTAssertEqual(try String(contentsOf: shared, encoding: .utf8), "!/node_modules/keep.txt\nnode_modules\n")
    }

    func testExistingEquivalentIncludeIsNotDuplicated() throws {
        let shared = root.appendingPathComponent(".cacheignore")
        let native = code.appendingPathComponent(".stignore")
        try Data("node_modules\n".utf8).write(to: shared)
        let existing = "#include ../Code/../.cacheignore\n"
        try Data(existing.utf8).write(to: native)
        try IgnoreRules.install(defaults: "", root: root, folders: [code])
        XCTAssertEqual(try String(contentsOf: native, encoding: .utf8), existing)
    }

    func testRejectsLinkedIgnoreFilesWithoutChangingTheirTarget() throws {
        let target = root.appendingPathComponent("keep.txt")
        try Data("untouched".utf8).write(to: target)
        let shared = root.appendingPathComponent(".cacheignore")
        try FileManager.default.createSymbolicLink(at: shared, withDestinationURL: target)
        XCTAssertThrowsError(try IgnoreRules.install(defaults: "node_modules", root: root, folders: [code]))
        XCTAssertEqual(try String(contentsOf: target, encoding: .utf8), "untouched")
        XCTAssertFalse(FileManager.default.fileExists(atPath: code.appendingPathComponent(".stignore").path))
    }

    func testRejectsInvalidTextAndNonchildFoldersBeforeWritingIncludes() throws {
        let shared = root.appendingPathComponent(".cacheignore")
        try Data([0xff]).write(to: shared)
        XCTAssertThrowsError(try IgnoreRules.install(defaults: "", root: root, folders: [code]))
        XCTAssertFalse(FileManager.default.fileExists(atPath: code.appendingPathComponent(".stignore").path))
        let nested = code.appendingPathComponent("nested", isDirectory: true)
        try FileManager.default.createDirectory(at: nested, withIntermediateDirectories: false)
        XCTAssertThrowsError(try IgnoreRules.install(defaults: "", root: root, folders: [nested]))
        XCTAssertFalse(FileManager.default.fileExists(atPath: nested.appendingPathComponent(".stignore").path))
    }
}
