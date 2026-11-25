import AppKit

@main
enum CacheApp {
    @MainActor static func main() {
        let app = NSApplication.shared
        let delegate = AppDelegate()
        app.delegate = delegate
        app.setActivationPolicy(.accessory)
        withExtendedLifetime(delegate) { app.run() }
    }
}

@MainActor
final class AppDelegate: NSObject, NSApplicationDelegate {
    private var menuBar: MenuBarController?
    private let termination = AppTermination()

    func applicationWillFinishLaunching(_ notification: Notification) {
        NSApplication.shared.appearance = NSAppearance(named: .darkAqua)
    }

    func applicationDidFinishLaunching(_ notification: Notification) {
        menuBar = MenuBarController()
        if CommandLine.arguments.contains("--show") {
            DispatchQueue.main.async { [weak self] in self?.menuBar?.show() }
        }
    }

    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        menuBar?.show()
        return false
    }

    func application(_ application: NSApplication, open urls: [URL]) {
        for url in urls where url.scheme == "cache" { menuBar?.receivePairing(url) }
    }

    func applicationWillTerminate(_ notification: Notification) { menuBar?.shutdown() }
    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        guard termination.begin() else { return .terminateCancel }
        Task {
            let ready = await termination.finish { await self.menuBar?.prepareToQuit() ?? true }
            sender.reply(toApplicationShouldTerminate: ready)
        }
        return .terminateLater
    }
    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { false }
}
