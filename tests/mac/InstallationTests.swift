import XCTest
@testable import CacheApp

final class InstallationTests: XCTestCase {
    private let home = URL(fileURLWithPath: "/fixture/home", isDirectory: true)

    func testDistributionRequiresAnApplicationsFolder() {
        for path in ["/Applications/Cache.app", "/Applications/Utilities/Cache.app", "/fixture/home/Applications/Cache.app"] {
            XCTAssertFalse(policy(path).required)
        }
        for path in ["/Volumes/Cache/Cache.app", "/fixture/home/Downloads/Cache.app",
                     "/private/var/AppTranslocation/fixture/Cache.app", "/Applications-other/Cache.app",
                     "/Applications/../Downloads/Cache.app", "/Applications/Cache.zip"] {
            XCTAssertTrue(policy(path).required)
        }
        XCTAssertFalse(AppInstallation(bundleURL: home.appendingPathComponent("code/cache/.build/Cache.app"),
                                       distribution: false, home: home).required)
    }

    func testApplicationsLinkCannotAuthorizeAnExternalBundle() throws {
        let temporary = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: temporary) }
        let downloads = temporary.appendingPathComponent("Downloads", isDirectory: true)
        let app = downloads.appendingPathComponent("Cache.app", isDirectory: true)
        try FileManager.default.createDirectory(at: app, withIntermediateDirectories: true)
        let applications = temporary.appendingPathComponent("Applications", isDirectory: true)
        try FileManager.default.createSymbolicLink(at: applications, withDestinationURL: downloads)
        XCTAssertTrue(AppInstallation(bundleURL: applications.appendingPathComponent("Cache.app"),
                                      distribution: true, home: temporary).required)
    }

    @MainActor
    func testUninstalledLaunchAndRestartNeverOpenOrChangeASession() async throws {
        let temporary = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: temporary) }
        try FileManager.default.createDirectory(at: temporary, withIntermediateDirectories: true)
        let file = temporary.appendingPathComponent("existing-session.json")
        let original = Data("Existing private state must remain untouched.".utf8)
        try original.write(to: file)
        var attempts = 0
        for _ in 0..<2 {
            let model = AppModel(installation: policy("/Volumes/Cache/Cache.app"), makeSession: {
                attempts += 1
                try Data("Unexpected session initialization".utf8).write(to: file)
                throw CocoaError(.fileReadUnknown)
            })
            await model.restoreSession()
            await model.beginSetup()
            await model.connectInBrowser()
            model.selectUmbrel(host: "fixture.local")
            model.receivePairing(URL(string: "cache://connect?host=fixture.local")!)
            await model.setLaunchAtLogin(true)
            XCTAssertEqual(model.setupRequest, 0)
            XCTAssertNil(model.deviceID)
            XCTAssertNil(model.browserPairing)
            XCTAssertNil(model.actionError)
            let stopped = await model.stop()
            XCTAssertTrue(stopped)
            XCTAssertEqual(try Data(contentsOf: file), original)
        }
        XCTAssertEqual(attempts, 0)
    }

    private func policy(_ path: String) -> AppInstallation {
        AppInstallation(bundleURL: URL(fileURLWithPath: path), distribution: true, home: home)
    }
}
