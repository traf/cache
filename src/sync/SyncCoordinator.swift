import Foundation
import Observation

@MainActor @Observable
public final class SyncCoordinator {
    public private(set) var snapshot: SyncSnapshot?
    public private(set) var lastSuccessfulSync: Date?
    public private(set) var error: String?
    public private(set) var refreshing = false
    public private(set) var recentlySyncingFolders: Set<String> = []
    public var recentlySyncing: Bool { !recentlySyncingFolders.isEmpty }
    public private(set) var phase: SyncPhase = .checking
    private let engine: any EngineClient
    private var monitor: Task<Void, Never>?
    private var activityReset: Task<Void, Never>?

    public init(engine: any EngineClient) { self.engine = engine }

    public func refresh() async {
        guard !refreshing else { return }
        refreshing = true
        defer { refreshing = false }
        do {
            let value = try await engine.snapshot()
            snapshot = value; error = nil; phase = value.phase()
            if phase == .upToDate { lastSuccessfulSync = value.sampledAt }
        } catch is CancellationError { phase = .checking }
        catch { self.error = error.localizedDescription; phase = .needsAttention; clearActivity() }
    }

    public func start() {
        guard monitor == nil else { return }
        monitor = Task { [weak self] in
            var cursor = 0
            // Ignore buffered history on launch and after an event cursor reset.
            var latestEvent = Date()
            let dates = ISO8601DateFormatter()
            dates.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
            let wholeDates = ISO8601DateFormatter()
            // Full snapshots are costly for the engine and for large folders. Take one when events
            // report a change, at most every 5 seconds, and every 30 seconds regardless.
            var lastRefresh = Date.distantPast
            var changed = true
            while !Task.isCancelled {
                guard let self else { return }
                let sinceRefresh = Date().timeIntervalSince(lastRefresh)
                if (changed && sinceRefresh >= 5) || sinceRefresh >= 30 {
                    await refresh()
                    lastRefresh = Date(); changed = false
                }
                do {
                    let events = try await engine.events(since: cursor)
                    guard !Task.isCancelled else { return }
                    let activeFolders = Set((snapshot?.folders ?? []).filter {
                        $0.phase == .syncing || $0.phase == .upToDate
                    }.map(\.id))
                    var activityFolders: Set<String> = []
                    var newestEvent = latestEvent
                    for event in events {
                        guard let time = dates.date(from: event.time) ?? wholeDates.date(from: event.time),
                              time > latestEvent else { continue }
                        newestEvent = max(newestEvent, time)
                        changed = true
                        if let folder = event.data?.folder, activeFolders.contains(folder),
                           ["LocalIndexUpdated", "RemoteIndexUpdated", "ItemStarted", "ItemFinished"].contains(event.type)
                            || (event.type == "StateChanged" && event.data?.to == "syncing") {
                            activityFolders.insert(folder)
                        }
                    }
                    latestEvent = newestEvent
                    if !activityFolders.isEmpty, error == nil, snapshot?.paused == false {
                        showActivity(in: activityFolders)
                    }
                    cursor = events.last?.id ?? cursor
                    // Periodic full snapshots reconcile event gaps and engine restarts.
                    if events.isEmpty { cursor = 0 }
                    try await Task.sleep(for: .seconds(2))
                } catch {
                    if Task.isCancelled { return }
                    changed = true
                    self.phase = .checking
                    clearActivity()
                    cursor = 0
                    try? await Task.sleep(for: .seconds(3))
                }
            }
        }
    }

    public func stopMonitoring() {
        monitor?.cancel(); monitor = nil; phase = .checking
        clearActivity()
    }

    private func showActivity(in folders: Set<String>) {
        activityReset?.cancel()
        recentlySyncingFolders = folders
        activityReset = Task { [weak self] in
            do { try await Task.sleep(for: .seconds(2)) } catch { return }
            self?.recentlySyncingFolders = []
        }
    }

    private func clearActivity() {
        activityReset?.cancel(); activityReset = nil
        recentlySyncingFolders = []
    }

    public func setPaused(_ paused: Bool) async {
        do {
            try await engine.setPaused(paused)
            if paused { clearActivity() }
            await refresh()
        }
        catch { self.error = error.localizedDescription; phase = .needsAttention }
    }
}
