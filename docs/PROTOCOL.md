# File-run, version 1

One invocation: `pentad-tools run --protocol 1`. Standard input = one UTF-8 JSON object, up to 1 MiB. No server, network or continuous session. Version selection is part of the command, not the document. Different from the resident worker's JSONL envelope; the contents correspond to the worker's `file.run` payload. Discovery: `pentad-tools list`. It returns an object with `protocol:1`, additive `version` (the package version reported by `--version`) and the operations supported by this binary. The version is not a signature, nor a substitute for checking the protocol and the individual capability; clients may use it as one part of a cache identity. Older protocol-1 owners may omit it. Executable availability is checked once per distinct backend per catalog response and never cached across calls. Callers must inspect capabilities rather than assume that all Pentad operations exist.

Required request: string `operation`, array `inputs` of absolute local `file://` URIs. Optional object `options`, validated against the operation's typed field descriptors. All visible form values are strings; `image.frame.preview` is a boolean. Unknown options, type mismatches, missing required values or unsafe formats fail before dispatch. Current page ranges and geometry must also pass the engine's file-dependent checks. Reject unknown top-level properties or options, remote inputs, invalid counts and unsupported protocols. No embedded file contents, provider keys, shell commands or text inputs in this edition. The PDF password operations are the exception for a document password: explicitly selected by the user, typed as a sensitive option in JSON stdin; never echo or persist it.

One JSON object on stdout then exit. On success: `{"ok":true,...}`; operations producing files return `outputs` with `kind,uri,name,sizeBytes,mimeType`; text operations can return `text`. On failure: `{"ok":false,"reason":"..."}`, optionally `cancelled:true`. A terminal success exits 0; a normal negative result exits 1. Do not treat stderr as a result. The host must also handle process startup failure, crash or cancellation before a result. Terminate by SIGTERM. Human messages are not stable machine codes. Output paths are allocated by the helper, not guessed by the UI. Files are local; each OS converter has its own installed codecs and security policy.

No cloud fallback. Adding a local operation requires a registry declaration, a worker implementation or existing upstream operation, and contract/interaction tests. No compositor adapter is required for these filesystem actions.

## Extension operations

Operations of installed [extensions](EXTENSIONS.md) have a `/` in their id, such as `maxxxbond.downloader/save`. `pentad-tools list` includes those that are switched on, with the same descriptors; the field kinds `text` and `integer` are additional, and a field may carry `texts`, the labels of its `choices`. They run through `run --protocol 1` and return the same result. The trusted host library does not run them.

Such an operation may take a top-level `text` instead of inputs; its descriptor then has `"acceptsText": true` and zero inputs. Built-in operations still refuse `text`.

`run --protocol 1 --progress` writes lines of `{"progress":0.4,"status":"..."}` to standard error while an extension operation runs. Standard output still holds the one result.

## Additive option discovery

Each operation retains the legacy `options` map (the existing primary choice). New clients should use `optionFields` (ordered fields: `id`, `kind`, `label`, `choices`, `default`, `required`, optional `when` with a controlling `field` and allowed `values`), `extensions`, `readOnly` and `gui`. `gui:false` means the simple file form intentionally does not offer that action; compatible clients may invoke it explicitly. Conditional fields apply only when the controlling value matches. Values are validated whether provided or defaulted; inactive fields are not forwarded. `image.resize` accepts side, fit or fill with bounded pixel dimensions; `image.ocr` accepts installed language identifiers; page ranges, checksums and times are checked before running the native backend. A client must inspect installed dependencies and not assume format support from an extension.

`extensions` describes picker hints, not a proof of MIME or native codec support. `image.compress` specifically retains the output format: the resolved local paths must select PNG, JPEG (including `.jpeg` and `.jpe`), WebP, AVIF, HEIC or JXL output; a path without a suffix retains the existing PNG default. The owner checks the entire batch before linking, encoding or publishing any image, and suggests Convert for other suffixes. A client must not reject a symlink or extensionless input merely from its displayed filename; native content and codec checks still apply.

