import AppKit

enum AppIdentity {
    static let publicID = "io.github.traf.cache"
    static let developmentID = "local.cache.mac"

    @MainActor static func anotherCopyIsRunning() -> Bool {
        guard let ownID = Bundle.main.bundleIdentifier, [publicID, developmentID].contains(ownID) else { return false }
        return [publicID, developmentID].flatMap(NSRunningApplication.runningApplications(withBundleIdentifier:))
            .contains { $0.processIdentifier != ProcessInfo.processInfo.processIdentifier && !$0.isTerminated }
    }

    static func host(defaults: UserDefaults = .standard, bundleID: String? = Bundle.main.bundleIdentifier,
                     legacyDomain: String = developmentID) -> String {
        let current = defaults.string(forKey: "umbrelHost")
        let legacy = bundleID == publicID ? defaults.persistentDomain(forName: legacyDomain)?["umbrelHost"] as? String : nil
        for value in [current, legacy].compactMap({ $0 }) where !value.isEmpty && value.count <= 253 {
            if value.allSatisfy({ $0.isASCII && ($0.isLetter || $0.isNumber || $0 == "." || $0 == "-") }) { return value }
        }
        return "umbrel.local"
    }
}
