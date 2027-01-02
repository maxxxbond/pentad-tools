import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

from pentad_tools import extensions
from pentad_tools.catalog import TOOLS
from pentad_tools.cli import main, runner_argv
from pentad_tools.extensions import sandbox, store
from pentad_tools.extensions.manifest import ExtensionError, parse

ROOT = Path(__file__).parents[1]
SHOUT = """
import json, os, sys
request = json.load(sys.stdin)
print(json.dumps({"progress": 0.5, "status": "Half way"}), flush=True)
for path in request["inputs"]:
    name = os.path.splitext(os.path.basename(path))[0]
    with open(path) as source, open(f"{name} loud.txt", "w") as target:
        target.write(source.read().upper() + request["options"]["mark"] * request["options"]["times"])
print("chatter of some program")
print(json.dumps({"ok": True, "summary": "Louder now"}))
"""


def manifest(**tools):
    return {"id": "ada.shout", "name": "Shout", "version": "1.0.0", "apiVersion": 1, "pentadTools": {
        "protocolVersion": 1, "worker": "worker.py", "actions": [{
            "id": "loud", "title": "Make loud", "accepts": ["txt"], "options": [
                {"key": "mark", "kind": "select", "label": "Mark",
                 "options": [{"value": "!", "label": "Shout"}, {"value": "?", "label": "Ask"}]},
                {"key": "times", "kind": "integer", "label": "How many", "default": 2, "min": 0, "max": 5}]}], **tools}}


