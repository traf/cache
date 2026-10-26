import Foundation

/// Configuration requests are restricted to the same authenticated, loopback-only boundary.
public actor EngineAdmin {
    private let baseURL: URL
    private let apiKey: String
    private let transport: any HTTPTransport

    public init(port: UInt16, apiKey: String, transport: any HTTPTransport = LocalHTTPTransport()) throws {
        try self.init(baseURL: URL(string: "http://127.0.0.1:\(port)")!, apiKey: apiKey, transport: transport)
    }

    public init(baseURL: URL, apiKey: String, transport: any HTTPTransport = LocalHTTPTransport()) throws {
        guard baseURL.scheme == "http", ["127.0.0.1", "[::1]", "::1"].contains(baseURL.host ?? ""),
              let port = baseURL.port, (1...65535).contains(port), baseURL.user == nil, baseURL.password == nil,
              baseURL.query == nil, baseURL.fragment == nil, ["", "/"].contains(baseURL.path) else { throw EngineError.unsafeEndpoint }
        guard !apiKey.isEmpty, !apiKey.contains(where: \.isNewline) else { throw EngineError.missingAPIKey }
        self.baseURL = baseURL.appendingPathComponent("rest")
        self.apiKey = apiKey
        self.transport = transport
    }

    public func request(_ endpoint: String, method: String = "GET", body: Data? = nil, query: [String: String] = [:], timeout: TimeInterval = 10) async throws -> Data {
        // Callers provide a fixed REST route; external pairing files never supply URLs.
        guard !endpoint.contains(".."), !endpoint.hasPrefix("/"), !endpoint.contains(":") else { throw EngineError.unsafeEndpoint }
        var components = URLComponents(url: baseURL.appendingPathComponent(endpoint), resolvingAgainstBaseURL: false)!
        if !query.isEmpty { components.queryItems = query.map { URLQueryItem(name: $0.key, value: $0.value) } }
        var request = URLRequest(url: components.url!)
        request.httpMethod = method
        request.httpBody = body
        request.timeoutInterval = timeout
        request.setValue(apiKey, forHTTPHeaderField: "X-API-Key")
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        let (data, code) = try await transport.send(request)
        guard (200..<300).contains(code) else { throw EngineError.http(code) }
        return data
    }
}
