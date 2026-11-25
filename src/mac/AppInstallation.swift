import Foundation

/// Distribution copies must leave the disk image before they can open a session.
struct AppInstallation {
    let required: Bool

    static var current: Self {
        Self(bundleURL: Bundle.main.bundleURL,
             distribution: Bundle.main.object(forInfoDictionaryKey: "CacheDistribution") as? Bool == true,
             home: FileManager.default.homeDirectoryForCurrentUser)
    }

    init(bundleURL: URL, distribution: Bool, home: URL) {
        let bundle = bundleURL.resolvingSymlinksInPath().standardizedFileURL
        let applications = [URL(fileURLWithPath: "/Applications", isDirectory: true),
                            home.resolvingSymlinksInPath().appendingPathComponent("Applications", isDirectory: true)]
        let installed = applications.contains { root in
            let path = root.standardizedFileURL.pathComponents
            return bundle.pathComponents.count > path.count && bundle.pathComponents.starts(with: path)
        }
        required = distribution && (!installed || bundle.pathExtension != "app")
    }
}
