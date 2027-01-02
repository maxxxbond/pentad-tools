"""Archive owner parity and hostile-input regression tests; no desktop or network."""
import io
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tarfile
import time
import unittest
from unittest.mock import patch
import zipfile

from pentad_tools.catalog import TOOLS, discovery, validate_options
from pentad_tools.engine import pentad_tool_archive as archive
from pentad_tools.engine import pentad_tool_core as core
import test_standalone as standalone


class ArchiveTests(unittest.TestCase):
    setUp = standalone.Contract.setUp
    run_raw = standalone.Contract.run_raw
    job = standalone.Contract.job

    def no_work(self):
        self.assertEqual(list(self.root.glob(".pentad-tool-*")), [])

    def extracted(self, result):
        self.assertTrue(result["ok"], result)
        folder = self.root / result["outputs"][0]["name"]
        self.assertTrue(folder.is_dir())
        return folder

    def test_selected_backend_discovery_and_optional_password(self):
        extract, create = TOOLS["archive.extract"], TOOLS["archive.create"]
        self.assertEqual(validate_options(extract, {}), {})
        self.assertEqual(validate_options(extract, {"password": ""}), {})
        password = "  fixture Київ 💙  "
        self.assertEqual(validate_options(extract, {"password": password}), {"password": password})
        with self.assertRaises(ValueError):
            validate_options(extract, {"password": "no\nline"})
        with patch("pentad_tools.catalog.which", side_effect=lambda c: None if c in ("7z", "zstd") else c):
            ops = {op["id"]: op for op in discovery()["operations"]}
            self.assertEqual(ops["archive.create"]["missingByChoice"], {"zip":[],"7z":["7z"],"tar.zst":["zstd"]})
            self.assertEqual(ops["archive.extract"]["missingByExtension"]["tar"], [])
            self.assertEqual(ops["archive.extract"]["missingByExtension"]["tar.zst"], ["zstd"])
            self.assertEqual(create.missing(values={"format":"zip"}), [])
            self.assertEqual(create.missing(values={"format":"tar.zst"}), ["zstd"])
            self.assertEqual(extract.missing(names=["file.TAR"]), [])
            self.assertEqual(extract.missing(names=["file.TAR.ZST","file.7z"]), ["zstd","7z"])

    @unittest.skipUnless(shutil.which("7z") and shutil.which("tar") and shutil.which("zstd"), "Requires native archivers")
    def test_native_roundtrip_literal_names_duplicates_and_collision(self):
        inputs = {}
        for name, value in (("@ -test.txt", b"alpha"), ("wild*card.txt", b"beta"), ("--leading.txt", b"gamma"),
                            ("Київ 💙.txt", b"delta"), ("empty", b"")):
            path = self.root / name
            path.write_bytes(value)
            inputs[path] = value
        sub = self.root / "sub"
        sub.mkdir()
        duplicate = sub / "@ -test.txt"
        duplicate.write_bytes(b"other")
        inputs[duplicate] = b"other"
        expected = {p.name: data for p, data in list(inputs.items())[:-1]}
        expected["@ -test (2).txt"] = b"other"
        for fmt in ("zip", "7z", "tar.zst"):
            with self.subTest(format=fmt):
                (self.root / ("Archive." + fmt)).write_bytes(b"existing unrelated file")
                result = self.job("archive.create", list(inputs), format=fmt)
                self.assertTrue(result["ok"], result)
                packed = self.root / result["outputs"][0]["name"]
                self.assertEqual(stat.S_IMODE(packed.stat().st_mode), 0o600)
                folder = self.extracted(self.job("archive.extract", [packed]))
                self.assertEqual({p.name:p.read_bytes() for p in folder.iterdir()}, expected)
                self.assertEqual(stat.S_IMODE(folder.stat().st_mode), 0o700)
                self.assertTrue(all(stat.S_IMODE(p.stat().st_mode) == 0o600 for p in folder.iterdir()))
                self.assertEqual((self.root / ("Archive." + fmt)).read_bytes(), b"existing unrelated file")
                self.assertEqual({p:p.read_bytes() for p in inputs}, inputs)
                self.no_work()

    def tar_fixture(self, name, members, mode="w"):
        path = self.root / name
        with tarfile.open(path, mode) as out:
            for entry, payload in members:
                if isinstance(entry, str):
                    entry = tarfile.TarInfo(entry)
                    entry.size = len(payload)
                    entry.mode = 0o777
                out.addfile(entry, io.BytesIO(payload) if payload is not None else None)
        return path

    def test_plain_and_compressed_tar_common_root_and_private_modes(self):
        for suffix, mode in ((".tar","w"), (".tar.gz","w:gz"), (".tar.bz2","w:bz2"), (".tar.xz","w:xz")):
            with self.subTest(suffix=suffix):
                if suffix != ".tar" and not shutil.which({".tar.gz":"gzip", ".tar.bz2":"bzip2", ".tar.xz":"xz"}[suffix]):
                    continue
                root_entry = tarfile.TarInfo(".")
                root_entry.type = tarfile.DIRTYPE
                later = tarfile.TarInfo("./nested")
                later.type = tarfile.DIRTYPE
                sample = self.tar_fixture("source" + suffix, [(root_entry,None),("./nested/one.txt",b"data"),(later,None)], mode)
                data = sample.read_bytes()
                folder = self.extracted(self.job("archive.extract",[sample]))
                self.assertEqual((folder/"one.txt").read_bytes(),b"data")
                self.assertEqual(stat.S_IMODE((folder/"one.txt").stat().st_mode),0o600)
                self.assertEqual(sample.read_bytes(),data)
                self.no_work()

    def test_tar_rejects_traversal_absolute_duplicate_and_conflicts(self):
        outside = self.root / "outside.txt"
        outside.write_bytes(b"untouched")
        cases = [
            [("../outside.txt",b"attack")], [(str(outside),b"attack")],
            [("folder/../../outside.txt",b"attack")], [("C:/outside.txt",b"attack")],
            [("dir\\escape",b"bad")], [("good\nname",b"bad")],
            [("dup",b"a"),("./dup",b"b")], [("a",b"file"),("a/b",b"other")],
            [("a/b",b"other"),("a",b"file")],
        ]
        for idx, members in enumerate(cases):
            with self.subTest(case=idx):
                path = self.tar_fixture("case" + str(idx) + ".tar", [("safe",b"first"),*members])
                before = set(self.root.iterdir())
                result = self.job("archive.extract",[path])
                self.assertFalse(result["ok"],result)
                self.assertEqual(set(self.root.iterdir()),before)
                self.assertEqual(outside.read_bytes(),b"untouched")
                self.no_work()

    def test_tar_rejects_links_special_files_and_oversized_metadata(self):
        for typ in (tarfile.SYMTYPE, tarfile.LNKTYPE, tarfile.FIFOTYPE, tarfile.CHRTYPE):
            with self.subTest(type=typ):
                entry = tarfile.TarInfo("link")
                entry.type = typ
                entry.linkname = "../outside"
                path = self.tar_fixture("special-" + str(typ[0]) + ".tar", [(entry,None)])
                self.assertFalse(self.job("archive.extract",[path])["ok"])
                self.no_work()
        entry = tarfile.TarInfo("pax")
        entry.pax_headers = {"comment": "x" * (5 * 1024 * 1024)}
        path = self.tar_fixture("large-pax.tar",[(entry,b"")])
        self.assertFalse(self.job("archive.extract",[path])["ok"])
        self.no_work()

    def test_budget_size_file_count_and_depth_and_streaming_cap(self):
        root = self.root / "sandbox"
        root.mkdir()
        with patch.object(archive,"_MAX_FILE",10), patch.object(archive,"_MAX_TOTAL",15), patch.object(archive,"_MAX_ENTRIES",2):
            with self.assertRaises(core.ToolError):
                archive._Extraction().destination(root, "large", False, 11, set(), {})
            budget = archive._Extraction()
            seen, tree = set(), {}
            budget.destination(root, "a", False, 8, seen, tree)
            with self.assertRaises(core.ToolError):
                budget.destination(root, "b", False, 8, seen, tree)
            budget = archive._Extraction()
            seen, tree = set(), {}
            for name in ("tiny1","tiny2"):
                budget.destination(root,name,False,0,seen,tree)
            with self.assertRaises(core.ToolError):
                budget.destination(root,"tiny3",False,0,seen,tree)
        with self.assertRaises(core.ToolError):
            archive._member_parts("/" ,True)
        with self.assertRaises(core.ToolError):
            archive._member_parts("/".join(["a"]*65),False)
        with (root/"stream").open("wb") as target:
            with self.assertRaises(core.ToolError):
                core.run([sys.executable,"-c","import sys; sys.stdout.buffer.write(b'x'*1000000)"],
                         root,5,stdout_sink=target,max_stdout_bytes=100,max_output=1024)
        self.assertLessEqual((root/"stream").stat().st_size,100)
        with (root/"exact").open("wb") as target:
            code,out,err=core.run([sys.executable,"-c","import sys; sys.stdout.buffer.write(b'abc'); sys.stderr.write('note')"],
                                  root,5,stdout_sink=target,max_stdout_bytes=3,max_output=1024)
        self.assertEqual((code,out,err),(0,b"",b"note"))
        self.assertEqual((root/"exact").read_bytes(),b"abc")

    def test_zip_hostile_entries_and_duplicate_paths_rejected(self):
        for idx, name in enumerate(("../outside","/absolute","C:/drive","a/../../escape","bad\nname","dup")):
            with self.subTest(name=name):
                path=self.root/f"hostile-{idx}.zip"
                with zipfile.ZipFile(path,"w") as out:
                    out.writestr("safe",b"fixture")
                    out.writestr(name,b"hostile")
                    if name=="dup":
                        out.writestr("./dup",b"duplicate")
                before=set(self.root.iterdir())
                result=self.job("archive.extract",[path])
                self.assertFalse(result["ok"],result)
                self.assertEqual(set(self.root.iterdir()),before)
                self.no_work()
        path=self.root/"link.zip"
        entry=zipfile.ZipInfo("symlink")
        entry.create_system=3
        entry.external_attr=(stat.S_IFLNK|0o777)<<16
        with zipfile.ZipFile(path,"w") as out:
            out.writestr(entry,"../outside")
        self.assertFalse(self.job("archive.extract",[path])["ok"])
        self.no_work()

    def test_zip_and_plain_tar_work_without_any_external_backend(self):
        source=self.root/"plain.txt"
        source.write_bytes(b"fixture")
        self.env["PATH"]=""
        result=self.job("archive.create",[source],format="zip")
        self.assertTrue(result["ok"],result)
        folder=self.extracted(self.job("archive.extract",[self.root/result["outputs"][0]["name"]]))
        self.assertEqual((folder/source.name).read_bytes(),source.read_bytes())
        tar=self.tar_fixture("source.tar",[("nested/file",b"data")])
        folder=self.extracted(self.job("archive.extract",[tar]))
        self.assertEqual((folder/"file").read_bytes(),b"data")
        self.no_work()

    @unittest.skipUnless(shutil.which("7z"),"Requires native 7z")
    def test_encrypted_zip_fallback_and_7z_link_rejected(self):
        source=self.root/"plain.txt"
        source.write_bytes(b"test")
        password="  fixture AES  "
        packed=self.root/"encrypted.zip"
        subprocess.run(["7z","a","-tzip","-mem=AES256","-p"+password,"-bd","-bso0","-bsp0",
                        str(packed),"--",source.name],cwd=self.root,check=True)
        self.assertFalse(self.job("archive.extract",[packed],password="wrong")["ok"])
        self.assertEqual((self.extracted(self.job("archive.extract",[packed],password=password))/source.name).read_bytes(),b"test")
        link=self.root/"link"
        link.symlink_to(source)
        packed=self.root/"link.7z"
        subprocess.run(["7z","a","-t7z","-snl","-bd","-bso0","-bsp0",str(packed),"--",link.name],
                       cwd=self.root,check=True)
        self.assertFalse(self.job("archive.extract",[packed])["ok"])
        self.no_work()

    def test_zip_metadata_read_cap(self):
        path=self.root/"large-central.zip"
        with zipfile.ZipFile(path,"w") as packed:
            for index in range(40):
                entry=zipfile.ZipInfo("entry"+str(index))
                entry.comment=b"x"*60000
                packed.writestr(entry,b"")
        result=self.job("archive.extract",[path])
        self.assertFalse(result["ok"],result)
        self.assertIn("metadata",result["reason"])
        self.no_work()

    @unittest.skipUnless(shutil.which("7z"),"Requires native 7z")
    def test_encrypted_7z_password_exact_wrong_and_missing(self):
        file=self.root/"secret fixture.txt"
        file.write_bytes(b"archive payload")
        packed=self.root/"encrypted.7z"
        password="  fixture Київ 💙  "
        subprocess.run(["7z","a","-t7z","-mhe=on","-p"+password,"-bd","-bso0","-bsp0",
                        str(packed),"--",file.name],cwd=self.root,check=True)
        for supplied in ("", "wrong fixture"):
            result=self.job("archive.extract",[packed],password=supplied)
            self.assertFalse(result["ok"],result)
            self.assertNotIn("wrong fixture",json.dumps(result))
            self.no_work()
        folder=self.extracted(self.job("archive.extract",[packed],password=password))
        self.assertEqual((folder/file.name).read_bytes(),file.read_bytes())
        self.no_work()

    def test_password_prompt_before_the_7z_list(self):
        listing="Path = a.txt\nSize = 3\nAttributes = A -rw-r--r--\nCRC = ED6F7A7A\n"
        for prompt in ("","Enter password (will not be echoed):\n","\nEnter password:\n"):
            self.assertEqual(list(archive._seven_records((prompt+listing).encode())),[("a.txt",False,3,"ED6F7A7A")],prompt)

    def test_native_failure_redaction_stdin_and_cancellation(self):
        fake=self.root/"7z"
        args_file=self.root/"fixture-args.json"
        pid_file=self.root/"fixture-pid.txt"
        fake.write_text(f"""#!{sys.executable}
import json, os, sys, time
args=sys.argv[1:]
password=sys.stdin.buffer.read()
with open({str(args_file)!r},'w') as f: json.dump(args,f)
if args[0]=='l':
    if password==b'fixture-secret\\n':
        print('Path = selected.txt\\nSize = 5\\nAttributes = A -rw-r--r--\\nCRC = 3610A686')
    else:
        sys.stderr.buffer.write(password); sys.exit(2)
else:
    with open({str(pid_file)!r},'w') as f: f.write(str(os.getpid()))
    time.sleep(60)
""")
        fake.chmod(0o700)
        self.env["PATH"]=str(self.root)+os.pathsep+self.env.get("PATH","")
        packed=self.root/"fixture.7z"
        packed.write_bytes(b"fixture")
        failure=self.job("archive.extract",[packed],password="wrong-secret")
        self.assertFalse(failure["ok"])
        self.assertNotIn("wrong-secret",json.dumps(failure))
        self.assertNotIn("wrong-secret",args_file.read_text())
        self.no_work()
        from pentad_tools.cli import runner_argv
        proc=subprocess.Popen(runner_argv(),cwd=self.root,env=self.env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        try:
            proc.stdin.write(json.dumps({"operation":"archive.extract","inputs":[packed.as_uri()],
                                        "options":{"password":"fixture-secret"}}).encode())
            proc.stdin.close()
            deadline=time.monotonic()+8
            while not pid_file.exists() and time.monotonic()<deadline:
                time.sleep(.02)
            self.assertTrue(pid_file.exists(),"native member was not started")
            self.assertNotIn("fixture-secret",args_file.read_text())
            pid=int(pid_file.read_text())
            proc.terminate()
            proc.wait(timeout=5)
            response=json.loads(proc.stdout.read())
            self.assertTrue(response.get("cancelled"),response)
            self.assertEqual(proc.stderr.read(),b"")
            with self.assertRaises(ProcessLookupError):
                os.kill(pid,0)
            self.no_work()
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
            for pipe in (proc.stdout,proc.stderr):
                pipe.close()
