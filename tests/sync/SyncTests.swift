import XCTest
@testable import CacheCore

final class SyncTests: XCTestCase {
    func testSelectionDefaultsToNothingAndNeverAddsMovies() throws {
        let documents = FolderMapping(id: "documents", name: "Documents", localURL: URL(fileURLWithPath: "/tmp/Documents"))
        let movies = FolderMapping(id: "movies", name: "Movies", localURL: URL(fileURLWithPath: "/tmp/Movies"))
        XCTAssertTrue(try FolderSelection().selected(from: [documents, movies]).isEmpty)
        let selection = FolderSelection(ids: ["documents"])
        XCTAssertEqual(try selection.selected(from: [documents, movies]), [documents])
        XCTAssertThrowsError(try FolderSelection(ids: ["ungranted"]).selected(from: [documents, movies]))
        let restored = try JSONDecoder().decode(FolderSelection.self, from: JSONEncoder().encode(selection))
        XCTAssertEqual(restored, selection)
    }

    func testUnknownAndStaleNeverMeanUpToDate() {
        let folder = FolderSnapshot(id: "a", name: "A", localURL: URL(fileURLWithPath: "/tmp/a"), phase: .upToDate)
        XCTAssertEqual(SyncSnapshot(deviceName: "Umbrel", connection: .unknown, folders: [folder]).phase(), .checking)
        XCTAssertEqual(SyncSnapshot(deviceName: "Umbrel", connection: .direct, folders: []).phase(), .checking)
        XCTAssertEqual(SyncSnapshot(sampledAt: .now.addingTimeInterval(-60), deviceName: "Umbrel", connection: .direct, folders: [folder]).phase(), .checking)
    }

    func testPendingWorkAndOfflineAreNotUpToDate() {
        let folder = FolderSnapshot(id: "a", name: "A", localURL: URL(fileURLWithPath: "/tmp/a"), phase: .upToDate, pendingItems: 1)
        XCTAssertEqual(SyncSnapshot(deviceName: "Umbrel", connection: .direct, folders: [folder]).phase(), .syncing)
        XCTAssertEqual(SyncSnapshot(deviceName: "Umbrel", connection: .disconnected, folders: [folder]).phase(), .offline)
        XCTAssertEqual(SyncSnapshot(deviceName: "Umbrel", connection: .direct, folders: [folder], paused: true).phase(), .paused)
    }

    func testConnectionClassification() {
        XCTAssertEqual(ConnectionKind(connected: true, type: "relay-client"), .relay)
        XCTAssertEqual(ConnectionKind(connected: true, type: "quic-server"), .direct)
        XCTAssertEqual(ConnectionKind(connected: false, type: "tcp-client"), .disconnected)
        XCTAssertEqual(ConnectionKind(connected: true, type: "future-protocol"), .unknown)
    }

