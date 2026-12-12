import CacheCore
import Foundation

/// Local design preview for development builds only: `cache run --preview`.
///
/// Shows an available update and extra sample folders so screens that depend on live state
/// can be checked on this Mac. Nothing is downloaded, installed, synced or written.
enum Preview {
    static let enabled = Bundle.main.bundleIdentifier == AppIdentity.developmentID
        && CommandLine.arguments.contains("--preview")
    static let version = "9.9"
    static let folders = ["Preview one", "Preview two", "Preview three"].map {
        FolderSnapshot(id: "preview-" + $0, name: $0, localURL: URL(fileURLWithPath: NSTemporaryDirectory()), phase: .upToDate)
    }
}
