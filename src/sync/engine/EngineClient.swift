import Foundation

public protocol EngineClient: Sendable {
    func snapshot() async throws -> SyncSnapshot
    func setPaused(_ paused: Bool) async throws
    func events(since: Int) async throws -> [EngineEvent]
    func shutdown() async throws
}

public struct EngineEvent: Decodable, Sendable {
    public var id: Int
    public var type: String
    public var time: String
    public var data: Details?

    public struct Details: Decodable, Sendable {
        public var folder: String?
        public var to: String?
        /// For LocalChangeDetected: added, modified or deleted.
        public var action: String?
    }
}

public enum EngineError: Error, LocalizedError, Equatable {
    case unsafeEndpoint, missingAPIKey, http(Int), invalidResponse, missingFolder(String), notConfigured, alreadyRunning
    public var errorDescription: String? {
        switch self {
        case .unsafeEndpoint: "Cache refused an administration address outside this device."
        case .missingAPIKey: "The local engine credential is missing. Reconnect the engine before continuing."
        case .http(let code): "The local sync engine returned an error (\(code)). Local files remain available."
        case .invalidResponse: "Cache could not read the engine’s state. Sync status is unknown."
        case .missingFolder(let name): "The engine no longer has access to \(name). Review your folder selection."
        case .notConfigured: "The engine has not been configured. No folders are being synchronized."
        case .alreadyRunning: "The sync engine is already running."
        }
    }
}

public protocol HTTPTransport: Sendable {
    func send(_ request: URLRequest) async throws -> (Data, Int)
}

public final class LocalHTTPTransport: NSObject, HTTPTransport, URLSessionTaskDelegate, @unchecked Sendable {
    public override init() { super.init() }
    public func send(_ request: URLRequest) async throws -> (Data, Int) {
        let config = URLSessionConfiguration.ephemeral
        config.connectionProxyDictionary = [:]
        config.httpShouldSetCookies = false
        let session = URLSession(configuration: config, delegate: self, delegateQueue: nil)
        defer { session.invalidateAndCancel() }
        let (data, response) = try await session.data(for: request)
        guard let response = response as? HTTPURLResponse else { throw EngineError.invalidResponse }
        return (data, response.statusCode)
    }

    public func urlSession(_ session: URLSession, task: URLSessionTask,
                           willPerformHTTPRedirection response: HTTPURLResponse, newRequest request: URLRequest,
                           completionHandler: @escaping @Sendable (URLRequest?) -> Void) {
        // Never forward the admin credential through redirects, even to another loopback service.
        completionHandler(nil)
    }
}
