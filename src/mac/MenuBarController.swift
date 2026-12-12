import AppKit
import Observation
import SwiftUI

/// Owns one retained, borderless panel anchored to the status item.
@MainActor
final class MenuBarController: NSObject {
    private let statusItem = NSStatusBar.system.statusItem(withLength: NSStatusItem.squareLength)
    private let panel = CachePanel(contentRect: .zero, styleMask: [.borderless, .nonactivatingPanel], backing: .buffered, defer: false)
    private let model = AppModel()
    private let layout = MenuBarLayout()
    private var panelSize = NSSize(width: CacheTheme.panelWidth, height: 380)
    private var outsideClickMonitor: Any?
    private var showRequested = false
    private var isShuttingDown = false

    override init() {
        super.init()
        model.presentUpdates = { [weak self] in self?.show() }
        panel.isOpaque = false
        panel.backgroundColor = .clear
        panel.hasShadow = true
        panel.isReleasedWhenClosed = false
        panel.level = .popUpMenu
        panel.hidesOnDeactivate = false
        panel.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary, .transient, .ignoresCycle]
        panel.appearance = NSAppearance(named: .darkAqua)
        panel.dismiss = { [weak self] in self?.hide() }
        let host = NSHostingView(rootView: MenuBarPanel(model: model, layout: layout, sizeChanged: { [weak self] in self?.resize(to: $0) }))
        host.sizingOptions = []
        // Clip the hosting surface too: the glass shape alone leaves AppKit's
        // rectangular backing visible around its transparent corners.
        host.wantsLayer = true
        host.layer?.cornerRadius = CacheTheme.panelCorner
        host.layer?.cornerCurve = .continuous
        host.layer?.masksToBounds = true
        host.layer?.backgroundColor = NSColor.clear.cgColor
        panel.contentView = host
        panel.setContentSize(panelSize)

