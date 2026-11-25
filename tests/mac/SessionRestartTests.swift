import Darwin
import XCTest
import CacheCore
@testable import CacheApp

/// Real restore paths over disposable, loopback-only Syncthing state.
@MainActor
final class SessionRestartTests: XCTestCase {
    func testRestartPreservesFilesSelectionMarkersAndIdentityAfterDeviceRenumbering() async throws {
        let fixture = try await fixture()
        defer { try? FileManager.default.removeItem(at: fixture.root) }
        var saved = try readRecord(fixture.session)
        var anchors = try JSONSerialization.jsonObject(with: JSONEncoder().encode(saved.folderIdentities)) as! [String: [String: Any]]
        for id in anchors.keys { anchors[id]!["volume"] = 1 }
        saved.folderIdentities = try JSONDecoder().decode([String: FolderCatalog.Identity].self, from: JSONSerialization.data(withJSONObject: anchors))
        fixture.session.record = saved
        try fixture.session.persist()
        let before = try preservedFiles(fixture.root)
        do {
            for _ in 0..<2 {
                try await fixture.session.restore()
                XCTAssertTrue(fixture.session.isRunning)
                XCTAssertEqual(fixture.session.record.deviceID, saved.deviceID)
                XCTAssertEqual(fixture.session.selected, saved.selected)
                XCTAssertEqual(fixture.session.record.retained, saved.retained)
                let config = try await fixture.session.object("config")
                let folders = try XCTUnwrap(config["folders"] as? [[String: Any]])
                XCTAssertEqual(folders.filter { $0["paused"] as? Bool == true }.count, 1)
                let stopped = await fixture.session.stop()
                XCTAssertTrue(stopped)
            }
            XCTAssertEqual(try preservedFiles(fixture.root), before)
        } catch { _ = await fixture.session.stop(); throw error }
    }

    func testLegacyUpgradeKeepsExactRecoveryCopyBeforeStarting() async throws {
        let fixture = try await fixture()
        defer { try? FileManager.default.removeItem(at: fixture.root) }
        let original = try legacyRecord(fixture.session, renumbered: false)
        let before = try preservedFiles(fixture.root)
        do {
            try await fixture.session.restore()
            XCTAssertTrue(fixture.session.record.folderIdentities!.values.allSatisfy { $0.volumeUUID != nil })
            let stopped = await fixture.session.stop()
            XCTAssertTrue(stopped)
            let recovery = try FileManager.default.contentsOfDirectory(at: fixture.session.directory.appendingPathComponent("recovery"), includingPropertiesForKeys: nil)
            XCTAssertEqual(recovery.count, 1)
            XCTAssertEqual(try Data(contentsOf: recovery[0]), original)
            XCTAssertEqual(try preservedFiles(fixture.root), before)
        } catch { _ = await fixture.session.stop(); throw error }
    }

    func testUncertainLegacyVolumeStopsWithoutChangingAnyState() async throws {
        let fixture = try await fixture()
        defer { try? FileManager.default.removeItem(at: fixture.root) }
        let original = try legacyRecord(fixture.session, renumbered: true)
        let before = try preservedFiles(fixture.root)
        let config = try Data(contentsOf: fixture.session.home.appendingPathComponent("config.xml"))
        do {
            try await fixture.session.restore()
            _ = await fixture.session.stop()
            XCTFail("An unverifiable legacy volume must not start")
        } catch SetupError.unsafeConfiguration { }
        XCTAssertFalse(fixture.session.isRunning)
        XCTAssertEqual(try Data(contentsOf: fixture.session.directory.appendingPathComponent("session.json")), original)
        XCTAssertEqual(try Data(contentsOf: fixture.session.home.appendingPathComponent("config.xml")), config)
        XCTAssertEqual(try preservedFiles(fixture.root), before)
        XCTAssertFalse(FileManager.default.fileExists(atPath: fixture.session.directory.appendingPathComponent("recovery").path))
    }

