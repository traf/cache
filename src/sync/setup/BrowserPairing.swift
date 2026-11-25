import CryptoKit
import Foundation

/// Ephemeral browser handoff. The secret remains in a URL fragment and this process only.
public struct BrowserPairing {
    public let secret: String
    public let requestID: String
    public let deviceID: String
    public let expires: Date
    private var consumed = false
    /// Shown on the Mac and the approval page. A link carrying someone
    /// else's device shows a different code, so the user never approves it.
    public var code: String { String(deviceID.prefix(7)) }

    public init(deviceID: String, now: Date = .now) {
        self.deviceID = deviceID
        secret = SymmetricKey(size: .bits256).withUnsafeBytes { Data($0).map { String(format: "%02x", $0) }.joined() }
        requestID = SHA256.hash(data: Data(secret.utf8)).map { String(format: "%02x", $0) }.joined()
        expires = now.addingTimeInterval(300)
    }

    public func browserURL(host: String, name: String, managingFolders: Bool = false) throws -> URL {
        guard !host.isEmpty, !host.contains(where: { $0.isWhitespace }),
              var url = URLComponents(string: "https://\(host):3453/"),
              url.host == host, url.user == nil, url.password == nil else { throw SetupError.invalidOffer }
        var fragment = URLComponents()
        fragment.queryItems = [URLQueryItem(name: "secret", value: secret), URLQueryItem(name: "deviceID", value: deviceID),
                               URLQueryItem(name: "name", value: String(name.prefix(60))),
                               URLQueryItem(name: "mode", value: managingFolders ? "folders" : "pair"),
                               URLQueryItem(name: "handoff", value: "2"),
                               URLQueryItem(name: "expires", value: String(Int(expires.timeIntervalSince1970 * 1000)))]
        url.percentEncodedFragment = fragment.percentEncodedQuery
        guard let result = url.url else { throw SetupError.invalidOffer }
        return result
    }

    /// Authenticate and consume one browser approval, bound to this pending Mac request.
    public mutating func redeem(_ url: URL, now: Date = .now) throws -> PairingOffer {
        guard !consumed, now < expires, url.absoluteString.count < 100_000, url.scheme == "cache", url.host == "pair",
              let parts = URLComponents(url: url, resolvingAgainstBaseURL: false),
              parts.user == nil, parts.password == nil, parts.port == nil,
              parts.path.isEmpty, parts.fragment == nil,
              let items = parts.queryItems, items.count == 2,
              items.filter({ $0.name == "request" }).count == 1,
              items.filter({ $0.name == "packet" }).count == 1,
              items.first(where: { $0.name == "request" })?.value == requestID,
              let encoded = items.first(where: { $0.name == "packet" })?.value,
              let data = Data(base64Encoded: encoded), data.count <= 65_536 else { throw SetupError.invalidOffer }
        do {
            let key = SymmetricKey(data: SHA256.hash(data: Data((secret + ":cache-handoff-v2").utf8)))
            let plaintext = try AES.GCM.open(AES.GCM.SealedBox(combined: data), using: key)
            let offer = try PairingOffer.decode(plaintext, for: deviceID)
            consumed = true
            return offer
        } catch { throw SetupError.invalidOffer }
    }
}
