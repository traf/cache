import CryptoKit
import XCTest
@testable import CacheCore

final class BrowserPairingTests: XCTestCase {
    let deviceID = Array(repeating: "AAAAAAA", count: 8).joined(separator: "-")

    func callback(_ request: BrowserPairing, macID: String? = nil, keySecret: String? = nil) throws -> URL {
        let offer: [String: Any] = ["format": "cache-pairing", "version": 1, "deviceID": Array(repeating: "BBBBBBB", count: 8).joined(separator: "-"), "deviceName": "Umbrel", "macDeviceID": macID ?? deviceID,
            "folders": [["id": "cache-64a782d5-9531-43d7-a1ae-5337fdc164e2-1", "name": "Documents", "bytes": 10]]]
        let key = SymmetricKey(data: SHA256.hash(data: Data(((keySecret ?? request.secret) + ":cache-handoff-v2").utf8)))
        let data = try AES.GCM.seal(JSONSerialization.data(withJSONObject: offer), using: key).combined!
        var url = URLComponents(string: "cache://pair")!
        url.queryItems = [.init(name: "request", value: request.requestID), .init(name: "packet", value: data.base64EncodedString())]
        return url.url!
    }

    func testCodeIdentifiesTheRequestingMac() {
        let mine = BrowserPairing(deviceID: "WLAZBNC-FXN4BHE-4MQ3HH7-JH6AE2Z-4ZA2CZK-UVRK57Y-S66DHBD-3ZCPNQU")
        let other = BrowserPairing(deviceID: "AAAAAAA-FXN4BHE-4MQ3HH7-JH6AE2Z-4ZA2CZK-UVRK57Y-S66DHBD-3ZCPNQU")
        XCTAssertEqual(mine.code, "WLAZBNC")
        XCTAssertNotEqual(mine.code, other.code)
    }

    func testApprovalIsSingleUseAndBoundToRequest() throws {
        var request = BrowserPairing(deviceID: deviceID)
        let url = try callback(request)
        var unrelated = BrowserPairing(deviceID: deviceID)
        XCTAssertThrowsError(try unrelated.redeem(url))
        XCTAssertEqual(try request.redeem(url).deviceName, "Umbrel")
        XCTAssertThrowsError(try request.redeem(url))
    }

    func testExpiry() throws {
        let now = Date()
        var request = BrowserPairing(deviceID: deviceID, now: now)
        XCTAssertThrowsError(try request.redeem(callback(request), now: now.addingTimeInterval(300)))
    }

    func testForgedPacketsAndWrongMacCannotAuthorize() throws {
        var request = BrowserPairing(deviceID: deviceID)
        let forged = try callback(request, keySecret: String(repeating: "0", count: 64))
        let wrongMac = try callback(request, macID: Array(repeating: "CCCCCCC", count: 8).joined(separator: "-"))
        XCTAssertThrowsError(try request.redeem(forged))
        XCTAssertThrowsError(try request.redeem(wrongMac))
        // Rejected input must not replace or consume the legitimate pending request.
        XCTAssertEqual(try request.redeem(callback(request)).deviceName, "Umbrel")
    }

    func testMalformedAndTamperedCallbacksAreRejected() throws {
        var request = BrowserPairing(deviceID: deviceID)
        let valid = try callback(request)
        var url = URLComponents(url: valid, resolvingAgainstBaseURL: false)!
        url.queryItems!.append(.init(name: "request", value: request.requestID))
        XCTAssertThrowsError(try request.redeem(url.url!))
        url = URLComponents(url: valid, resolvingAgainstBaseURL: false)!
        var data = Data(base64Encoded: url.queryItems!.first(where: { $0.name == "packet" })!.value!)!
        data[data.count - 1] ^= 1
        url.queryItems = [.init(name: "request", value: request.requestID), .init(name: "packet", value: data.base64EncodedString())]
        XCTAssertThrowsError(try request.redeem(url.url!))
        url = URLComponents(url: valid, resolvingAgainstBaseURL: false)!
        url.host = "connect"
        XCTAssertThrowsError(try request.redeem(url.url!))
    }

    func testSecretOnlyAppearsInVersionedFragment() throws {
        let request = BrowserPairing(deviceID: deviceID)
        let url = try request.browserURL(host: "umbrel.local", name: "My Mac")
        XCTAssertNil(URLComponents(url: url, resolvingAgainstBaseURL: false)?.query)
        XCTAssertTrue(url.fragment!.contains(request.secret))
        XCTAssertTrue(url.fragment!.contains("handoff=2"))
        XCTAssertThrowsError(try request.browserURL(host: "umbrel.local@evil.example", name: "Mac"))
    }
}
