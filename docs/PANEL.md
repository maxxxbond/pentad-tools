# The standalone Tools panel

Open `pentad-tools gui` or pass local names after `gui`. This is a regular, resizable desktop window. The desktop controls its decorations, picker, file manager and where it appears. System appearance follows genuine portal/Qt events and optional native GNOME semantic colors. The theme button offers System, Light, Dark and High contrast for the current process. See [platform semantic colors](NATIVE-APPEARANCE.md) for role mappings, fallback and native validation boundaries.

## Working with files

Choose files with **Ctrl+O** or drag local files into the window. During a drag, the catalog uses file extensions and counts to preview compatible choices. Release over a preset or row to open it. Release elsewhere to review the selection. Move-only offers, remote URLs and mixed invalid selections are refused. Adding files to an open action appends unique paths. If the file type changes, the panel returns to compatible choices. A supported extension does not guarantee a decoder.

| Group | Standalone actions | Result |
|---|---|---|
| PDF tools | Merge two or more PDFs, extract text from one | New PDF or selectable text |
| Image converter | Convert, resize by maximum side or half, turn or flip | New image per input |
| Video and audio | Video to GIF, extract audio | New GIF or audio file per input |
| Checksum | SHA-256, SHA-512, BLAKE2b | Selectable digests |
| Image text | Recognize text with the installed default OCR language | Selectable text |

**Ctrl+F** returns to search. Type a tool, action or format, use Up/Down, then Enter. Tab and Shift+Tab traverse controls. Use Left/Right for actions and options, Space or Enter to activate buttons, Alt+Up/Down to reorder a focused input and Delete to remove it. Use Ctrl+Enter or the labeled action button to start. Cancel asks the isolated runner to stop. If a backend is missing, its name appears in the panel. Install it separately on your system and reopen the action. See [the executable list](../README.md#tools).

The preview shows the first local PNG, JPEG, WebP, BMP or GIF frame when the Qt decoder and size limits allow. It illustrates the selected turn or flip. Actual output quality, codecs and size depend on the helper. Large or unsupported images use a file symbol. The run result shows the returned paths or text. The standalone host has no Shell services, global shortcuts, AI feed, Stash, network translation, pinned history or system-wide drop area.

## Design provenance

The reference is the left sidebar in [Pentad 0.5.1](https://github.com/maxxxbond/pentad/tree/1fb7c1ba1ad1225d9d7249e284351447eb464382/quickshell/features/sidebar). The panel adapts ToolCatalog and ToolPalette search, QuickTile, DropActions, FileToolView, ActionStage, PentadDial and ResultCard to Widgets. Actions come from the standalone catalog. Quick presets replace Shell pins. The action dial keeps all supported choices reachable. Tool execution stays in the same one-shot process. No Quickshell imports or compositor APIs are needed.

The design snapshot is pinned to Shell tree at commit `24d9fa667c187baa9bd3bad8bbeea95d9a2a8b47`. In `quickshell/logic/theme.mjs`, call `resolveTheme` for each appearance with accent `#869677`, fontFamily `Geist` and reducedMotion false. Compare the keys in `src/pentad_tools/assets/roles.json` with that result, including the corrected onAccentText role. Eight-digit colors use Qt ARGB order. Review updates in both themes. The host uses static transitions.

The 390 px starting width, 16 px inset, 4 px grid, 32 px icon wells, 48 px tiles, 14 px card radius and 12/14/16 px type roles come from SidebarView, ToolCatalog and `theme/Metrics.qml`. The app selects Qt Fusion as the base style and paints the panel controls using these roles. [Bundled assets and licenses](third-party/README.md). [Native desktop validation](VALIDATION.md).
