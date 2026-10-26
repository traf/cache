import Foundation
import CryptoKit
import Observation

/// Owns only Cache's explicitly authorized child process.
@MainActor @Observable
public final class EngineProcess {
    public private(set) var isRunning = false
    public private(set) var lastExitCode: Int32?
    private var child: Process?

    public init() {}

    public func start(executable: URL, expectedSHA256: String, home: URL, adminPort: UInt16) throws {
        guard child == nil else { throw EngineError.alreadyRunning }
        let bytes = try Data(contentsOf: executable)
        let actual = SHA256.hash(data: bytes).map { String(format: "%02x", $0) }.joined()
        guard actual == expectedSHA256.lowercased(), adminPort > 0,
              FileManager.default.fileExists(atPath: home.appendingPathComponent("config.xml").path) else { throw EngineError.notConfigured }
        let process = Process()
        process.executableURL = executable
        process.arguments = ["serve", "--home=\(home.path)", "--gui-address=127.0.0.1:\(adminPort)",
                             "--no-browser", "--no-upgrade", "--no-restart", "--no-port-probing"]
        process.environment = ["PATH": "/usr/bin:/bin", "HOME": home.path, "STNORESTART": "1", "STNOUPGRADE": "1"]
        process.standardOutput = FileHandle.nullDevice
        process.standardError = FileHandle.nullDevice
        process.terminationHandler = { [weak self] process in
            Task { @MainActor in self?.finished(process) }
        }
        try process.run()
        child = process; isRunning = true; lastExitCode = nil
    }

    public func stop() async {
        guard let child else { return }
        if child.isRunning { child.terminate() }
        // Do not block the UI thread while the engine flushes its database.
        for _ in 0..<100 {
            if !child.isRunning { finished(child); return }
            try? await Task.sleep(for: .milliseconds(100))
        }
        // Keep ownership and report failure; never claim the process stopped when it did not.
    }

    private func finished(_ process: Process) {
        guard child === process else { return }
        isRunning = false
        lastExitCode = process.terminationStatus
        child = nil
    }
}
