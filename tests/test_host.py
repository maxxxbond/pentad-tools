"""Combined packages can be used safely by a resident desktop worker."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from pentad_tools.host import FileSession, HOST_PROTOCOL
from pentad_tools.catalog import discovery


class HostTests(unittest.TestCase):
    def test_namespace_isolation_and_capability_identity(self):
        code = """
import sys, types
for name in ('pentad_tool_core', 'pentad_file_tool', 'pentad_tool_image',
             'pentad_tool_media', 'pentad_tool_archive', 'pentad_tool_barcode'):
    sys.modules[name] = types.ModuleType(name)
before = list(sys.path)
from pentad_tools.host import FileSession, HOST_PROTOCOL
from pentad_tools.catalog import discovery
import hashlib
assert HOST_PROTOCOL == 1
value = FileSession().run({'operation':'checksum','inputs':[],'text':'Київ','options':{}})
assert value['ok'] and value['text'] == hashlib.sha256('Київ'.encode()).hexdigest()
catalog = discovery()
assert catalog['version'] == '0.1.0a5' and catalog['qrProtocol'] == 1 and catalog['hostProtocol'] == 1
assert len(catalog['qrThemes']) == 4 and len(catalog['operations']) == 32
assert sys.path == before
assert 'PySide6' not in sys.modules
"""
        subprocess.run([sys.executable, "-c", code], check=True, timeout=15, capture_output=True)

    def test_single_use_and_checksum_progress(self):
        with tempfile.TemporaryDirectory() as d:
            src=Path(d)/"file.bin";src.write_bytes(b"x"*(4*1024*1024))
            payload={"operation":"checksum","inputs":[src.as_uri()],"options":{}}
            events=[]
            session=FileSession()
            value=session.run(payload, progress=events.append)
            self.assertTrue(value["ok"],value)
            self.assertEqual(value["text"],hashlib.sha256(src.read_bytes()).hexdigest()+"  file.bin")
            self.assertEqual(events,[.25,.5,.75,1.0])
            self.assertFalse(session.run(payload)["ok"])
            self.assertEqual(list(Path(d).iterdir()),[src])
            canceled=FileSession(); canceled.cancel("timeout")
            result=canceled.run(payload)
            self.assertEqual(result["errorCode"],"timeout")
            self.assertTrue(result["cancelled"])

    def test_cancel_started_writer_cleans_child_and_job(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            source=root/"source.png";source.write_bytes(b"fixture")
            fake=root/"magick";marker=root/"child.pid"
            fake.write_text(f"""#!{sys.executable}
import os,sys,time,pathlib
pathlib.Path({str(marker)!r}).write_text(str(os.getpid()))
time.sleep(60)
""")
            fake.chmod(0o700)
            payload={"operation":"image.convert","inputs":[source.as_uri()],"options":{"format":"png"}}
            session=FileSession()
            result=[]
            with patch.dict(os.environ, {"PATH": str(root)+os.pathsep+os.environ.get("PATH","")}):
                thread=threading.Thread(target=lambda:result.append(session.run(payload)))
                thread.start()
                try:
                    deadline=time.monotonic()+5
                    while not marker.exists() and time.monotonic()<deadline:
                        time.sleep(.025)
                    self.assertTrue(marker.exists())
                    pid=int(marker.read_text())
                    self.assertTrue(session.cancel())
                    thread.join(5)
                    self.assertFalse(thread.is_alive())
                    self.assertEqual(result[0]["errorCode"],"cancelled")
                    with self.assertRaises(ProcessLookupError):os.kill(pid,0)
                    self.assertEqual(source.read_bytes(),b"fixture")
                    self.assertFalse(list(root.glob(".pentad-tool-*")))
                    self.assertFalse((root/"source (2).png").exists())
                finally:
                    session.cancel();thread.join(5)

    def test_thread_sessions_do_not_cancel_each_other(self):
        with tempfile.TemporaryDirectory() as d:
            src=Path(d)/"file";src.write_bytes(b"x"*1024)
            payload={"operation":"checksum","inputs":[src.as_uri()],"options":{}}
            a,b=FileSession(),FileSession()
            a.cancel()
            values={}
            threads=[threading.Thread(target=lambda name,s: values.update({name:s.run(payload)}),args=(n,s))
                     for n,s in (("a",a),("b",b))]
            for t in threads:t.start()
            for t in threads:t.join(5);self.assertFalse(t.is_alive())
            self.assertTrue(values["a"]["cancelled"])
            self.assertTrue(values["b"]["ok"])
