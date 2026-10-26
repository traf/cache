import Darwin
import XCTest
@testable import CacheCore

final class SetupEngineTests: XCTestCase {
    @MainActor
    func testPrivateIdentityAndOwnedProcessLifecycle() async throws {
        guard ProcessInfo.processInfo.environment["CACHE_RUN_SETUP_LAB"] == "1" else {
            throw XCTSkip("Opt in with CACHE_RUN_SETUP_LAB=1; creates a disposable loopback-only engine.")
        }
        let repository = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
        let executable = repository.appendingPathComponent(".build/engine/syncthing")
        let provenance = try JSONSerialization.jsonObject(with: Data(contentsOf: repository.appendingPathComponent(".build/engine/provenance.json"))) as! [String: Any]
        let checksum = try XCTUnwrap(provenance["binarySHA256"] as? String)
        let root = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent().appendingPathComponent(".build/fixtures", isDirectory: true).appendingPathComponent("cache-native-" + UUID().uuidString)
        try FileManager.default.createDirectory(at: root, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: root) }
        let home = root.appendingPathComponent("engine")
        let port = try unusedPort()
        let identity = try await EngineBootstrap.create(executable: executable, sha256: checksum, home: home, port: port)
        XCTAssertTrue(PairingOffer.validDeviceID(identity.deviceID))
        XCTAssertFalse(identity.apiKey.isEmpty)
        let configFile = home.appendingPathComponent("config.xml")
        let document = try XMLDocument(contentsOf: configFile, options: .nodeLoadExternalEntitiesNever)
        let config = try XCTUnwrap(document.rootElement())
        XCTAssertTrue(config.elements(forName: "folder").isEmpty)
        XCTAssertEqual(config.elements(forName: "gui").first?.elements(forName: "address").first?.stringValue, "127.0.0.1:\(port)")
        XCTAssertEqual((try FileManager.default.attributesOfItem(atPath: configFile.path)[.posixPermissions] as? NSNumber)?.intValue, 0o600)
        XCTAssertThrowsError(try EngineBootstrap.identity(at: home, expectedID: "wrong-device"))
        // All network behavior is isolated before the first serve process starts.
        let options = try XCTUnwrap(config.elements(forName: "options").first)
        for name in ["globalAnnounceEnabled", "localAnnounceEnabled", "relaysEnabled", "natEnabled", "crashReportingEnabled"] {
            options.elements(forName: name).first?.stringValue = "false"
        }
        options.elements(forName: "listenAddress").forEach { $0.detach() }
        options.addChild(XMLElement(name: "listenAddress", stringValue: "tcp://127.0.0.1:0"))
        try document.xmlData.write(to: configFile)
        let process = EngineProcess()
        let admin = try EngineAdmin(port: port, apiKey: identity.apiKey)
        do {
            try process.start(executable: executable, expectedSHA256: checksum, home: home, adminPort: port)
            try await awaitIdentity(admin, id: identity.deviceID)
            XCTAssertThrowsError(try process.start(executable: executable, expectedSHA256: checksum, home: home, adminPort: port))
            await process.stop()
            XCTAssertFalse(process.isRunning)
            try process.start(executable: executable, expectedSHA256: checksum, home: home, adminPort: port)
            try await awaitIdentity(admin, id: identity.deviceID)
            await process.stop()
            XCTAssertFalse(process.isRunning)
            XCTAssertEqual(try EngineBootstrap.identity(at: home, expectedID: identity.deviceID).deviceID, identity.deviceID)
        } catch {
            await process.stop()
            throw error
        }
    }

    @MainActor private func awaitIdentity(_ admin: EngineAdmin, id: String) async throws {
        for _ in 0..<80 {
            if let data = try? await admin.request("system/status"),
               let value = try JSONSerialization.jsonObject(with: data) as? [String: Any], value["myID"] as? String == id { return }
            try await Task.sleep(for: .milliseconds(100))
        }
        XCTFail("Disposable engine did not become ready")
        throw SetupError.notReady
    }

    private func unusedPort() throws -> UInt16 {
        let descriptor = socket(AF_INET, SOCK_STREAM, 0)
        guard descriptor >= 0 else { throw SetupError.notReady }
        defer { close(descriptor) }
        var address = sockaddr_in()
        address.sin_family = sa_family_t(AF_INET)
        address.sin_addr.s_addr = inet_addr("127.0.0.1")
        var length = socklen_t(MemoryLayout<sockaddr_in>.size)
        let result = withUnsafeMutablePointer(to: &address) { pointer in
            pointer.withMemoryRebound(to: sockaddr.self, capacity: 1) {
                guard Darwin.bind(descriptor, $0, length) == 0 else { return Int32(-1) }
                return getsockname(descriptor, $0, &length)
            }
        }
        guard result == 0 else { throw SetupError.notReady }
        return UInt16(bigEndian: address.sin_port)
    }
}