For image crop, first invoke `image.frame` with a single local input, optional boolean `preview` (returns oriented width/height, `sourceStamp` and an optional bounded preview, no output files). Then invoke `image.crop` on the same input with `x`, `y`, `cropWidth`, `cropHeight`, `sourceStamp` as strings and optional `outputSize`. The source-stamp and frame checks prevent silently using a stale selection; the original is preserved. These actions are explicitly discoverable but the standalone file form hides them until a real crop canvas exists. Never infer a new source stamp or use it as an authorization token.

The typed descriptor extension does not alter the v1 envelope, `options` map compatibility or terminal result shape. Existing clients can keep calling their previous defaults. The old Shell worker must preserve cancellability/progress and only fallback on a pre-dispatch unsupported capability; don't replay a started write.

`ocr.languages` is a read-only discovery action with zero inputs; it returns installed language IDs using the engine’s existing local probe. This is separate from the side-effect-free metadata catalog command.

## Structured barcode results

`image.barcode` accepts optional boolean `qrOnly` (default false). It returns the existing joined `text`, `summary` and file-job result fields, plus `codes` and `truncated`. Each code includes `type`, `inputIndex`, `bounds` (four oriented image pixel coordinates or null), and exact UTF-8 `text` including spaces, tabs and CR/LF. Non-UTF-8 payloads have `text:null`, `encoding:"base64"` and `dataBase64`; never infer a character encoding or open a decoded URL automatically. `summary` counts symbols, not lines. File inputs are untouched; outputs are empty. Consumers should check typed QR-only discovery, `inputIndex`, bounds against actual image size and limits before displaying them.

