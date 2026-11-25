import SwiftUI

/// Available space below the menu bar on the screen hosting the status item.
@MainActor @Observable
final class MenuBarLayout {
    var maximumHeight: CGFloat = 600
}

/// All pages share one surface inside a transparent AppKit panel.
struct MenuBarPanel: View {
    enum Page { case home, setup, folders, activity, settings, connections, recovery, updates }

    /// The hosting view stays alive while the panel is hidden.
    struct State {
        var page: Page = .home
        var folderSelection: Set<String> = []
    }

    @Bindable var model: AppModel
    let layout: MenuBarLayout
    let sizeChanged: (CGSize) -> Void
    @SwiftUI.State private var state = State()

    var body: some View {
        VStack(spacing: 0) {
            if model.installation.required {
                InstallView(maximumHeight: contentHeight)
            } else {
                switch state.page {
                case .home:
                    if model.isConfigured {
                        StatusView(model: model, maximumHeight: contentHeight, navigate: navigate)
                    } else {
                        OnboardingView(model: model, maximumHeight: contentHeight, navigate: navigate)
                    }
                case .setup:
                    SetupView(model: model, maximumHeight: contentHeight, back: back)
                case .folders:
                    FolderSettingsView(model: model, maximumHeight: contentHeight, selection: $state.folderSelection,
                                       cancel: back, save: saveFolders)
                case .activity:
                    ActivityView(model: model, maximumHeight: contentHeight, back: back)
                case .settings:
                    SettingsView(model: model, maximumHeight: contentHeight, navigate: navigate, back: back)
                case .connections:
                    ConnectionsView(model: model, maximumHeight: contentHeight, back: { state.page = .settings })
                case .recovery:
                    RecoveryView(model: model, maximumHeight: contentHeight, back: back)
                case .updates:
                    UpdateView(driver: model.updates.driver, maximumHeight: contentHeight, back: back)
                }
            }
        }
        .padding(CacheTheme.inset)
        .frame(width: CacheTheme.panelWidth)
        .fixedSize(horizontal: false, vertical: true)
        .foregroundStyle(.primary)
        .background { PanelSurface() }
        .onGeometryChange(for: CGSize.self, of: { $0.size }, action: sizeChanged)
        .environment(\.colorScheme, .dark)
        .preferredColorScheme(.dark)
        .onChange(of: model.isConfigured, initial: true) { _, configured in
            if configured && !model.hasChosenFolders { navigate(to: .folders) }
        }
        .onChange(of: model.foldersRequest) { _, _ in
            if state.page != .folders { navigate(to: .folders) }
        }
        .onChange(of: model.catalog.map(\.id)) { old, new in
            if state.page == .folders && !model.hasChosenFolders {
                state.folderSelection.formUnion(Set(new).subtracting(old))
                state.folderSelection.formIntersection(new)
            }
        }
        .onChange(of: model.setupRequest) { _, _ in state.page = .setup }
        .onChange(of: model.updatesRequest) { _, _ in state.page = .updates }
        .alert("Cache needs attention", isPresented: Binding(get: { model.actionError != nil }, set: { if !$0 { model.actionError = nil } })) {
            Button("OK", role: .cancel) { model.actionError = nil }
        } message: { Text(model.actionError ?? "") }
    }

    private var contentHeight: CGFloat { max(1, layout.maximumHeight - CacheTheme.inset * 2) }

    private func navigate(to page: Page) {
        if page == .folders {
            if model.needsFolderRefresh {
                state.page = .setup
                return
            }
            state.folderSelection = model.hasChosenFolders ? model.selectedFolders : Set(model.catalog.map(\.id))
        }
        state.page = page
    }

    private func back() { state.page = .home }

    private func saveFolders() {
        Task {
            if await model.applySelection(state.folderSelection) { back() }
        }
    }
}

private struct PanelSurface: View {
    @Environment(\.accessibilityReduceTransparency) private var reduceTransparency
    private let shape = RoundedRectangle(cornerRadius: CacheTheme.panelCorner, style: .continuous)

    var body: some View {
        Group {
            if #available(macOS 26, *), !reduceTransparency {
                Color.clear.glassEffect(.regular, in: shape)
            } else {
                shape.fill(reduceTransparency ? AnyShapeStyle(CacheTheme.canvas) : AnyShapeStyle(.ultraThinMaterial))
            }
        }
        .overlay { shape.strokeBorder(.white.opacity(0.12), lineWidth: 1) }
        .allowsHitTesting(false)
        .accessibilityHidden(true)
    }
}