        if let button = statusItem.button {
            button.image = BrandIcon.menuImage(for: .checking)
            button.imagePosition = .imageOnly
            button.toolTip = "Cache"
            button.setAccessibilityLabel("Cache")
            button.target = self
            button.action = #selector(toggle)
            button.sendAction(on: [.leftMouseUp, .rightMouseUp])
        }
        observeActivity()
        NotificationCenter.default.addObserver(self, selector: #selector(dismissAfterDeactivation), name: NSApplication.didResignActiveNotification, object: nil)
        NotificationCenter.default.addObserver(self, selector: #selector(reposition), name: NSApplication.didChangeScreenParametersNotification, object: nil)
        for name in [NSWindow.didMoveNotification, NSWindow.didResizeNotification, NSWindow.didChangeScreenNotification] {
            NotificationCenter.default.addObserver(self, selector: #selector(statusItemMoved(_:)), name: name, object: nil)
        }
        NSWorkspace.shared.notificationCenter.addObserver(self, selector: #selector(hide), name: NSWorkspace.activeSpaceDidChangeNotification, object: nil)
        NSWorkspace.shared.notificationCenter.addObserver(self, selector: #selector(refresh), name: NSWorkspace.didWakeNotification, object: nil)

        let appMenu = NSMenu()
        appMenu.addItem(withTitle: "Quit Cache", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        let menu = NSMenu()
        let item = NSMenuItem()
        item.submenu = appMenu
        menu.addItem(item)
        NSApplication.shared.mainMenu = menu
        Task {
            await model.restoreSession()
            if model.installation.required || !model.isConfigured || model.actionError != nil { show() }
        }
    }

    private func observeActivity() {
        guard !isShuttingDown else { return }
        withObservationTracking {
            updateActivity()
        } onChange: { [weak self] in
            Task { @MainActor in self?.observeActivity() }
        }
    }

    @objc private func updateActivity() {
        statusItem.button?.image = BrandIcon.menuImage(for: model.statusPhase)
        let label = "Cache: \(model.statusTitle)"
        statusItem.button?.toolTip = label
        statusItem.button?.setAccessibilityLabel(label)
    }

    @objc private func toggle() {
        if NSApp.currentEvent?.type == .rightMouseUp, let button = statusItem.button {
            hide()
            let menu = NSMenu()
            let open = menu.addItem(withTitle: "Open Cache", action: #selector(show), keyEquivalent: "")
            open.target = self
            menu.addItem(.separator())
            menu.addItem(withTitle: "Quit Cache", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
            menu.popUp(positioning: nil, at: NSPoint(x: 0, y: button.bounds.minY), in: button)
        } else if panel.isVisible {
            hide()
        } else {
            show()
        }
    }

    @objc func show() {
        showRequested = true
        // A status-item window can exist before AppKit gives it a screen/frame.
        // Keep the panel hidden until it can actually be anchored to the menu bar.
        guard position() else { return }
        showRequested = false
        NSApp.activate()
        panel.makeKeyAndOrderFront(nil)
        statusItem.button?.highlight(true)
        refresh()
        if outsideClickMonitor == nil {
            outsideClickMonitor = NSEvent.addGlobalMonitorForEvents(matching: [.leftMouseDown, .rightMouseDown, .otherMouseDown]) { [weak self] _ in
                Task { @MainActor in
                    guard let self, !self.pointerIsOverStatusItem else { return }
                    self.hide()
                }
            }
        }
    }

    @objc private func refresh() {
        model.updates.checkInBackground()
        Task { await model.refresh() }
    }

    func receivePairing(_ url: URL) {
        if url.host == "connect" {
            guard let components = URLComponents(url: url, resolvingAgainstBaseURL: false),
                  let items = components.queryItems, items.count == 1,
                  items[0].name == "host", let host = items[0].value,
                  !host.isEmpty, host.count <= 253,
                  host.allSatisfy({ $0.isASCII && ($0.isLetter || $0.isNumber || $0 == "." || $0 == "-") }) else { return }
            // Opening a link selects the screen; identity creation still requires the user's button.
            model.selectUmbrel(host: host)
            show()
            return
        }
        model.receivePairing(url)
        show()
    }

    private var pointerIsOverStatusItem: Bool {
        guard let button = statusItem.button, let window = button.window else { return false }
        let frame = window.convertToScreen(button.convert(button.bounds, to: nil))
        return frame.contains(NSEvent.mouseLocation)
    }

    @objc private func dismissAfterDeactivation() {
        // A status-item press can deactivate the app before its mouse-up action.
        // Let toggle() own that click, otherwise hide() makes it reopen the panel.
        let mouseClick: Bool
        switch NSApp.currentEvent?.type {
        case .leftMouseDown, .leftMouseUp, .rightMouseDown, .rightMouseUp:
            mouseClick = true
        default:
            mouseClick = NSEvent.pressedMouseButtons != 0
        }
        if mouseClick && pointerIsOverStatusItem { return }
        hide()
    }

    @objc private func hide() {
        showRequested = false
        // Sheets own their dismissal; an outside click must not strand a confirmation.
        guard panel.attachedSheet == nil else { return }
        panel.orderOut(nil)
        statusItem.button?.highlight(false)
        removeMonitor()
    }

    private func resize(to size: CGSize) {
        guard size.width > 0, size.height > 0, abs(size.height - panelSize.height) > 0.5 else { return }
        panelSize = NSSize(width: CacheTheme.panelWidth, height: ceil(size.height))
        if panel.isVisible || showRequested { reposition() }
        else { panel.setContentSize(panelSize) }
    }

    @objc private func reposition() {
        if showRequested { show() }
        else if panel.isVisible { position() }
    }

    @objc private func statusItemMoved(_ notification: Notification) {
        guard let window = notification.object as? NSWindow, window === statusItem.button?.window else { return }
        reposition()
    }

    @discardableResult
    private func position() -> Bool {
        guard let button = statusItem.button, let window = button.window, let screen = window.screen else { return false }
        button.layoutSubtreeIfNeeded()
        let anchor = window.convertToScreen(button.convert(button.bounds, to: nil))
        let menuBar = NSRect(x: screen.frame.minX, y: screen.frame.maxY - NSStatusBar.system.thickness,
                             width: screen.frame.width, height: NSStatusBar.system.thickness)
        guard !anchor.isEmpty, anchor.intersects(menuBar) else { return false }
        let available = screen.visibleFrame.insetBy(dx: 8, dy: 8)
        let top = min(anchor.minY - 6, available.maxY)
        layout.maximumHeight = max(1, top - available.minY)
        let visibleSize = NSSize(width: panelSize.width, height: min(panelSize.height, layout.maximumHeight))
        let origin = NSPoint(
            x: max(available.minX, min(anchor.midX - visibleSize.width / 2, available.maxX - visibleSize.width)),
            y: top - visibleSize.height
        )
        panel.setFrame(NSRect(origin: origin, size: visibleSize), display: true)
        panel.invalidateShadow()
        return true
    }

    private func removeMonitor() {
        if let outsideClickMonitor { NSEvent.removeMonitor(outsideClickMonitor) }
        outsideClickMonitor = nil
    }

    func shutdown() {
        isShuttingDown = true
        model.stopMonitoring()
        removeMonitor()
        NotificationCenter.default.removeObserver(self)
        NSWorkspace.shared.notificationCenter.removeObserver(self)
        NSStatusBar.system.removeStatusItem(statusItem)
    }

    func prepareToQuit() async -> Bool {
        let stopped = await model.stop()
        if !stopped { show() }
        return stopped
    }
}

private final class CachePanel: NSPanel {
    var dismiss: (() -> Void)?
    override var canBecomeKey: Bool { true }
    override var canBecomeMain: Bool { false }
    override func cancelOperation(_ sender: Any?) { dismiss?() }
}
