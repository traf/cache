import Foundation

/// Browser navigation only. Umbrel owns login; Syncthing owns file recovery.
enum UmbrelPage {
    case recovery, backups, connection

    func url(host: String) -> URL? {
        guard !host.isEmpty, host.allSatisfy({ $0.isASCII && ($0.isLetter || $0.isNumber || $0 == "." || $0 == "-") }) else { return nil }
        var url = URLComponents()
        // Follow Umbrel's default for local dashboards; pairing uses its own HTTPS URL.
        url.scheme = host.lowercased().hasSuffix(".local") ? "http" : "https"
        url.host = host
        switch self {
        case .recovery:
            url.scheme = "https"
            url.port = 3453
            url.path = "/"
            // Older companions still show recovery inline; newer ones open its page.
            url.fragment = "recover"
        case .backups:
            url.path = "/settings/backups/configure"
        case .connection:
            url.scheme = "https"
            url.port = 3453
            url.path = "/connection"
        }
        return url.url
    }
}