    func testOverlappingAndSymlinkedRootsAreRejected() throws {
        let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: root.appendingPathComponent("files"), withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: root) }
        try FileManager.default.createSymbolicLink(at: root.appendingPathComponent("alias"), withDestinationURL: root.appendingPathComponent("files"))
        let engine = root.appendingPathComponent("engine")
        XCTAssertThrowsError(try FolderSafety.validate(roots: [root.appendingPathComponent("files"), root.appendingPathComponent("alias")], engineHome: engine))
        XCTAssertThrowsError(try FolderSafety.validate(roots: [root], engineHome: engine))
        XCTAssertNoThrow(try FolderSafety.validate(roots: [root.appendingPathComponent("files"), root.appendingPathComponent("files-2")], engineHome: engine))
    }

    func testPreflightRequiresCapacityAndInformedMerge() {
        XCTAssertThrowsError(try FolderSafety.preflight(remoteBytes: 1, availableBytes: nil, bothPopulated: false, mergeConfirmed: false))
        XCTAssertThrowsError(try FolderSafety.preflight(remoteBytes: 1, availableBytes: 10, bothPopulated: false, mergeConfirmed: false))
        XCTAssertThrowsError(try FolderSafety.preflight(remoteBytes: 1, availableBytes: 10_000_000_000, bothPopulated: true, mergeConfirmed: false))
        XCTAssertNoThrow(try FolderSafety.preflight(remoteBytes: 1, availableBytes: 10_000_000_000, bothPopulated: true, mergeConfirmed: true))
    }

    func testAdminEndpointMustBeLiteralLoopback() throws {
        for url in ["http://192.0.2.2:8384", "https://example.com:8384", "http://localhost:8384", "http://127.0.0.1:8384/?key=secret", "http://user@127.0.0.1:8384", "http://127.0.0.1:0", "http://127.0.0.1:65536"] {
            XCTAssertThrowsError(try SyncthingAdapter(baseURL: URL(string: url)!, apiKey: "key", peerID: "peer", peerName: "Umbrel", mappings: []))
            XCTAssertThrowsError(try EngineAdmin(baseURL: URL(string: url)!, apiKey: "key"))
        }
        XCTAssertThrowsError(try SyncthingAdapter(baseURL: URL(string: "http://127.0.0.1:8384")!, apiKey: "", peerID: "peer", peerName: "Umbrel", mappings: []))
    }

    func testSharedAdminRejectsUnsafeRoutesBeforeSendingCredentials() async throws {
        let transport = StubTransport(responses: [:])
        let admin = try EngineAdmin(port: 8384, apiKey: "private-key", transport: transport)
        for route in ["../system/status", "/system/status", "http://example.com"] {
            do {
                _ = try await admin.request(route)
                XCTFail("Unsafe route was accepted")
            } catch { XCTAssertEqual(error as? EngineError, .unsafeEndpoint) }
        }
        let requests = await transport.requests
        XCTAssertTrue(requests.isEmpty)
        XCTAssertThrowsError(try EngineAdmin(port: 8384, apiKey: "key\r\nInjected: value"))
    }

    func testAdapterAuthenticatesAndScopesPauseToPeer() async throws {
        let transport = StubTransport(responses: ["/rest/system/pause": "{}", "/rest/events": "[{\"id\":7,\"type\":\"StateChanged\",\"time\":\"2026-10-19T00:00:00Z\"}]"])
        let adapter = try adapter(transport: transport)
        try await adapter.setPaused(true)
        let events = try await adapter.events(since: 6)
        XCTAssertEqual(events.first?.id, 7)
        let requests = await transport.requests
        XCTAssertEqual(requests[0].httpMethod, "POST")
        XCTAssertEqual(requests[0].value(forHTTPHeaderField: "X-API-Key"), "test-key")
        XCTAssertEqual(URLComponents(url: requests[0].url!, resolvingAgainstBaseURL: false)?.queryItems, [URLQueryItem(name: "device", value: "peer")])
        XCTAssertTrue(requests[1].url!.absoluteString.contains("since=6"))
        XCTAssertGreaterThan(requests[1].timeoutInterval, 20, "The shared client must not cut off event long-polling")
    }

    func testRemotePendingChangesPreventFalseSuccessAndConflictsSurface() async throws {
        let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: root, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: root) }
        let config = String(data: try JSONSerialization.data(withJSONObject: [["id":"a", "path":root.path, "paused":false, "devices":[["deviceID":"peer"]]]]), encoding: .utf8)!
        let transport = StubTransport(responses: [
            "/rest/system/connections": "{\"connections\":{\"peer\":{\"connected\":true,\"paused\":false,\"type\":\"relay-client\",\"inBytesTotal\":100,\"outBytesTotal\":50}}}",
            "/rest/config/folders": config,
            "/rest/db/status": "{\"state\":\"idle\",\"globalBytes\":100,\"needBytes\":0,\"needTotalItems\":0,\"pullErrors\":0,\"sequence\":1}",
            "/rest/db/completion": "{\"completion\":90,\"needBytes\":10,\"needItems\":1,\"remoteState\":\"valid\"}"
        ])
        let adapter = try adapter(transport: transport, mappings: [FolderMapping(id: "a", name: "A", localURL: root)])
        let pending = try await adapter.snapshot()
        XCTAssertEqual(pending.phase(), .syncing)
        XCTAssertEqual(pending.connection, .relay)
        try Data("competing edit".utf8).write(to: root.appendingPathComponent("notes.sync-conflict-20261019-120000-ABCDEFG.txt"))
        // Unchanged index: the costly folder walk is skipped and the earlier result stands.
        let unchanged = try await adapter.snapshot()
        XCTAssertEqual(unchanged.folders[0].issues.count, 0)
        // Syncthing indexes the new conflict copy, advancing the sequence.
        await transport.set("/rest/db/status", "{\"state\":\"idle\",\"globalBytes\":100,\"needBytes\":0,\"needTotalItems\":0,\"pullErrors\":0,\"sequence\":2}")
        let conflict = try await adapter.snapshot()
        XCTAssertEqual(conflict.phase(), .needsAttention)
        XCTAssertEqual(conflict.folders[0].issues.count, 1)
    }

    @MainActor
    func testCoordinatorNeverTurnsErrorsIntoSuccess() async {
        let coordinator = SyncCoordinator(engine: FailingEngine())
        await coordinator.refresh()
        XCTAssertEqual(coordinator.phase, .needsAttention)
        XCTAssertNil(coordinator.lastSuccessfulSync)
        XCTAssertNotNil(coordinator.error)
    }

    @MainActor
    func testManyLocalDeletionsRaiseANoticeButAFewDoNot() async throws {
        let few = SyncCoordinator(engine: DeletingEngine(count: SyncCoordinator.massDeletionThreshold - 1))
        let many = SyncCoordinator(engine: DeletingEngine(count: SyncCoordinator.massDeletionThreshold + 20))
        few.start(); many.start()
        defer { few.stopMonitoring(); many.stopMonitoring() }
        for _ in 0..<60 where many.massDeletions.isEmpty { try await Task.sleep(for: .milliseconds(50)) }
        XCTAssertEqual(many.massDeletions, ["photos": SyncCoordinator.massDeletionThreshold + 20])
        XCTAssertEqual(few.massDeletions, [:])
    }

    private func adapter(transport: any HTTPTransport, mappings: [FolderMapping] = []) throws -> SyncthingAdapter {
        try SyncthingAdapter(baseURL: URL(string: "http://127.0.0.1:8384")!, apiKey: "test-key", peerID: "peer", peerName: "Umbrel", mappings: mappings, transport: transport)
    }
}

