import CryptoKit
import Foundation
import Darwin

/// Identity creation is an explicit setup action, never a side effect of app launch.
public enum EngineBootstrap {
    public struct Identity: Sendable {
        public let deviceID: String
        public let apiKey: String
    }

    public static func verify(executable: URL, sha256: String) throws {
        let actual = SHA256.hash(data: try Data(contentsOf: executable)).map { String(format: "%02x", $0) }.joined()
        guard actual == sha256.lowercased() else { throw SetupError.unsafeConfiguration }
    }

    public static func identity(at home: URL, expectedID: String? = nil) throws -> Identity {
        let file = home.appendingPathComponent("config.xml")
        guard FolderSafety.hasNoSymlinkComponents(home) else { throw SetupError.unsafeConfiguration }
        let attributes = try FileManager.default.attributesOfItem(atPath: file.path)
        guard attributes[.type] as? FileAttributeType == .typeRegular,
              let permissions = attributes[.posixPermissions] as? NSNumber, permissions.intValue & 0o077 == 0 else { throw SetupError.unsafeConfiguration }
        let document = try XMLDocument(contentsOf: file, options: [.nodeLoadExternalEntitiesNever])
        guard document.dtd == nil, let root = document.rootElement(),
              let device = root.elements(forName: "device").first(where: { expectedID == nil || $0.attribute(forName: "id")?.stringValue == expectedID })?.attribute(forName: "id")?.stringValue,
              PairingOffer.validDeviceID(device),
              let key = root.elements(forName: "gui").first?.elements(forName: "apikey").first?.stringValue, !key.isEmpty else { throw SetupError.unsafeConfiguration }
        return Identity(deviceID: device, apiKey: key)
    }

    public static func create(executable: URL, sha256: String, home: URL, port: UInt16) async throws -> Identity {
        try verify(executable: executable, sha256: sha256)
        let manager = FileManager.default
        guard !manager.fileExists(atPath: home.path) else { throw SetupError.unsafeConfiguration }
        try manager.createDirectory(at: home, withIntermediateDirectories: false, attributes: [.posixPermissions: 0o700])
        let process = Process()
        let input = Pipe()
        process.executableURL = executable
        process.arguments = ["generate", "--home=\(home.path)", "--gui-user=cache", "--gui-password=-", "--no-port-probing"]
        process.environment = ["PATH": "/usr/bin:/bin", "HOME": home.path, "STNODEFAULTFOLDER": "1", "STNOUPGRADE": "1"]
        process.standardInput = input
        process.standardOutput = FileHandle.nullDevice
        process.standardError = FileHandle.nullDevice
        try process.run()
        defer {
            // Generation must never outlive a cancelled or failed setup action.
            if process.isRunning {
                kill(process.processIdentifier, SIGKILL)
                process.waitUntilExit()
            }
        }
        try input.fileHandleForWriting.write(contentsOf: Data((UUID().uuidString + UUID().uuidString + "\n").utf8))
        try input.fileHandleForWriting.close()
        let deadline = Date().addingTimeInterval(20)
        while process.isRunning && Date() < deadline { try await Task.sleep(for: .milliseconds(100)) }
        if process.isRunning { throw SetupError.notReady }
        guard process.terminationStatus == 0 else { throw SetupError.notReady }
        let file = home.appendingPathComponent("config.xml")
        let document = try XMLDocument(contentsOf: file, options: [.nodeLoadExternalEntitiesNever])
        guard let root = document.rootElement(), let gui = root.elements(forName: "gui").first,
              let options = root.elements(forName: "options").first else { throw SetupError.unsafeConfiguration }
        for folder in root.elements(forName: "folder") { folder.detach() }
        gui.attribute(forName: "tls")?.stringValue = "false"
        func set(_ parent: XMLElement, _ name: String, _ value: String) {
            parent.elements(forName: name).forEach { $0.detach() }
            parent.addChild(XMLElement(name: name, stringValue: value))
        }
        set(gui, "address", "127.0.0.1:\(port)")
        for (name, value) in ["globalAnnounceEnabled": "true", "localAnnounceEnabled": "true", "relaysEnabled": "true",
                              "natEnabled": "false", "urAccepted": "-1", "crashReportingEnabled": "false", "autoUpgradeIntervalH": "0"] { set(options, name, value) }
        options.elements(forName: "listenAddress").forEach { $0.detach() }
        for address in ["tcp://0.0.0.0:22001", "quic://0.0.0.0:22001", "dynamic+https://relays.syncthing.net/endpoint"] {
            options.addChild(XMLElement(name: "listenAddress", stringValue: address))
        }
        try document.xmlData.write(to: file, options: .atomic)
        try manager.setAttributes([.posixPermissions: 0o600], ofItemAtPath: file.path)
        return try identity(at: home)
    }
}
