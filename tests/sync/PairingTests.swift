import XCTest
@testable import CacheCore

final class PairingTests: XCTestCase {
    private let mac = Array(repeating: "AAAAAAA", count: 8).joined(separator: "-")
    private let umbrel = Array(repeating: "BBBBBBB", count: 8).joined(separator: "-")
    private let installation = "64a782d5-9531-43d7-a1ae-5337fdc164e2"

    private func data(names: [String] = ["Documents"], macID: String? = nil, bytes: Int64 = 100) throws -> Data {
        try JSONSerialization.data(withJSONObject: [
            "format": "cache-pairing", "version": 1, "deviceID": umbrel, "deviceName": "Umbrel",
            "macDeviceID": macID ?? mac,
            "folders": names.enumerated().map { ["id": "cache-\(installation)-\($0.offset + 1)", "name": $0.element, "bytes": bytes] }
        ])
    }

    func testOfferIsBoundToThisMacAndHasNoAutomaticSelection() throws {
        let offer = try PairingOffer.decode(data(), for: mac)
        XCTAssertEqual(offer.deviceID, umbrel)
        XCTAssertEqual(offer.folders.map(\.name), ["Documents"])
        XCTAssertTrue(FolderSelection().ids.isEmpty)
        XCTAssertThrowsError(try PairingOffer.decode(data(macID: umbrel), for: mac))
    }

    func testUnsafeOrAmbiguousDestinationNamesAreRejected() throws {
        for name in ["../escape", ".hidden", "a/b", "a:b", "a\\b", "line\nbreak", " padded", ""] {
            XCTAssertThrowsError(try PairingOffer.decode(data(names: [name]), for: mac), name)
        }
        for names in [["Photos", "photos"], ["Café", "Cafe\u{301}"], Array(repeating: "Folder", count: 5)] {
            XCTAssertThrowsError(try PairingOffer.decode(data(names: names), for: mac))
        }
    }

    func testPairingCanPrecedeFolderGrants() throws {
        XCTAssertTrue(try PairingOffer.decode(data(names: []), for: mac).folders.isEmpty)
    }

    func testHomeCatalogAcceptsMoreThanFourFoldersWithStableIDs() throws {
        var value = try JSONSerialization.jsonObject(with: data()) as! [String: Any]
        value["folders"] = (1...8).map { index in
            ["id": "cache-\(installation)-home-" + String(format: "%032x", index), "name": "Folder \(index)", "bytes": index] as [String: Any]
        }
        let offer = try PairingOffer.decode(JSONSerialization.data(withJSONObject: value), for: mac)
        XCTAssertEqual(offer.folders.count, 8)
        XCTAssertTrue(FolderSelection().ids.isEmpty, "Catalog defaults in the UI must not activate engine sync")
    }

    func testUnknownSizeDoesNotBlockFolderSelection() throws {
        var value = try JSONSerialization.jsonObject(with: data()) as! [String: Any]
        value["folders"] = [["id": "cache-\(installation)-1", "name": "Documents", "bytes": NSNull()]]
        let offer = try PairingOffer.decode(JSONSerialization.data(withJSONObject: value), for: mac)
        XCTAssertNil(offer.folders.first?.bytes)
    }

    func testMalformedIDsAndSizesAreRejected() throws {
        XCTAssertFalse(PairingOffer.validDeviceID(mac + "\n"))
        XCTAssertFalse(PairingOffer.validDeviceID("http://127.0.0.1"))
        XCTAssertThrowsError(try PairingOffer.decode(data(bytes: -1), for: mac))
        var value = try JSONSerialization.jsonObject(with: data()) as! [String: Any]
        value["folders"] = [["id": "cache-../../escape-1", "name": "Documents", "bytes": 1]]
        XCTAssertThrowsError(try PairingOffer.decode(JSONSerialization.data(withJSONObject: value), for: mac))
        XCTAssertThrowsError(try PairingOffer.decode(Data(repeating: 32, count: 65_537), for: mac))
    }

    private func pending(_ entries: [(String, String)], peer: String? = nil) throws -> Data {
        try JSONSerialization.data(withJSONObject: Dictionary(uniqueKeysWithValues: entries.map {
            ($0.0, ["offeredBy": [peer ?? umbrel: ["label": $0.1, "receiveEncrypted": false, "remoteEncrypted": false]]])
        }))
    }

    func testCatalogRefreshKeepsSavedFoldersAndOnlyAddsApprovedPeerOffers() throws {
        let offer = try PairingOffer.decode(data(), for: mac)
        let documents = offer.folders[0].id
        let photos = "cache-\(installation)-home-" + String(repeating: "a", count: 32)
        let updated = try offer.refreshing(pending: pending([(photos, "Photos")]), sizes: [documents: 321])
        XCTAssertEqual(updated.folders.map(\.name), ["Documents", "Photos"])
        XCTAssertEqual(updated.folders[0].bytes, 321)
        XCTAssertNil(updated.folders[1].bytes, "Do not accept a folder just to retrieve its size")
        XCTAssertEqual(try updated.refreshing(pending: Data("{}".utf8)), updated, "An offline/empty pending list must not remove saved roots")
        XCTAssertEqual(try offer.refreshing(pending: pending([(photos, "Photos")], peer: mac)), offer)
        XCTAssertTrue(FolderSelection().ids.isEmpty, "Discovery must not select or download folders")
    }

    func testFolderNotOnThisMacTakesUmbrelsNewName() throws {
        // Another Mac renamed it; this Mac hasn't downloaded it, so nothing local moves.
        let offer = try PairingOffer.decode(data(), for: mac)
        let renamed = try offer.refreshing(pending: pending([(offer.folders[0].id, "Renamed")]))
        XCTAssertEqual(renamed.folders.first { $0.id == offer.folders[0].id }?.name, "Renamed")
        XCTAssertEqual(renamed.folders.count, offer.folders.count)
    }

    func testEachMacHasItsOwnChannelInEitherForm() {
        let prefix = "cache-\(installation)-"
        XCTAssertTrue(PairingOffer.isChannel(prefix + "catalog"), "single-Mac installs keep their channel")
        XCTAssertTrue(PairingOffer.isChannel(prefix + "catalog-0a1b2c3d"))
        for id in [prefix + "catalog-0A1B2C3D", prefix + "catalog-0a1b", prefix + "catalog-0a1b2c3d4", prefix + "catalogs", "catalog"] {
            XCTAssertFalse(PairingOffer.isChannel(id), id)
        }
    }

    func testCatalogRefreshRejectsUnsafeOrAmbiguousOffers() throws {
        let offer = try PairingOffer.decode(data(), for: mac)
        let second = "cache-\(installation)-2"
        for entries in [[(second, "../escape")],
                        [(second, "documents")], [("arbitrary-id", "Photos")]] {
            XCTAssertThrowsError(try offer.refreshing(pending: pending(entries)))
        }
        XCTAssertThrowsError(try offer.refreshing(pending: Data("{}".utf8), sizes: [offer.folders[0].id: -1]))
        let encrypted = try JSONSerialization.data(withJSONObject: [second: ["offeredBy": [umbrel: ["label": "Photos", "remoteEncrypted": true]]]])
        XCTAssertThrowsError(try offer.refreshing(pending: encrypted))
    }
}