private actor StubTransport: HTTPTransport {
    var responses: [String: String]
    var requests: [URLRequest] = []
    init(responses: [String: String]) { self.responses = responses }
    func set(_ path: String, _ json: String) { responses[path] = json }
    func send(_ request: URLRequest) async throws -> (Data, Int) {
        requests.append(request)
        guard let json = responses[request.url!.path] else { return (Data(), 404) }
        return (Data(json.utf8), 200)
    }
}

private struct FailingEngine: EngineClient {
    func snapshot() async throws -> SyncSnapshot { throw EngineError.http(503) }
    func setPaused(_ paused: Bool) async throws { throw EngineError.http(503) }
    func events(since: Int) async throws -> [EngineEvent] { [] }
    func shutdown() async throws {}
}

/// Reports `count` local deletions in one folder once, then nothing.
private actor DeletingEngine: EngineClient {
    let count: Int
    var sent = false
    init(count: Int) { self.count = count }
    func snapshot() async throws -> SyncSnapshot { SyncSnapshot(deviceName: "Umbrel", connection: .direct, folders: []) }
    func setPaused(_ paused: Bool) async throws {}
    func shutdown() async throws {}
    func events(since: Int) async throws -> [EngineEvent] {
        guard !sent else { return [] }
        sent = true
        let time = ISO8601DateFormatter().string(from: Date().addingTimeInterval(1))
        let events = (1...count).map { ["id": $0, "type": "LocalChangeDetected", "time": time,
                                        "data": ["folder": "photos", "action": "deleted"]] as [String: Any] }
        return try JSONDecoder().decode([EngineEvent].self, from: JSONSerialization.data(withJSONObject: events))
    }
}
