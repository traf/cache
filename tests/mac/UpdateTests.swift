import XCTest
@testable import CacheApp
import Sparkle

@MainActor
final class UpdateTests: XCTestCase {
    func testTerminationWaitsForStopAndCanRetryAFailure() async {
        let gate = AppTermination()
        XCTAssertTrue(gate.begin())
        XCTAssertFalse(gate.begin())
        var finished = false
        let failed = await gate.finish {
            XCTAssertTrue(gate.pending)
            await Task.yield()
            finished = true
            return false
        }
        XCTAssertTrue(finished)
        XCTAssertFalse(failed)
        XCTAssertFalse(gate.pending)
        XCTAssertTrue(gate.begin())
        let ready = await gate.finish { true }
        XCTAssertTrue(ready)
        XCTAssertFalse(gate.pending)
    }

    func testUpdateCallbacksAreConsumedOnceAndCannotSurviveADismissal() {
        let driver = UpdateDriver()
        var cancelled = 0
        driver.showDownloadInitiated { cancelled += 1 }
        driver.performAction(); driver.performAction()
        XCTAssertEqual(cancelled, 1)
        driver.showDownloadInitiated { cancelled += 1 }
        driver.dismissUpdateInstallation()
        driver.performAction()
        XCTAssertEqual(cancelled, 1)
    }

    func testPreparingAndTerminatedStatesCannotTriggerAnInstallAgain() {
        let driver = UpdateDriver()
        driver.showDownloadDidStartExtractingUpdate()
        XCTAssertFalse(driver.canPerformAction)
        var retries = 0
        driver.showInstallingUpdate(withApplicationTerminated: true) { retries += 1 }
        driver.performAction()
        XCTAssertEqual(retries, 0)
    }

    func testBackgroundChecksStaySilentAndOneClickInstalls() {
        let driver = UpdateDriver()
        var presented = 0
        driver.present = { presented += 1 }
        driver.idle()
        driver.showUpdaterError(NSError(domain: "offline", code: 1)) {}
        XCTAssertEqual(presented, 0, "a failed background check never opens the panel")
        XCTAssertEqual(driver.phase, .idle)

        var choices: [SPUUserUpdateChoice] = []
        driver.offer("0.3.0") { choices.append($0) }
        XCTAssertEqual(presented, 0, "a background find waits quietly in the panel")
        XCTAssertTrue(driver.offersUpdate)
        XCTAssertEqual(driver.availableVersion, "0.3.0")
        driver.install()
        XCTAssertEqual(choices, [.install])
        XCTAssertFalse(driver.offersUpdate)
        driver.showReady { choices.append($0) }
        XCTAssertEqual(choices, [.install, .install], "no second confirmation after the user's click")
    }

    func testDownloadProgressToleratesChangingLengthAndOverflow() {
        let driver = UpdateDriver()
        driver.showDownloadInitiated {}
        driver.showDownloadDidReceiveData(ofLength: 15)
        XCTAssertNil(driver.progress)
        driver.showDownloadDidReceiveExpectedContentLength(10)
        XCTAssertEqual(driver.progress, 1)
        driver.showDownloadDidReceiveData(ofLength: UInt64.max)
        XCTAssertEqual(driver.progress, 1)
        driver.showExtractionReceivedProgress(.nan)
        XCTAssertNil(driver.progress)
    }

    func testUpdatesUseAnArchitectureFeedAndRejectUntrustedURLs() {
        let feed = AppUpdater.architectureFeed("https://example.com/releases/appcast.xml")
        XCTAssertTrue(feed == "https://example.com/releases/appcast-arm64.xml" || feed == "https://example.com/releases/appcast-x86_64.xml")
        for value in ["http://example.com/appcast.xml", "https://user@example.com/appcast.xml", "https://example.com/appcast.xml?token=private"] {
            XCTAssertNil(AppUpdater.architectureFeed(value))
        }
    }

    func testPublicIdentityReadsOnlyTheLegacyHostPreference() {
        let name = "CacheFixture-" + UUID().uuidString
        let legacy = name + "-legacy"
        let defaults = UserDefaults(suiteName: name)!
        defer { defaults.removePersistentDomain(forName: name); defaults.removePersistentDomain(forName: legacy) }
        defaults.setPersistentDomain(["umbrelHost": "fixture.local", "privateValue": "leave in place"], forName: legacy)
        XCTAssertEqual(AppIdentity.host(defaults: defaults, bundleID: AppIdentity.publicID, legacyDomain: legacy), "fixture.local")
        XCTAssertNil(defaults.string(forKey: "privateValue"))
        defaults.set("new-fixture.local", forKey: "umbrelHost")
        XCTAssertEqual(AppIdentity.host(defaults: defaults, bundleID: AppIdentity.publicID, legacyDomain: legacy), "new-fixture.local")
        XCTAssertEqual(defaults.persistentDomain(forName: legacy)?["privateValue"] as? String, "leave in place")
    }
}
