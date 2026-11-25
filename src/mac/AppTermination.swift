import Foundation

/// Sparkle's quit request uses the same graceful stop path as an ordinary quit.
@MainActor
final class AppTermination {
    private(set) var pending = false

    func begin() -> Bool {
        guard !pending else { return false }
        pending = true
        return true
    }

    func finish(stop: () async -> Bool) async -> Bool {
        defer { pending = false }
        return await stop()
    }
}
