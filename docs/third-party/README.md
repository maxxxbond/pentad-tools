# Third-party notices and scope

Pentad Tools preserves the complete upstream [LICENSES](../../LICENSES/) inventory and [trademark policy](../../TRADEMARK.md) at the pinned [Pentad upstream revision](https://github.com/maxxxbond/pentad/tree/d919cbbad847f3a42c56f28c730b0ede15f529d0). The [NOTICE](../../NOTICE) identifies the extracted code and the upstream assets associated with the unmodified notices. The upstream [third-party attribution documents](https://github.com/maxxxbond/pentad/tree/d919cbbad847f3a42c56f28c730b0ede15f529d0/docs/third-party) describe the full shell; only the assets below are bundled here.

For separately installed executable dependencies or Qt/PySide runtime libraries, consult their respective distributions' license notices; the wheel does not redistribute those programs or libraries.

## Panel assets

The standalone host uses the [Pentad 0.5.1 assets](https://github.com/maxxxbond/pentad/tree/1fb7c1ba1ad1225d9d7249e284351447eb464382/quickshell/assets) under `src/pentad_tools/assets`. The bytes are unchanged. Qt loads the font for this application only and tints icons at display time.

- [Geist v1.9.2](https://github.com/vercel/geist-font/tree/ef2597cfc42f4797676df105517ccc0a1cfa6569) by The Geist Project Authors. `fonts/Geist-Variable.ttf` has SHA-256 `73894e0448cae90a92b6c2f8732b7bb9acb7b94c418bff559dad4a18e1de9659`. [SIL Open Font License 1.1](../../LICENSES/geist-OFL-1.1.txt).
- [Google Material Symbols Rounded](https://github.com/google/material-design-icons/tree/737e3324305806514d7909874fa1818ae1808232), [Apache License 2.0](../../LICENSES/material-symbols-Apache-2.0.txt). Each `name.svg` corresponds to `icons/material/<group>/name-symbolic.svg`. The source URLs and digests are recorded in the upstream group manifests below.

| Group | Included symbols |
|---|---|
| [tools](https://github.com/maxxxbond/pentad/blob/1fb7c1ba1ad1225d9d7249e284351447eb464382/quickshell/assets/icons/material/tools/sources.json) | aspect-ratio, audio-file, call-merge, call-split, compress, content-cut, delete, fingerprint, folder-open, folder-zip, gif-box, image, input, location-off, lock, lock-open, movie, picture-as-pdf, qr-code-2, rotate-right, short-text, space-bar, swap-horiz, text-snippet, tune, unarchive |
| [media](https://github.com/maxxxbond/pentad/blob/1fb7c1ba1ad1225d9d7249e284351447eb464382/quickshell/assets/icons/material/media/sources.json) | arrow-back, arrow-forward, close, search |
| [controls](https://github.com/maxxxbond/pentad/blob/1fb7c1ba1ad1225d9d7249e284351447eb464382/quickshell/assets/icons/material/controls/sources.json) | check, dark-mode, light-mode |
| [top level](https://github.com/maxxxbond/pentad/tree/main/quickshell/assets/icons/material) | chevron-right, ocr |
