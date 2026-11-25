import Foundation
import Observation
import Sparkle

@MainActor @Observable
final class AppUpdater: NSObject, SPUUpdaterDelegate {
    let driver = UpdateDriver()
    private(set) var enabled = false
    @ObservationIgnored var mayUpdate: () -> Bool = { false }
    @ObservationIgnored private var updater: SPUUpdater?
    @ObservationIgnored private var feed: String?

    override init() {
        super.init()
        driver.check = { [weak self] in self?.check() }
    }

    func start(installation: AppInstallation, bundle: Bundle = .main) {
        guard updater == nil, !installation.required,
              bundle.object(forInfoDictionaryKey: "CacheUpdatesEnabled") as? Bool == true,
              let feed = bundle.object(forInfoDictionaryKey: "SUFeedURL") as? String,
              let architectureFeed = Self.architectureFeed(feed),
              let key = bundle.object(forInfoDictionaryKey: "SUPublicEDKey") as? String,
              Data(base64Encoded: key)?.count == 32 else { return }
        let updater = SPUUpdater(hostBundle: bundle, applicationBundle: bundle, userDriver: driver, delegate: self)
        self.feed = architectureFeed
        do {
            try updater.start()
            // Look once a day in the background. Downloading and installing
            // always waits for the user's click; no system profile is sent.
            updater.automaticallyChecksForUpdates = true
            updater.updateCheckInterval = 86_400
            updater.automaticallyDownloadsUpdates = false
            updater.sendsSystemProfile = false
            self.updater = updater
            enabled = true
            driver.idle()
        } catch {
            driver.showUpdaterError(error, acknowledgement: {})
        }
    }

    func check() {
        guard enabled, let updater, updater.canCheckForUpdates else { return }
        updater.checkForUpdates()
    }

    static func architectureFeed(_ base: String) -> String? {
        guard let url = URL(string: base), url.scheme == "https", url.host != nil,
              url.user == nil, url.password == nil, url.query == nil, url.fragment == nil else { return nil }
        #if arch(arm64)
        let architecture = "arm64"
        #else
        let architecture = "x86_64"
        #endif
        return url.deletingLastPathComponent().appendingPathComponent("appcast-\(architecture).xml").absoluteString
    }

    func feedURLString(for updater: SPUUpdater) -> String? { feed }

    func updater(_ updater: SPUUpdater, mayPerform updateCheck: SPUUpdateCheck) throws {
        guard mayUpdate() else {
            throw NSError(domain: "CacheUpdates", code: 1, userInfo: [NSLocalizedDescriptionKey:
                "Wait for setup or file recovery to finish, then check again."])
        }
    }
}
