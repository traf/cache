import XCTest
@testable import CacheCore

final class LiveEngineTests: XCTestCase {
    func testDisposableEngineSnapshot() async throws {
        let environment = ProcessInfo.processInfo.environment
        guard let address = environment["CACHE_LAB_URL"], let key = environment["CACHE_LAB_KEY"],
              let peer = environment["CACHE_LAB_PEER"], let path = environment["CACHE_LAB_FILES"] else {
            throw XCTSkip("Run through tests/sync-lab.py with temporary local engines.")
        }
        let adapter = try SyncthingAdapter(baseURL: URL(string: address)!, apiKey: key, peerID: peer, peerName: "Disposable peer",
                                          mappings: [FolderMapping(id: "cache-lab", name: "Lab", localURL: URL(fileURLWithPath: path))])
        let snapshot = try await adapter.snapshot()
        XCTAssertEqual(snapshot.connection, .direct)
        XCTAssertEqual(snapshot.phase(), .needsAttention)
        XCTAssertTrue(snapshot.folders[0].issues.contains { $0.id.contains(".sync-conflict-") })
        let events = try await adapter.events(since: 0)
        XCTAssertFalse(events.isEmpty)
    }
}
