# Appearance

The window uses Pentad's design: Geist, Material Symbols, a 4 px grid, capsule controls and tonal surfaces, with one accent color for the thing to press next.

## Modes

The button beside the search opens the settings. Appearance has four modes, and Tools remembers the one you choose in `~/.config/pentad-tools/settings.json`.

| Mode | Colors |
| --- | --- |
| **System** (default) | Light or dark, accent and contrast from your desktop |
| **Light**, **Dark** | Pentad's own colors |
| **High contrast** | Light or dark from your desktop, with stronger contrast |

System listens to Qt and to the XDG Settings portal. On GNOME it can also read the colors of GTK 4 and libadwaita, and on KDE the colors of Qt, through a short helper process that ends after one answer. Nothing polls, and no setting of yours is changed. When the desktop gives no usable answer, Pentad's own colors are used.

## Contrast

Every role is checked against the surfaces it is drawn on. Text targets 4.5:1, or 7:1 in high contrast, and focus edges 3:1. A desktop palette that cannot reach this is replaced with Pentad's surfaces. This is a check of the colors, not an accessibility audit of the whole window.

## Density

Margins, gaps and control heights follow the native style of the desktop within narrow limits. When the desktop gives no measurements, the defaults of Pentad are used.

## In the code

- `assets/roles.json`: the light and dark colors, taken from Pentad's `resolveTheme` with accent `#869677`. Eight digits are in Qt's ARGB order.
- `theme.py`: turns modes and desktop colors into roles. It needs no Qt.
- `system_appearance.py`: listens to the desktop.
- `density.py`, `qt_density.py`: the measurements.
- `appearance.py`, `controls.py`: paint the buttons, segments, switches and fields.

Bundled font and icons: [third-party scope](third-party/README.md).
