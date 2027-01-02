# QR creation and shared renderer

Pentad Tools owns the styled QR renderer and editable preset data. Both the
standalone Qt editor and Shell client use the same local Python
renderer, not independently maintained rendering algorithms. In the regular
Tools window choose **QR code**. Enter text or a URL, select Classic,
Glacier, Berry or Amber, and optionally open Change the style for colors,
module shape, outer frame and finder eyes. Save PNG, PNG 2× or SVG via the
native file dialog. The preview only follows the current input revision; styles
and saves reuse the validated QR matrix. The editor follows the appearance
of the Tools window, scrolls at small window sizes, exposes accessible control names and accepts
keyboard navigation. It does not open or transmit a QR payload.

## Protocol v1

`pentad-tools list` adds `qrProtocol: 1` and `qrThemes`, with each theme's editable
options. Existing file-operation discovery and `run --protocol 1` stay unchanged.
`pentad-tools qr --protocol 1` is a separate, local stdin/stdout endpoint. No Qt
or running Shell is required; `qrencode` is needed for new text, but not for
restyling/exporting an already validated matrix. Requests are bounded to 64 KiB,
text to 4 KiB UTF-8, and matrices to version 40 (177×177 modules).

Preview example:

```sh
printf '%s' '{"operation":"preview","text":"https://example.com","foreground":"000000","background":"FFFFFF","shape":"square"}' | pentad-tools qr --protocol 1
```

Preview returns one JSON result containing `ok`, an owned matrix, SVG and style
metadata. Optional style fields are `frame` (`none`, `outline`, `corners`), `eye`
(`square`, `rounded`, `ring`, `duotone`), `gradient`, `eyeOuter`, `eyeCenter` (RGB
hex, empty for no accent). Module shapes: `square`, `rounded`, `dots`. A save
request uses `operation: "save"`, the same matrix/style, `format:` `PNG` or `SVG`,
a user-selected absolute local `output` path with matching suffix and optional
PNG `scale` (8 or 16). Save atomically replaces a specifically approved output;
never infer or automatically choose an overwrite destination. Input and output
path are passed in stdin, not command arguments. No network or clipboard access.

The Shell should pin a reviewed Tools package before replacing its own legacy
renderer, discover the version/capabilities, and report a missing dependency
instead of silently downloading an executable. This PR provides the owner-side
implementation; the release pin and Shell integration are separate steps. No
existing file operation is rerouted in this change.

Validation: exact preview/PNG/SVG comparison against the V4 candidate, native
QR scans, offscreen Qt editor tests (actual QProcess, save, revisions and small
window). Headless palette/DPI tests do not establish live OS integration.
