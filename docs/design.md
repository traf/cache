# Interface

Native, quiet and consistent. Use real state, short labels and generous spacing. Keep the Mac and companion aligned in type, spacing and control size.

## Panel

- Every Mac screen stays inside `MenuBarPanel`; no standalone windows or duplicate screens.
- `MenuBarController` owns one borderless AppKit panel anchored to the status item. No system `MenuBarExtra` frame.
- The panel draws the glass: 400-point width, 36-point corners, dark appearance and `#202020` under Reduce Transparency.
- Fit available height. Keep headings/actions visible and scroll the overflowing body with native indicators; no spacer-driven gaps. The status folder list shows at most 4.5 rows and scrolls, with a soft native edge.
- Header, content and footer share one column at the panel inset; only the header sits closer to the top edge.

## Controls

- Reuse `Theme`, native controls and SF Symbols. No per-screen style copies or extra borders on raised controls.
- One primary action. Use `cacheAction`: capsules for text, circles for icons. Match paired dimensions; keep secondary actions in menus and alerts native.
- Inputs and standalone settings/folder rows are capsules. Placeholders use 20% white. Expose only implemented behavior.
- `SwitchRow`: muted outline icon, two-line label, trailing native switch and full-row activation. Selection is violet, never yellow folder icons.
- `RowText`: one line each for title/subtitle, full dynamic text on hover, names left-aligned and selection controls trailing.
- Preserve control positions, dimensions, typography and spacing across idle, loading, success and error states.

## Content

- Cache's name and artwork sit above sync state: primary text, colored dot and translucent halo. No timers, duplicate status blocks or repeated healthy-row text.
- Pause/resume belongs in the menu; diagnostics belong in Activity.
- Use three balanced summary columns: one-line titles and two short description lines. Describe sync as automatic; explain populated destinations during setup only.
- Keep recovery at `/recover`. Group saved files by location with clear names, dates and counts. System-file hiding is a reversible display filter only.

## Artwork

`BrandIcon` owns sizing and optical margins. `swift scripts/mac/icon.swift` draws all artwork as vectors at exact sizes, with the original's shape, colours and light: `cache-dark.png` (Dock), `cache-panel.png` and `@2x` (panel) and the Umbrel icon. Edit the script, never the PNGs; `cache-mark.svg` is the native menu-bar template. `build.py` creates the app icon. Keep asset metadata free of personal data and preserve third-party artwork rights. Official store artwork is reviewed separately by Umbrel.
