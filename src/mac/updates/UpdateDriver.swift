import AppKit
import Foundation
import Observation
import Sparkle

/// Sparkle owns verification and installation; Cache presents its state in the panel.
@MainActor @Observable
final class UpdateDriver: NSObject, SPUUserDriver {
    enum Phase { case idle, checking, available, downloading, preparing, ready, installing, finished, failed }
    private(set) var phase = Phase.idle
    private(set) var detail = "Check for a new version of Cache."
    private(set) var actionTitle = "Check for updates"
    private(set) var canPerformAction = false
    private(set) var progress: Double?
    /// The version offered while an update waits for the user's click.
    private(set) var availableVersion: String?
    var offersUpdate: Bool { phase == .available && availableVersion != nil }
    @ObservationIgnored var present: () -> Void = {}
    @ObservationIgnored var check: () -> Void = {}
    @ObservationIgnored private var action: (() -> Void)?
    @ObservationIgnored private var received: UInt64 = 0
    @ObservationIgnored private var expected: UInt64 = 0
    /// Background checks stay silent; only a user's own check opens the panel.
    @ObservationIgnored private var interactive = false
    /// One click covers download and install; no second confirmation.
    @ObservationIgnored private var installRequested = false

    func performAction() {
        let current = action
        action = nil
        canPerformAction = false
        current?()
    }

    /// Start the offered update from anywhere in the panel.
    func install() {
        guard offersUpdate else { return }
        performAction()
    }

    func idle() {
        interactive = false
        installRequested = false
        availableVersion = nil
        show(.idle, "Check for a new version of Cache.", "Check for updates", action: { [weak self] in self?.check() })
    }

    private func show(_ phase: Phase, _ detail: String, _ title: String, action: (() -> Void)? = nil, focus: Bool = false) {
        self.phase = phase
        self.detail = detail
        actionTitle = title
        self.action = action
        canPerformAction = action != nil
        progress = nil
        if focus { present() }
    }

    func show(_ request: SPUUpdatePermissionRequest, reply: @escaping (SUUpdatePermissionResponse) -> Void) {
        // Daily checks only. Never opt a user into statistics or background downloads.
        reply(SUUpdatePermissionResponse(automaticUpdateChecks: true, sendSystemProfile: false))
    }

    func showUserInitiatedUpdateCheck(cancellation: @escaping () -> Void) {
        interactive = true
        show(.checking, "Looking for a signed update…", "Cancel", action: cancellation, focus: true)
    }

    func showUpdateFound(with appcastItem: SUAppcastItem, state: SPUUserUpdateState, reply: @escaping (SPUUserUpdateChoice) -> Void) {
        if appcastItem.isInformationOnlyUpdate {
            show(.available, "This release requires a manual download from the Cache releases page.", "View release",
                 action: {
                     NSWorkspace.shared.open(URL(string: "https://github.com/traf/cache/releases")!)
                     reply(.dismiss)
                 }, focus: interactive)
            return
        }
        offer(appcastItem.displayVersionString, reply: reply)
    }

    func offer(_ version: String, reply: @escaping (SPUUserUpdateChoice) -> Void) {
        let version = String(version.prefix(40))
        show(.available, "Cache \(version) is available. Updating keeps your files and settings.", "Update now", action: { [weak self] in
            self?.installRequested = true
            self?.show(.downloading, "Starting the update…", "Starting…")
            reply(.install)
        }, focus: interactive)
        availableVersion = version
    }

    /// Development preview only: offer a pretend update whose button does nothing but say so.
    func preview(_ version: String) {
        show(.available, "Cache \(version) is available. This is a local preview; nothing will download.", "Update now", action: { [weak self] in
            self?.show(.failed, "Preview only. Nothing was downloaded or installed.", "Done", action: { [weak self] in self?.preview(version) })
        })
        availableVersion = version
    }

    func showUpdateReleaseNotes(with downloadData: SPUDownloadData) {}
    func showUpdateReleaseNotesFailedToDownloadWithError(_ error: Error) {}

    func showUpdateNotFoundWithError(_ error: Error, acknowledgement: @escaping () -> Void) {
        guard interactive else { acknowledgement(); idle(); return }
        // An incompatible newer release is not evidence that this Mac is up to date.
        show(.finished, error.localizedDescription, "Done", action: acknowledgement, focus: true)
    }

    func showUpdaterError(_ error: Error, acknowledgement: @escaping () -> Void) {
        // A failed background check (offline, busy) is not worth interrupting for.
        guard interactive || installRequested else { acknowledgement(); idle(); return }
        show(.failed, error.localizedDescription, "Done", action: acknowledgement, focus: true)
    }

    func showDownloadInitiated(cancellation: @escaping () -> Void) {
        received = 0; expected = 0
        show(.downloading, "Downloading the update…", "Cancel", action: cancellation)
    }

    func showDownloadDidReceiveExpectedContentLength(_ expectedContentLength: UInt64) {
        expected = expectedContentLength
        updateProgress()
    }

    func showDownloadDidReceiveData(ofLength length: UInt64) {
        received = received.addingReportingOverflow(length).overflow ? UInt64.max : received + length
        updateProgress()
    }

    private func updateProgress() {
        progress = expected > 0 ? min(1, Double(received) / Double(expected)) : nil
    }

    func showDownloadDidStartExtractingUpdate() { show(.preparing, "Preparing the verified update…", "Preparing…") }
    func showExtractionReceivedProgress(_ progress: Double) {
        self.progress = progress.isFinite ? min(1, max(0, progress)) : nil
    }

    func showReady(toInstallAndRelaunch reply: @escaping (SPUUserUpdateChoice) -> Void) {
        if installRequested {
            show(.installing, "Cache is stopping sync safely, then updates and reopens.", "Installing…")
            reply(.install)
            return
        }
        show(.ready, "Cache will stop syncing safely, update and reopen. Your files and settings stay in place.",
             "Install and reopen", action: { reply(.install) }, focus: true)
    }

    func showInstallingUpdate(withApplicationTerminated applicationTerminated: Bool, retryTerminatingApplication: @escaping () -> Void) {
        show(.installing, "Waiting for Cache to finish its current work and stop syncing.",
             applicationTerminated ? "Installing…" : "Retry when ready",
             action: applicationTerminated ? nil : retryTerminatingApplication)
    }

    func showUpdateInstalledAndRelaunched(_ relaunched: Bool, acknowledgement: @escaping () -> Void) {
        show(.finished, "The update is installed.", "Done", action: acknowledgement, focus: true)
    }

    func dismissUpdateInstallation() { idle() }
    func showUpdateInFocus() { present() }
}