The local ZBar XML decoder uses explicit QR binary mode so valid UTF-8 byte payloads are not changed by a locale/encoding guess. Preserve literal CR in CDATA, reject DTDs/entities outside CDATA, bound stdout/stderr (2 MiB each), 64 codes, 8 KiB/code and 128 KiB total returned bytes. For XML Base64 records, a bounded raw re-read verifies byte lengths, delimiters and unaffected XML data; the [ZBar signed-byte Base64 bug](https://github.com/mchehab/zbar/pull/311) is real on the tested 0.23.93 build. This is a read-only verification step, not a second file job or fallback after an attempted write. If the records cannot be reconciled, fail explicitly; corrected multi-symbol positional metadata is withheld when it cannot be verified. No decoder diagnostics containing data are forwarded.

## PDF password operations

`pdf.lock` and `pdf.unlock` each require one local PDF and a nonempty string `password` (`kind:"secret"`, `sensitive:true`). Do not trim whitespace, log it, use it in a process argument or persist it. The standalone form masks password inputs, requires local confirmation of new passwords (confirmation is never sent to the runner) and clears both on dispatch. Lock checks qpdf 11.7+ before creating a password argument file, then uses AES-256 (new user password limited to 127 UTF-8 bytes to avoid truncation and a separate random, nonretained owner password); unlock requires the correct password of the document. No password guessing or bypass. See [qpdf encryption options](https://qpdf.readthedocs.io/en/stable/cli.html#encryption). The native password options are written into an exclusive 0600 argument file inside the private job directory and removed on completion/failure/cancellation. Secret-bearing native diagnostics are redacted; the originals are never overwritten, output names are fresh, and protected/unlocked copies use mode 0600. Cancellation can leave no guarantee of forensic erasure; normal temporary file deletion is the intended retention boundary.


### Archives

`archive.create`: format `zip` (default), `7z`, or `tar.zst`; select 1–100 files. `archive.extract`: select 1–20 files; optional `password` is a sensitive string, preserved exactly, with no line breaks or NUL. Empty password is omitted. ZIP/JAR (stored/deflated, unencrypted) and plain TAR have no additional backend. Other ZIP methods or encryption may require 7z. RAR support depends on the installed 7z build.

Discovery adds `requiresByChoice` / `missingByChoice` maps keyed by format, and `requiresByExtension` / `missingByExtension` maps keyed by filename suffix (without leading dot). These supplement common `requires` and `missing`, not replace them. Clients should match the longest suffix and check the actual selected format or file names.

Extraction limits: 10,000 archive entries, 20,000 materialized paths, 1 GiB per member and 2 GiB expanded bytes per job; bounded metadata, 15-minute shared extraction deadline. Unsafe, conflicting, duplicate, linked and special entries are rejected; output is regular files/private directories with no archived permission restoration. Native 7z uses a bounded listing and literal member stdout; native writes never control output paths. TAR is parsed without extractall. No automatic extraction of nested archives. ZIP native fallback and RAR depend on installed codec support. No password in process arguments or native errors. No overwrite; original file retained. See README for the limits and alpha platform scope.


### Portable video and local speech

- `media.vertical`: 1–10 inputs; `fit` crop/blur, `marks` on/off (standalone plain caption enabled/disabled), optional `title` (literal single-line text up to 200 characters), optional `start` / `end`. Output 1080×1920 H.264, mixed audio where present. Captions need Fontconfig and a font covering the characters; missing coverage is reported. The host's configurable branded overlay is not supplied by the standalone form.
- `media.subtitles`: 1–5 audio/video files, language auto or supported identifier, format srt/vtt, words 5/7/12, burn no/yes (requires video/libass). One process handles the batch with cached small model.
- `media.silence`: one audio/video file, language, padding small/normal/loose, subtitles no/yes. Auto-editor's local loudness edit plus padded spoken ranges; when requested, subtitles come from the actual cut result. Missing speech refuses a cut/cue publication.
- Speech inputs use bounded private 16 kHz mono PCM, no playlist/network demuxer. `--local_files_only True`, offline HuggingFace environment, no inherited API tokens, no automatic model download or online retry. Trusted installed helpers are not an OS sandbox. Timing JSON is bounded and validated before cues or edit ranges, private output copies, cancellation and job cleanup, three-hour total deadline. Backend probes detect executable presence, not cached model or codec eligibility.


### Trusted host library v1

The combined review candidate advertises `hostProtocol: 1` alongside `qrProtocol: 1`, four QR themes and the typed file-operation catalog. This is additive; existing one-shot CLI protocol 1 is unchanged. Install the same reviewed package into the host Python environment. Do not dynamically add paths provided by an executable or import bare helper modules from another checkout. The package's engine imports are namespaced to avoid accidentally executing host copies.

```python
from pentad_tools.host import FileSession, HOST_PROTOCOL

assert HOST_PROTOCOL == 1
job = FileSession()
# Run synchronously on a host-owned worker thread; progress receives 0..1.
result = job.run({"operation": "checksum", "inputs": [], "text": "example", "options": {}},
                 progress=lambda fraction: None)
# The host may call job.cancel() on another thread, including before dispatch.
```

A FileSession is single-use; each request owns its cancellation state and native child groups. It does not configure signals or start UI. Host cancellation must be propagated during work and shutdown, and the host must wait for terminal cleanup. Successful results retain file.run's shape. Failures add bounded machine-readable `errorCode` and user-facing `reason`, with `cancelled: true` for cancellation or timeout. Never restart a job that may have published output. Library API presence is checked separately from CLI availability: a pipx package can expose a CLI without being importable by the host interpreter. No fallback to a risky legacy writer after a terminal owner error. For text checksum, pass `text` (maximum 256 KiB UTF-8) and optionally zero local files; the file-selection catalog retains its existing minimum and adds `acceptsText: true`.

The alpha candidate is not a released package. Downstream packaging must pin the reviewed source revision and verified release artifact, and test QR rendering, structured barcode decoding and file jobs against the same installed artifact before dropping legacy code.