    func testRecoveryWriteFailurePreservesStateAcrossRetries() async throws {
        let fixture = try await fixture()
        defer { try? FileManager.default.removeItem(at: fixture.root) }
        let original = try legacyRecord(fixture.session, renumbered: false)
        let before = try preservedFiles(fixture.root)
        let recovery = fixture.session.directory.appendingPathComponent("recovery")
        let obstruction = Data("existing recovery material".utf8)
        try obstruction.write(to: recovery)
        for _ in 0..<2 {
            do {
                try await fixture.session.restore()
                _ = await fixture.session.stop()
                XCTFail("A failed recovery copy must prevent migration and startup")
            } catch { }
            XCTAssertFalse(fixture.session.isRunning)
            XCTAssertEqual(try Data(contentsOf: fixture.session.directory.appendingPathComponent("session.json")), original)
            XCTAssertEqual(try preservedFiles(fixture.root), before)
            XCTAssertEqual(try Data(contentsOf: recovery), obstruction)
        }
    }

    private func readRecord(_ session: EngineSession) throws -> EngineSession.Record {
        try JSONDecoder().decode(EngineSession.Record.self, from: Data(contentsOf: session.directory.appendingPathComponent("session.json")))
    }

    private func legacyRecord(_ session: EngineSession, renumbered: Bool) throws -> Data {
        let file = session.directory.appendingPathComponent("session.json")
        var data = try JSONSerialization.jsonObject(with: Data(contentsOf: file)) as! [String: Any]
        var anchors = data["folderIdentities"] as! [String: [String: Any]]
        for id in anchors.keys {
            anchors[id]!.removeValue(forKey: "volumeUUID")
            if renumbered { anchors[id]!["volume"] = 1 }
        }
        data["folderIdentities"] = anchors
        let bytes = try JSONSerialization.data(withJSONObject: data, options: [.sortedKeys])
        try bytes.write(to: file)
        return bytes
    }

    private func preservedFiles(_ root: URL) throws -> [String: Data] {
        var result: [String: Data] = [:]
        let encoder = JSONEncoder()
        encoder.outputFormatting = [.sortedKeys]
        for name in ["Sync/engine/cert.pem", "Sync/engine/key.pem", "Cache/documents/file.txt", "Cache/paused/file.txt",
                     "Cache/documents/.stversions/retained.txt", "Cache/paused/.stversions/retained.txt"] {
            result[name] = try Data(contentsOf: root.appendingPathComponent(name))
        }
        for name in ["Cache/documents", "Cache/paused", "Cache/documents/.stfolder", "Cache/paused/.stfolder"] {
            let url = root.appendingPathComponent(name)
            result[name] = try encoder.encode(FolderCatalog.Identity.read(url))
            let attributes = try FileManager.default.attributesOfItem(atPath: url.path)
            result[name + ":permissions"] = Data(String((attributes[.posixPermissions] as! NSNumber).intValue).utf8)
        }
        return result
    }

