# Extensions and workflows

An extension adds tools made by somebody else. A workflow runs several tools one after another, and can mix the built-in ones with those of your extensions.

- [Use them](#use-them)
- [What an extension can reach](#what-an-extension-can-reach)
- [Make your own](#make-your-own)

## Use them

You need `git` to install from a link, and [bubblewrap](https://github.com/containers/bubblewrap) (`bwrap`) to run the code of an extension. Both are in every large distribution.

**Install.** Scroll to **Add extensions**, paste a link that starts with `https://`, and press **Open**. You see what the extension adds and what it may do. Nothing is installed until you press **Install**. Its tools then stand in the list beside the others.

A link can point at a folder inside a repository, such as `https://github.com/name/repository/tree/main/folder` or `https://example.org/repository#folder`. A folder on your computer works too.

**Look after them.** The same page switches an extension off, looks for a newer version and removes it. An update shows what it may do before it replaces anything.

**Use one result in the next tool.** After a job, press **Use in another tool** and choose the next one. After two or more steps in a row, **Save as workflow** keeps them, with their settings, as one tool of your own. Steps with a password cannot be saved.

Without the panel:

```sh
pentad-tools extension install https://github.com/maxxxbond/pentad-downloader
pentad-tools extension list
pentad-tools extension update maxxxbond.downloader
pentad-tools extension off maxxxbond.downloader
pentad-tools extension remove maxxxbond.downloader
```

Extensions of the [Pentad](https://github.com/maxxxbond/pentad) shell that also have tools for this app appear on the page by themselves, switched off until you allow them here.

## What an extension can reach

The code of an extension runs in a closed room made by bubblewrap, and only while its job runs.

| It can | It cannot |
| --- | --- |
| Read the files you give it, and the names of the folders they are in | Change or delete those files |
| Write results, which are then saved under new names | Overwrite a file you have |
| Use the programs installed on your system | See your home folder, or programs installed in it |
| Keep things in a folder of its own, removed together with it | See your desktop session, your browser, your keys or other programs |
| Use the network, if it asks for it and the page says so | Use the network otherwise |
| Use the graphics card, if it asks for it and the page says so | Use other devices |

Two things to know before you install one:

- An extension that uses the internet can send away what you give it. It can also reach services on your computer and on your local network. Give such an extension only files you would show its author.
- The room is a strong wall, not a proof. It depends on bubblewrap and on your kernel. Add only what you trust.

Without a working bubblewrap the code does not run at all. Workflows made only of built-in tools need no bubblewrap, because there is no foreign code in them.

What you allowed is the exact content you saw. If a file of the extension changes later, the extension switches itself off until you allow it again.

Inside the room there is no sign-in of your browser, so a downloader cannot use it. Programs from `pipx` or a virtual environment in your home folder are not there either; install them for the whole system.

## Make your own

An extension is a folder, usually a git repository, with a `manifest.json` and a program. [examples/contact-sheet](../examples/contact-sheet) is a complete one: a manifest and six lines of shell.

```json
{
  "id": "ada.shout",
  "name": "Shout",
  "version": "1.0.0",
  "apiVersion": 1,
  "pentadTools": {
    "protocolVersion": 1,
    "worker": "worker.py",
    "actions": [
      {
        "id": "loud",
        "title": "Make loud",
        "accepts": ["txt"],
        "options": [{ "key": "mark", "kind": "text", "label": "Put at the end", "default": "!" }]
      }
    ]
  }
}
```

```python
import json, os, sys

request = json.load(sys.stdin)
for number, path in enumerate(request["inputs"]):
    print(json.dumps({"progress": number / len(request["inputs"]), "status": "Shouting"}), flush=True)
    with open(path) as source, open(os.path.basename(path), "w") as target:
        target.write(source.read().upper() + request["options"]["mark"])
print(json.dumps({"ok": True, "summary": "Louder now"}))
```

Check it with `pentad-tools extension check FOLDER`, and install it with `pentad-tools extension install FOLDER`.

### One manifest for Pentad too

The file is the same `manifest.json` that the Pentad shell reads for its widgets. Everything for this app is in the `pentadTools` block, which the shell leaves alone, and this app leaves the shell's keys alone. So one repository can hold a widget for Pentad and tools for everybody else; [Download](https://github.com/maxxxbond/pentad-downloader) does that. The exception is a shell package with `"kind": "extension"`: the shell is strict about those and refuses the extra block.

`id`, `name`, `version`, `apiVersion` and `requires` are shared. An `id` is lower-case words joined by dots or dashes, and cannot start with `pentad.`. `requires` lists programs as `{ "command", "package", "optional", "purpose" }`. If one that is not optional is missing, the tools are shown as unavailable.

### The `pentadTools` block

| Key | Meaning |
| --- | --- |
| `protocolVersion` | `1` |
| `worker` | The program. `.py` runs with `python3`, `.sh` with `sh`; anything else must be executable. |
| `network` | `true` if it uses the internet |
| `graphics` | `true` if it uses the graphics card |
| `actions` | Tools that run the worker |
| `workflows` | Tools made of steps. An extension may hold only these, and then it has no worker. |

Up to 24 actions and workflows together. An unknown key is an error, so a typing mistake does not go unnoticed.

**An action** has `id` and `title`, and may have:

| Key | Meaning |
| --- | --- |
| `verb` | The word on the button; `Run` if left out |
| `purpose` | One line for the list |
| `icon` | `extension`, `audio-file`, `compress`, `content-cut`, `fingerprint`, `folder-zip`, `gif-box`, `image`, `link`, `lock`, `movie`, `ocr`, `palette`, `picture-as-pdf`, `qr-code-2`, `short-text`, `swap-horiz`, `tag` or `text-snippet` |
| `input` | `files` (the default) or `text`, such as a link |
| `accepts` | File endings without the dot; all files if left out |
| `minimum`, `maximum` | How many files, from 1 to 100 |
| `output` | `files` (the default) or `text` |
| `options` | Up to 24 fields |

Under the round buttons there is room for about ten letters of a title, so start it with the word that matters.

**An option** is written like a Pentad setting: `key`, `label`, `kind`, and if needed `help`, `default`, `required` and `showWhen` (`{ "key": "mode", "equals": "auto" }`). The kinds are `select` (with `options` of `value` and `label`), `boolean`, `text` and `integer` (with `min` and `max`).

**A workflow** has the same words and `steps`, from 1 to 20:

```json
{
  "id": "light-pdf",
  "title": "Light PDF",
  "steps": [
    { "run": "image.resize", "options": { "size": "1920" } },
    { "run": "image.pdf" },
    { "run": "pdf.compress", "options": { "level": "ebook" } }
  ]
}
```

`run` names an action of the same extension, a built-in operation from `pentad-tools list`, or an action of another extension as `its.id/action`. Each step gets what the step before made. A tool for one file runs once for each file. Only the last results are kept. A workflow cannot be a step of another.

### What the worker gets and gives

It starts in an empty folder, `/out`. Everything it leaves there is a result. The extension is at `/extension`, read-only. `HOME` is `/data`, which stays between runs.

On standard input there is one JSON object:

```json
{"protocolVersion":1,"action":"loud","inputs":["/in/0/notes.txt"],"options":{"mark":"!"},"output":"/out"}
```

An action with `"input": "text"` also gets `text`. For short scripts the same is there in another form: the inputs as arguments, `PENTAD_ACTION`, and each option as `PENTAD_<key>`, where a boolean is `1` or empty.

It answers with lines of JSON. Other output is ignored.

- `{"progress": 0.4, "status": "Reading page 4"}` as often as it likes.
- `{"ok": true, "summary": "4 pages"}` at the end, with `text` if the output is a text.
- `{"ok": false, "reason": "The file is empty"}` if it could not do it. The reason is shown to the person, so write it for them.

A script that just ends without an error counts as done. Cancel ends the worker and removes what it made. A job may take up to six hours.

Limits: 2,000 files and 50 MB for an extension, 20 MB for one file, no links inside; 1,000 files in a result.