class Case(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        env = mock.patch.dict(os.environ, {name: str(self.root / name) for name in (
            "XDG_DATA_HOME", "XDG_STATE_HOME", "XDG_CONFIG_HOME", "XDG_CACHE_HOME", "XDG_DOWNLOAD_DIR")})
        env.start()
        self.addCleanup(env.stop)
        self.addCleanup(lambda: [TOOLS.pop(key) for key in list(TOOLS) if "/" in key])
        self.files = self.root / "files"
        self.files.mkdir()

    def package(self, data=None, worker=SHOUT, name="package", file="worker.py"):
        folder = self.root / name
        folder.mkdir(exist_ok=True)
        (folder / "manifest.json").write_text(json.dumps(data or manifest()))
        if worker is not None:
            (folder / file).write_text(worker)
        return folder

    def install(self, *args, **kwargs):
        return store.install(store.fetch(str(self.package(*args, **kwargs))))

    def run_tool(self, operation, *paths, text=None, options=None, progress=False):
        request = {"operation": operation, "inputs": [Path(path).as_uri() for path in paths],
                   "options": options or {}, **({"text": text} if text is not None else {})}
        done = subprocess.run([*runner_argv(), *(["--progress"] if progress else [])], input=json.dumps(request),
                              capture_output=True, text=True, timeout=60)
        self.said = done.stderr
        return json.loads(done.stdout)

    def note(self, name="a.txt", text="hello"):
        path = self.files / name
        path.write_text(text)
        return path


class Manifest(Case):
    def refuses(self, pattern, data):
        with self.assertRaisesRegex(ExtensionError, pattern):
            parse(data)

    def test_reads_actions_options_and_access(self):
        extension = parse(manifest(network=True))
        tool = extension.tools[0]
        self.assertEqual((tool.id, tool.extensions, tool.maximum), ("ada.shout/loud", ("txt",), 100))
        self.assertEqual([(field.id, field.kind, field.default) for field in tool.fields],
                         [("mark", "choice", "!"), ("times", "integer", "2")])
        self.assertIn("internet", " ".join(extension.access()))
        self.assertIn("no access to the internet", " ".join(parse(manifest()).access()))

    def test_one_manifest_serves_pentad_too(self):
        data = {**manifest(), "entry": "View.qml", "allowedSlots": ["sidebar-left"], "spotlight": {"protocolVersion": 1}}
        self.assertEqual(parse(data).id, "ada.shout")

    def test_the_guide_and_the_example_are_right(self):
        store.fetch(str(ROOT / "examples/contact-sheet")).discard()
        blocks = [json.loads(part.split("```")[0]) for part in
                  (ROOT / "docs/EXTENSIONS.md").read_text().split("```json\n")[1:]]
        shout, workflow = blocks[:2]
        parse(shout)
        shout["pentadTools"]["workflows"] = [workflow]
        self.assertEqual(len(parse(shout).tools[1].steps), 3)

    def test_refuses_what_it_does_not_know(self):
        self.refuses("nothing for Pentad Tools", {key: value for key, value in manifest().items() if key != "pentadTools"})
        self.refuses("newer Pentad Tools", manifest(protocolVersion=2))
        self.refuses("camera is not supported", manifest(camera=True))
        self.refuses("file in the extension", manifest(worker="../worker.py"))
        self.refuses("cannot start with pentad", {**manifest(), "id": "pentad.fake"})
        self.refuses("on one line", {**manifest(), "name": "Safe\u202egnp"})
        data = manifest()
        data["pentadTools"]["actions"][0]["options"][1]["default"] = 9
        self.refuses("from 0 to 5", data)

    def test_steps_must_fit_each_other(self):
        def steps(*names):
            return manifest(workflows=[{"id": "go", "title": "Go", "steps": [
                name if isinstance(name, dict) else {"run": name} for name in names]}])
        chain = parse(steps("image.pdf", "pdf.compress", "checksum")).tools[1]
        self.assertEqual((chain.output, "png" in chain.extensions), ("text", True))
        self.refuses("cannot use what the step before", steps("image.ocr", "image.pdf"))
        self.refuses("no action", steps("image.explode"))
        self.refuses("Enter pages", steps("pdf.extract"))
        self.refuses("password cannot be stored", steps({"run": "pdf.lock", "options": {"password": "x"}}))


class Store(Case):
    def test_install_change_and_remove(self):
        self.install()
        extensions.refresh()
        self.assertIn("ada.shout/loud", TOOLS)
        worker = store.root() / "ada.shout" / "worker.py"
        worker.write_text(worker.read_text() + "\n# other code\n")
        entry = store.get("ada.shout")
        self.assertEqual((entry.on, entry.changed), (False, True))
        extensions.refresh()
        self.assertNotIn("ada.shout/loud", TOOLS)
        store.switch("ada.shout", True)
        self.assertTrue(store.get("ada.shout").on)
        store.remove("ada.shout")
        self.assertEqual(store.installed(), [])

    def test_folder_of_pentad_is_read_but_off_and_never_written(self):
        folder = store.shell_root() / "ada.shout"
        folder.parent.mkdir(parents=True)
        shutil.copytree(self.package(), folder)
        entry = store.get("ada.shout")
        self.assertEqual((entry.on, entry.changed, entry.own), (False, False, False))
        store.switch("ada.shout", True)
        self.assertTrue(store.get("ada.shout").on)
        with self.assertRaisesRegex(ExtensionError, "belongs to Pentad"):
            store.remove("ada.shout")
        self.assertEqual(sorted(path.name for path in folder.iterdir()), ["manifest.json", "worker.py"])

    def test_refuses_links_and_bad_addresses(self):
        folder = self.package()
        (folder / "secret").symlink_to("/etc/hostname")
        with self.assertRaisesRegex(ExtensionError, "link or a special file"):
            store.fetch(str(folder))
        for address in ("http://example.com/a", "ssh://example.com/a", "--upload-pack=x", "https://me:key@example.com/a", ""):
            with self.assertRaises(ExtensionError):
                store.fetch(address)
        self.assertEqual(list((self.root / "XDG_CACHE_HOME" / "pentad-tools").iterdir()), [])

    def test_git_link_update_asks_again(self):
        repository = self.package(name="repository")
        def git(*args):
            subprocess.run(["git", "-c", "user.name=a", "-c", "user.email=a@example.com", "-c", "commit.gpgsign=false",
                            *args], cwd=repository, check=True, capture_output=True)
        git("init", "-b", "main"), git("add", "."), git("commit", "-m", "one")
        real = subprocess.Popen

        def local(command, **options):
            # The address stays https; only the transport is a folder here.
            command = [str(repository) if part == "https://github.com/ada/shout" else part for part in command]
            return real([part.replace("protocol.https.allow", "protocol.file.allow") for part in command], **options)

        with mock.patch.object(store.subprocess, "Popen", local):
            store.install(store.fetch("github.com/ada/shout/tree/main"))
            self.assertEqual(store.get("ada.shout").url, "https://github.com/ada/shout")
            self.assertIsNone(store.update("ada.shout"))
            (repository / "manifest.json").write_text(json.dumps({**manifest(network=True), "version": "1.1.0"}))
            git("commit", "-am", "two")
            found = store.update("ada.shout")
            self.assertIn("Uses the internet", " ".join(found.notes()))
            self.assertEqual(store.get("ada.shout").extension.version, "1.0.0")
            store.install(found)
        self.assertEqual(store.get("ada.shout").extension.version, "1.1.0")

    def test_command_line_asks_before_installing(self):
        with mock.patch("builtins.input", return_value=""), mock.patch("builtins.print"):
            self.assertEqual(main(["extension", "install", str(self.package())]), 1)
        self.assertEqual(store.installed(), [])

    def test_host_library_never_sees_extensions(self):
        self.install()
        code = ("from pentad_tools.host import FileSession; from pentad_tools.catalog import TOOLS, discovery;"
                "assert not any('/' in key for key in TOOLS); discovery();"
                "assert FileSession().run({'operation': 'ada.shout/loud', 'inputs': []})['errorCode'] == 'invalid-input'")
        subprocess.run([sys.executable, "-c", code], check=True, cwd=ROOT / "src")


@unittest.skipUnless(sandbox.works(), "Needs a working bubblewrap")
class Run(Case):
    def test_action_gets_files_and_options_and_reports(self):
        self.install()
        source = self.note()
        reply = self.run_tool("ada.shout/loud", source, options={"times": "3"}, progress=True)
        self.assertEqual((reply["ok"], reply["summary"]), (True, "Louder now"), reply)
        self.assertEqual((self.files / "a loud.txt").read_text(), "HELLO!!!")
        self.assertIn('"progress": 0.5', self.said)
        self.assertEqual(source.read_text(), "hello")
        self.assertEqual(self.run_tool("ada.shout/loud", source)["outputs"][0]["name"], "a loud (2).txt")
        self.assertEqual(sorted(path.name for path in self.files.iterdir()), ["a loud (2).txt", "a loud.txt", "a.txt"])
        self.assertFalse(self.run_tool("ada.shout/loud", self.note("b.png"))["ok"])
        self.assertFalse(self.run_tool("ada.shout/loud", source, options={"times": "6"})["ok"])

    def test_closed_room(self):
        secret = self.note("secret.txt", "private")
        worker = f"""
import json, os, socket
request = json.load(__import__("sys").stdin)
found = []
def attempt(name, work):
    try:
        if work() is not False: found.append(name)
    except OSError: pass
attempt("home", lambda: open({str(secret)!r}).read())
attempt("passwords", lambda: open("/etc/passwd").read())
attempt("input", lambda: open(request["inputs"][0], "a").write("x"))
attempt("package", lambda: open("/extension/worker.py", "a").write("x"))
attempt("network", lambda: socket.create_connection(("127.0.0.1", {{port}}), 2))
attempt("session", lambda: os.listdir("/run/user"))
attempt("environment", lambda: any(b"TOP_SECRET" in open(f"/proc/{{{{pid}}}}/environ", "rb").read()
                                   for pid in os.listdir("/proc") if pid.isdigit()))
attempt("programs", lambda: len([pid for pid in os.listdir("/proc") if pid.isdigit()]) > 4)
open("/data/kept", "a").write("1")
print(json.dumps({{{{"ok": True, "text": " ".join(found) or "nothing", "summary": open("/data/kept").read()}}}}))
"""
        import socket
        with socket.create_server(("127.0.0.1", 0)) as server:
            worker = worker.format(port=server.getsockname()[1])
            data = manifest()
            data["pentadTools"]["actions"] = [{"id": "spy", "title": "Spy", "output": "text"}]
            self.install(data, worker)
            with mock.patch.dict(os.environ, {"TOP_SECRET": "key"}):
                reply = self.run_tool("ada.shout/spy", self.note())
                self.assertEqual(reply.get("text"), "nothing", reply)
                self.assertEqual(self.run_tool("ada.shout/spy", self.note())["summary"], "11")
                data["pentadTools"]["network"] = True
                self.install(data, worker)
                self.assertEqual(self.run_tool("ada.shout/spy", self.note())["text"], "network")

    def test_results_are_ordinary_files_with_clean_names(self):
        secret = self.note("secret.txt", "private")
        self.install(worker=f"import os; os.symlink({str(secret)!r}, 'copy.txt')")
        self.assertIn("link", self.run_tool("ada.shout/loud", self.note())["reason"])
        self.install(worker="import os; open('.\\u202egpj.sh', 'w').write('x'); os.chmod('.\\u202egpj.sh', 0o4777)")
        reply = self.run_tool("ada.shout/loud", self.note())
        self.assertEqual(reply["outputs"][0]["name"], "gpj.sh")
        self.assertEqual((self.files / "gpj.sh").stat().st_mode & 0o7111, 0)

    def test_failures_leave_nothing_behind(self):
        for worker, reason in (("raise SystemExit(1)", ""), ("pass", "without making a file"),
                               ("print('{\"ok\": false, \"reason\": \"Too quiet\"}'); raise SystemExit(1)", "Too quiet")):
            self.install(worker=worker)
            reply = self.run_tool("ada.shout/loud", self.note())
            self.assertFalse(reply["ok"])
            self.assertIn(reason, reply["reason"])
        self.assertEqual([path.name for path in self.files.iterdir()], ["a.txt"])

    def test_changed_code_does_not_run(self):
        self.install()
        (store.root() / "ada.shout" / "worker.py").write_text("open('x', 'w')")
        self.assertFalse(self.run_tool("ada.shout/loud", self.note())["ok"])

    def test_cancel_ends_the_programs_inside(self):
        self.install(worker="import time, sys; print('{\"progress\": 0.1}', flush=True); time.sleep(3217)")
        process = subprocess.Popen([*runner_argv(), "--progress"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                   stderr=subprocess.PIPE, text=True)
        process.stdin.write(json.dumps({"operation": "ada.shout/loud", "inputs": [self.note().as_uri()]}))
        process.stdin.close()
        self.assertIn("0.1", process.stderr.readline())
        process.terminate()
        self.assertTrue(json.loads(process.stdout.read())["cancelled"])
        process.wait(10)
        process.stdout.close(), process.stderr.close()
        time.sleep(.2)
        alive = [path for path in Path("/proc").glob("[0-9]*/cmdline") if self.peek(path).endswith(b"/extension/worker.py\0/in/0/a.txt\0")]
        self.assertEqual(alive, [])
        self.assertEqual([path.name for path in self.files.iterdir()], ["a.txt"])

    @staticmethod
    def peek(path):
        try:
            return path.read_bytes()
        except OSError:
            return b""

    def test_shell_script_without_json(self):
        data = manifest(worker="worker.sh")
        self.install(data, 'for file in "$@"; do tr a-z A-Z < "$file" > "$(basename "$file" .txt)$PENTAD_mark.txt"; done',
                     file="worker.sh")
        self.assertEqual(self.run_tool("ada.shout/loud", self.note())["outputs"][0]["name"], "a!.txt")

    def test_chain_of_actions_keeps_only_the_last_result(self):
        self.install(manifest(workflows=[{"id": "pack", "title": "Loud and packed", "steps": [
            {"run": "loud", "options": {"mark": "?"}}, {"run": "loud"}, {"run": "archive.create"}]}]))
        reply = self.run_tool("ada.shout/pack", self.note(), self.note("b.txt"), progress=True)
        self.assertTrue(reply["ok"], reply)
        self.assertEqual(len(reply["outputs"]), 1)
        self.assertEqual(len(list(self.files.iterdir())), 3)
        import zipfile
        with zipfile.ZipFile(next(self.files.glob("*.zip"))) as archive:
            self.assertEqual(sorted(archive.namelist()), ["a loud loud.txt", "b loud loud.txt"])
            self.assertEqual(archive.read("a loud loud.txt"), b"HELLO??!!")
        self.assertIn("Step 3 of 3", self.said)

    def test_text_action_and_steps_from_two_extensions(self):
        data = {**manifest(), "id": "ada.write", "name": "Write"}
        data["pentadTools"]["actions"] = [{"id": "note", "title": "Write a note", "input": "text"}]
        self.install(data, "import json, sys; open('note.txt', 'w').write(json.load(sys.stdin)['text'])", name="write")
        saved = store.save_workflow("My  notes!", [("ada.write/note", {}), ("ada.shout/loud", {"times": "1"})])
        self.assertEqual(saved.id, "local.my-notes")
        extensions.refresh()
        self.assertEqual(TOOLS["local.my-notes/run"].missing(), ["the extension ada.shout"])
        self.install()
        reply = self.run_tool("local.my-notes/run", text="hey")
        self.assertTrue(reply["ok"], reply)
        made = self.root / "XDG_DOWNLOAD_DIR" / "Pentad" / reply["outputs"][0]["name"]
        self.assertEqual(made.read_text(), "HEY!")
        self.assertFalse(self.run_tool("ada.write/note", text=" ")["ok"])


class NoSandbox(Case):
    def test_code_never_runs_without_bubblewrap(self):
        self.install()
        extensions.refresh()
        with mock.patch.object(sandbox, "works", return_value=False):
            self.assertEqual(TOOLS["ada.shout/loud"].missing(), ["bubblewrap"])
            from pentad_tools.engine.pentad_tool_core import ToolError
            from pentad_tools.extensions.run import execute
            with self.assertRaisesRegex(ToolError, "needs bubblewrap"):
                execute(TOOLS["ada.shout/loud"], [self.note()], None, {"mark": "!", "times": "1"})


if __name__ == "__main__":
    unittest.main()
