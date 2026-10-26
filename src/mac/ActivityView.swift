import SwiftUI

struct ActivityView: View {
    let model: AppModel
    let maximumHeight: CGFloat
    let back: () -> Void

    var body: some View {
        PanelPage(maximumHeight: maximumHeight) {
            PanelHeading(title: "Activity", back: back)
        } content: {
            VStack(alignment: .leading, spacing: 14) {
                if let error = model.coordinator?.error {
                    DetailRow(icon: "exclamationmark.circle", title: "Sync needs attention", detail: error)
                }
                ForEach(model.issues) { issue in
                    VStack(alignment: .leading, spacing: 8) {
                        Label(issue.title, systemImage: "exclamationmark.circle").cacheText(.emphasis)
                        Text(issue.detail).cacheText(.detail)
                        Text(issue.action).cacheText(.caption).foregroundStyle(.secondary)
                    }
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .padding(20).cacheSurface(corner: 24)
                }
                if let synced = model.lastSuccessfulSync {
                    DetailRow(icon: "checkmark.circle", title: "Last confirmed sync", detail: synced.formatted(date: .abbreviated, time: .shortened))
                } else if model.issues.isEmpty && model.coordinator?.error == nil {
                    DetailRow(icon: "clock", title: "No activity yet", detail: "Syncs & issues appear here")
                }
            }
        } footer: {
            Text("Activity from this session. File history is not a backup.")
                .cacheText(.caption).foregroundStyle(.secondary)
        }
    }
}
