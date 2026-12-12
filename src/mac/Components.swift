import CacheCore
import SwiftUI

struct StatusDot: View {
    let color: Color

    var body: some View {
        Circle().fill(color.opacity(0.2))
            .frame(width: 14, height: 14)
            .overlay { Circle().fill(color).frame(width: 6, height: 6) }
            .accessibilityHidden(true)
    }
}

struct ScreenHeading: View {
    let title: String
    let subtitle: String

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            Text(title).cacheText(.title)
            Text(subtitle).cacheText(.body).foregroundStyle(.secondary)
                .fixedSize(horizontal: false, vertical: true)
        }
    }
}

struct PanelHeading: View {
    let title: String
    let back: () -> Void

    var body: some View {
        HStack(spacing: 12) {
            Button(action: back) {
                Image(systemName: "chevron.left")
                    .font(.system(size: 12, weight: .medium))
                    .frame(width: 18, height: 18)
            }
            .cacheAction(shape: .circle)
            .keyboardShortcut(.leftArrow, modifiers: .command)
            .help("Back to status").accessibilityLabel("Back to status")
            Text(title).cacheText(.title)
            Spacer()
        }
    }
}

/// Compact row copy stays aligned; full dynamic text remains available on hover.
struct RowText: View {
    let title: String
    let detail: String

    var body: some View {
        VStack(alignment: .leading, spacing: 4) {
            Text(title).cacheText(.emphasis)
            Text(detail).cacheText(.caption).foregroundStyle(.secondary)
        }
        .lineLimit(1)
        .help("\(title)\n\(detail)")
    }
}

/// A quiet standalone row uses the same capsule and label alignment everywhere.
struct RowLabel: View {
    let icon: String
    let title: String
    let detail: String
    var accessory: String? = nil

    var body: some View {
        HStack(spacing: 14) {
            Image(systemName: icon).font(.system(size: CacheTheme.iconSize))
                .foregroundStyle(.secondary).frame(width: CacheTheme.iconWidth)
                .accessibilityHidden(true)
            RowText(title: title, detail: detail)
                .frame(maxWidth: .infinity, alignment: .leading)
            if let accessory {
                Image(systemName: accessory).font(.system(size: 10, weight: .medium))
                    .foregroundStyle(.secondary).accessibilityHidden(true)
            }
        }
        .frame(maxWidth: .infinity, minHeight: CacheTheme.rowHeight, alignment: .leading)
        .padding(.vertical, 6)
    }
}

struct DetailRow: View {
    let icon: String
    let title: String
    let detail: String

    var body: some View {
        RowLabel(icon: icon, title: title, detail: detail)
        .padding(.horizontal, 20)
        .cacheSurface(in: Capsule())
        .accessibilityElement(children: .combine)
    }
}

/// The shared row opens a native menu; only its trailing accessory changes.
struct MenuRow<Content: View>: View {
    let icon: String
    let title: String
    let detail: String
    @ViewBuilder var content: () -> Content

    var body: some View {
        Menu(content: content) {
            RowLabel(icon: icon, title: title, detail: detail, accessory: "chevron.up.chevron.down")
        }
        .menuStyle(.button).menuIndicator(.hidden)
        .cacheAction()
    }
}

struct NoteRow: View {
    let icon: String
    let title: String
    let detail: String

    var body: some View {
        HStack(alignment: .top, spacing: 14) {
            Image(systemName: icon).font(.system(size: 16)).foregroundStyle(.secondary).frame(width: 22, height: 22)
            VStack(alignment: .leading, spacing: 5) {
                Text(title).cacheText(.emphasis)
                Text(detail).cacheText(.detail).foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
    }
}

/// A single quiet surface for related rows, separated without inter-row gaps.
struct RowGroup<Item: Identifiable, Content: View>: View {
    let items: [Item]
    /// Rows shown before the group scrolls; a half row hints that there is more.
    var maximumRows: CGFloat? = nil
    @ViewBuilder var content: (Item) -> Content

    var body: some View {
        if !items.isEmpty {
            let rows = VStack(spacing: 0) {
                ForEach(items) { item in
                    content(item)
                    if item.id != items.last?.id {
                        Divider()
                    }
                }
            }
            Group {
                if let maximumRows, CGFloat(items.count) > maximumRows {
                    // The half row already shows there's more, so no scroll bar over the checkmarks.
                    ScrollView { rows }.frame(height: CacheTheme.groupedRowHeight * maximumRows)
                        .scrollIndicators(.never)
                        .softScrollEdge()
                } else {
                    rows
                }
            }
            .cacheSurface(corner: CacheTheme.groupedCorner)
        }
    }
}

/// Shared by folder selection and confirmations; the entire row toggles once.
struct SwitchRow: View {
    let icon: String
    let title: String
    let detail: String
    let onValue: String
    let offValue: String
    @Binding var isOn: Bool
    var grouped = false

    var body: some View {
        Button { isOn.toggle() } label: {
            HStack(spacing: grouped ? 10 : 14) {
                Image(systemName: icon)
                    .font(.system(size: grouped ? CacheTheme.groupedIconSize : CacheTheme.iconSize))
                    .foregroundStyle(.secondary)
                    .frame(width: grouped ? CacheTheme.groupedIconWidth : CacheTheme.iconWidth)
                    .accessibilityHidden(true)
                RowText(title: title, detail: detail).monospacedDigit()
                Spacer(minLength: 16)
                // The row owns activation; the native switch only displays its state.
                Toggle(title, isOn: $isOn)
                    .labelsHidden().toggleStyle(.switch).controlSize(.small).tint(CacheTheme.accent)
                    .fixedSize()
                    .allowsHitTesting(false).focusable(false).accessibilityHidden(true)
            }
            .frame(maxWidth: .infinity)
            .frame(minHeight: grouped ? CacheTheme.groupedDetailRowHeight : CacheTheme.rowHeight)
            .padding(.horizontal, grouped ? CacheTheme.groupedRowInset : 0)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityRepresentation {
            Toggle("\(title), \(detail)", isOn: $isOn)
                .toggleStyle(.switch)
                .accessibilityValue(isOn ? onValue : offValue)
        }
    }
}

struct SyncDetails: View {
    var body: some View {
        VStack(alignment: .leading, spacing: 22) {
            Text("How sync works").cacheText(.emphasis)
            NoteRow(icon: "arrow.left.arrow.right", title: "Sync is automatic", detail: "Edits, renames and deletions sync both ways. Confirmation is only needed when first linking two folders that already contain files.")
            NoteRow(icon: "clock.arrow.circlepath", title: "Recover saved versions", detail: "Syncthing saves versions on the receiving device. Use Recover files to see what’s available. Separate Umbrel backups protect against drive failure.")
            NoteRow(icon: "moon", title: "Both devices need to be reachable", detail: "Closing the window keeps Cache running. Quitting or sleeping the Mac pauses transfers. Local copies remain available offline.")
            NoteRow(icon: "network", title: "Connections stay encrypted", detail: "Public discovery sees device IDs and IP addresses. Relays see connection metadata, not file contents, and may be slower.")
        }.padding(24).frame(width: 350)
    }
}


extension View {
    /// Fade rows into the scroll edge (macOS 26) instead of cutting them off.
    @ViewBuilder func softScrollEdge() -> some View {
        if #available(macOS 26, *) {
            scrollEdgeEffectStyle(.soft, for: .vertical)
        } else {
            self
        }
    }
}
