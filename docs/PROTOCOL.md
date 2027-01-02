# File-run, version 1

One invocation: `pentad-tools run --protocol 1`. Standard input = one UTF-8 JSON object, up to 1 MiB. No server, network or continuous session. Version selection is part of the command, not the document. Different from the resident worker's JSONL envelope; the contents correspond to the worker's `file.run` payload. Discovery: `pentad-tools list`. It returns an object with `protocol:1` and the operations supported by this binary. Callers must inspect capabilities rather than assume that all Pentad operations exist.

Required request: string `operation`, array `inputs` of absolute local `file://` URIs. Optional object `options` (currently at most one enumerated string; see discovery). Reject unknown top-level properties or options, remote inputs, invalid counts and unsupported protocols. No embedded file contents, keys, shell commands or text inputs in this edition.

Encode file names with a file URI builder such as Python `Path.as_uri()`.
Raw controls, leading spaces, malformed percent escapes and query or fragment
delimiters are invalid. Literal `%`, `?` and `#` in names use `%25`, `%3F` and `%23`.

Object keys must be unique, including inside `options`. The runner rejects ambiguous requests before starting any operation.

One JSON object on stdout then exit. On success: `{"ok":true,...}`; operations producing files return `outputs` with `kind,uri,name,sizeBytes,mimeType`; text operations can return `text`. On failure: `{"ok":false,"reason":"..."}`, optionally `cancelled:true`. A terminal success exits 0; a normal negative result exits 1. Do not treat stderr as a result. The host must also handle process startup failure, crash or cancellation before a result. Terminate by SIGTERM. Human messages are not stable machine codes. Output paths are allocated by the helper, not guessed by the UI. Files are local; each OS converter has its own installed codecs and security policy.

No cloud fallback. Adding a local operation requires a registry declaration, a worker implementation or existing upstream operation, and contract/interaction tests. No compositor adapter is required for these filesystem actions.