    private func fixture() async throws -> (root: URL, session: EngineSession) {
        guard ProcessInfo.processInfo.environment["CACHE_RUN_SETUP_LAB"] == "1" else {
            throw XCTSkip("Opt in with CACHE_RUN_SETUP_LAB=1; disposable loopback-only engines.")
        }
        let repository = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
        let executable = repository.appendingPathComponent(".build/engine/syncthing")
        let provenance = try JSONSerialization.jsonObject(with: Data(contentsOf: repository.appendingPathComponent(".build/engine/provenance.json"))) as! [String: Any]
        let checksum = try XCTUnwrap(provenance["binarySHA256"] as? String)
        let root = repository.appendingPathComponent(".build/fixtures/restart-" + UUID().uuidString)
        let directory = root.appendingPathComponent("Sync")
        let local = root.appendingPathComponent("Cache")
        let port = try unusedPort()
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true, attributes: [.posixPermissions: 0o700])
        let session = EngineSession(directory: directory, localRoot: local, executable: executable, checksum: checksum, port: port)
        let process = EngineProcess()
        do {
            let identity = try await EngineBootstrap.create(executable: executable, sha256: checksum, home: session.home, port: port)
            let peerHome = root.appendingPathComponent("peer")
            let peer = try await EngineBootstrap.create(executable: executable, sha256: checksum, home: peerHome, port: try unusedPort())
            let configFile = session.home.appendingPathComponent("config.xml")
            let document = try XMLDocument(contentsOf: configFile, options: .nodeLoadExternalEntitiesNever)
            let config = try XCTUnwrap(document.rootElement())
            let options = try XCTUnwrap(config.elements(forName: "options").first)
            for name in ["globalAnnounceEnabled", "localAnnounceEnabled", "relaysEnabled", "natEnabled", "crashReportingEnabled"] {
                options.elements(forName: name).first?.stringValue = "false"
            }
            options.elements(forName: "listenAddress").forEach { $0.detach() }
            options.addChild(XMLElement(name: "listenAddress", stringValue: "tcp://127.0.0.1:0"))
            let device = try XMLElement(xmlString: "<device id=\"\(peer.deviceID)\"><address>tcp://127.0.0.1:1</address></device>")
            config.addChild(device)
            let prefix = "cache-" + UUID().uuidString.lowercased() + "-"
            var folders: [[String: Any]] = []
            for (index, name) in ["documents", "paused"].enumerated() {
                let id = prefix + String(index + 1)
                let path = local.appendingPathComponent(name)
                try FileManager.default.createDirectory(at: path.appendingPathComponent(".stversions"), withIntermediateDirectories: true)
                try Data("original \(name)".utf8).write(to: path.appendingPathComponent("file.txt"))
                try Data("saved incoming version".utf8).write(to: path.appendingPathComponent(".stversions/retained.txt"))
                let folder = XMLElement(name: "folder")
                for (key, value) in ["id": id, "path": path.path, "type": "sendreceive"] {
                    folder.addAttribute(XMLNode.attribute(withName: key, stringValue: value) as! XMLNode)
                }
                folder.addChild(XMLElement(name: "markerName", stringValue: ".stfolder"))
                for deviceID in [identity.deviceID, peer.deviceID] {
                    folder.addChild(try XMLElement(xmlString: "<device id=\"\(deviceID)\"/>"))
                }
                config.addChild(folder)
                folders.append(["id": id, "name": name])
            }
            try document.xmlData.write(to: configFile)
            let admin = try EngineAdmin(port: port, apiKey: identity.apiKey)
            try process.start(executable: executable, expectedSHA256: checksum, home: session.home, adminPort: port)
            var ready = false
            for _ in 0..<100 {
                if (try? await admin.request("system/status")) != nil,
                   ["documents", "paused"].allSatisfy({ FileManager.default.fileExists(atPath: local.appendingPathComponent($0 + "/.stfolder").path) }) {
                    ready = true; break
                }
                try await Task.sleep(for: .milliseconds(100))
            }
            guard ready else { throw SetupError.notReady }
            await process.stop()
            guard !process.isRunning else { throw SetupError.failedToStop }
            let stoppedConfig = try XMLDocument(contentsOf: configFile, options: .nodeLoadExternalEntitiesNever)
            let paused = try XCTUnwrap(stoppedConfig.rootElement()?.elements(forName: "folder").last)
            paused.elements(forName: "paused").forEach { $0.detach() }
            paused.addChild(XMLElement(name: "paused", stringValue: "true"))
            try stoppedConfig.xmlData.write(to: configFile)
            session.record.deviceID = identity.deviceID
            session.record.offer = try PairingOffer.decode(JSONSerialization.data(withJSONObject: [
                "format": "cache-pairing", "version": 1, "deviceID": peer.deviceID, "deviceName": "Fixture",
                "macDeviceID": identity.deviceID, "folders": folders]), for: identity.deviceID)
            session.record.selected = [folders[0]["id"] as! String]
            session.record.retained = Set(folders.map { $0["id"] as! String })
            session.record.selectionConfirmed = true
            session.record.folderIdentities = try Dictionary(uniqueKeysWithValues: folders.map {
                ($0["id"] as! String, try FolderCatalog.Identity.read(local.appendingPathComponent($0["name"] as! String)))
            })
            try session.persist()
            return (root, session)
        } catch {
            await process.stop()
            if !process.isRunning { try? FileManager.default.removeItem(at: root) }
            throw error
        }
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
