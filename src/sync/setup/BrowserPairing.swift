import CryptoKit
import Foundation

/// Ephemeral browser handoff over Umbrel's plain-HTTP app page.
///
/// The Mac opens the approval page with a one-time secret in the URL fragment,
/// which never reaches a server. The page returns that secret with the offer
/// through the local `cache://` link. A website that didn't receive the secret
/// can't forge an approval. The secret expires after five minutes and works once.
public struct BrowserPairing {
    public let secret: String
    public let deviceID: String
    public let expires: Date
    private var consumed = false
    /// Shown on the Mac and the approval page. A link carrying someone
    /// else's device shows a different code, so the user never approves it.
    public var code: String { String(deviceID.prefix(7)) }

    public init(deviceID: String, now: Date = .now) {
        self.deviceID = deviceID
        secret = SymmetricKey(size: .bits256).withUnsafeBytes { Data($0).map { String(format: "%02x", $0) }.joined() }
        expires = now.addingTimeInterval(300)
    }

    public func browserURL(host: String, name: String, managingFolders: Bool = false, remembering earlier: PairingOffer? = nil) throws -> URL {
        guard !host.isEmpty, !host.contains(where: { $0.isWhitespace }),
              var url = URLComponents(string: "http://\(host):3453/"),
              url.host == host, url.user == nil, url.password == nil else { throw SetupError.invalidOffer }
        var fragment = URLComponents()
        fragment.queryItems = [URLQueryItem(name: "secret", value: secret), URLQueryItem(name: "deviceID", value: deviceID),
                               URLQueryItem(name: "name", value: String(name.prefix(60))),
                               URLQueryItem(name: "mode", value: managingFolders ? "folders" : "pair"),
                               URLQueryItem(name: "handoff", value: "3"),
                               URLQueryItem(name: "expires", value: String(Int(expires.timeIntervalSince1970 * 1000)))]
        if let hint = earlier?.reconnectHint {
            // If Cache was reinstalled on Umbrel, its new identity reuses these folder IDs.
            fragment.queryItems?.append(URLQueryItem(name: "previous", value: hint.base64EncodedString()
                .replacingOccurrences(of: "+", with: "-").replacingOccurrences(of: "/", with: "_")))
        }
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
              items.filter({ $0.name == "secret" }).count == 1,
              items.filter({ $0.name == "offer" }).count == 1,
              let returned = items.first(where: { $0.name == "secret" })?.value, Self.same(returned, secret),
              let encoded = items.first(where: { $0.name == "offer" })?.value,
              let data = Data(base64Encoded: encoded), data.count <= 65_536 else { throw SetupError.invalidOffer }
        // The offer must also name this Mac; an approval for another device fails here.
        let offer = try PairingOffer.decode(data, for: deviceID)
        consumed = true
        return offer
    }

    /// Compare without returning early, so timing reveals nothing about the secret.
    private static func same(_ a: String, _ b: String) -> Bool {
        let a = Array(a.utf8), b = Array(b.utf8)
        guard a.count == b.count else { return false }
        return zip(a, b).reduce(0) { $0 | ($1.0 ^ $1.1) } == 0
    }
}
