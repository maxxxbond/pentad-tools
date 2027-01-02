# The Tools panel

`pentad-tools gui` slides a panel out of the left edge, above your windows. Run it again to close the panel, so one key can do both. File names after `gui` go into the panel, also when it is already open.

Close it with Escape, the cross or the same key. If a job is still running, the panel only steps out of sight, and it comes back with the result.

## Panel or window

If you would rather have an ordinary window, press the button beside the search and choose **Window** under "Open Tools as". Tools remembers it. `--panel` and `--window` override the setting for one launch.

| Desktop | How the panel opens |
| --- | --- |
| Hyprland, Sway, KDE Plasma and others with layer-shell | As an overlay, with the LayerShellQt library (`layer-shell-qt`) from your distribution |
| GNOME, or no LayerShellQt | Through XWayland, as a borderless window kept on top; needs `libxcb-cursor` |
| X11 | The same borderless window |
| None of these | The ordinary window opens |

LayerShellQt has to match the Qt that PySide6 uses. With PySide6 from your distribution it does. With PySide6 from PyPI it can be a different version, and then the panel takes the XWayland way.

On Sway the panel holds the keyboard until the pointer leaves it. Elsewhere a click decides, as with any window.

## Files first, or the tool first

Choose files with **Ctrl+O** or drop local files on the panel. The list then shows only the tools that can work with them. While you drag, you can release over a tool to open it right away. You can also open a tool first and add the files after.

A drop that holds a folder, a remote address or too many files adds nothing and says why. The limit is 100 files.

| Group | Actions |
| --- | --- |
| PDF tools | Merge, compress, split, extract, delete, rotate, to images, to text, protect, unlock |
| Image converter | Convert, resize, rotate, compress, remove metadata, to PDF |
| Video and audio | To GIF, compress, trim, fit for chat, vertical video, audio, subtitles, trim silence |
| Archives | Pack, extract |
| Checksum | SHA-256, SHA-512, BLAKE2b, SHA-1, MD5, compare with an expected one |
| Image to text | Recognize text, read QR codes and barcodes |
| QR code | [Make a code from a link or text](QR.md) |

Inside a tool, the row of round buttons switches the action. When there are more than fit, the wheel and the arrow keys reach the rest. Options appear below. Nothing starts until you press the button at the bottom.

The preview shows the first PNG, JPEG, WebP, BMP or GIF. Other files show a symbol. It is a guide to the order and the turn, not a promise of the final quality.

## Keyboard

| Key | What it does |
| --- | --- |
| Ctrl+F | Back to the search |
| Up, Down, Enter | Pick a tool from the search |
| Left, Right | Move between actions or options |
| Alt+Up, Alt+Down | Move a file in the list |
| Delete | Take a file out of the list |
| Ctrl+Enter | Start |
| Escape | Cancel the job, go back, clear the search, then close the panel |
| Ctrl+O | Choose files |

If a program is missing, its name appears in the tool. [Every job in detail](JOBS.md) lists them all.
