"""One panel per session. A second launch talks to the first, without Qt."""

import json
import os
import socket
import stat

LIMIT = 1_000_000


def address():
    base = os.environ.get("XDG_RUNTIME_DIR", "")
    try:
        info = os.stat(base)
    except OSError:
        return ""
    if not os.path.isabs(base) or info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) & 0o077:
        return ""
    # Two sessions of one user have two displays, and a panel each.
    display = os.environ.get("WAYLAND_DISPLAY") or os.environ.get("DISPLAY") or "none"
    return os.path.join(base, f"pentad-tools-{os.path.basename(display)}.sock")


def send(files):
    """Hand the files to the open panel, or toggle it. False when none is open."""
    where = address()
    if not where:
        return False
    data = json.dumps({"files": [os.path.abspath(name) for name in files]}).encode()
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as link:
            link.settimeout(1)
            link.connect(where)
            link.sendall(data)
            link.shutdown(socket.SHUT_WR)
            return link.recv(2) == b"ok"
    except (OSError, ValueError):
        return False


def listen():
    """The listening socket, or None when this session offers no place for one."""
    where = address()
    if not where:
        return None
    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        try:
            server.bind(where)
        except OSError:
            # Nobody answered send(), so what is there was left behind.
            if not stat.S_ISSOCK(os.lstat(where).st_mode):
                raise
            os.unlink(where)
            server.bind(where)
        server.listen(4)
        return server
    except (OSError, ValueError):
        server.close()
        return None


def receive(server):
    """The files of one request, or None for anything that is not a request."""
    try:
        link, _ = server.accept()
    except OSError:
        return None
    with link:
        link.settimeout(1)
        data = bytearray()
        try:
            while chunk := link.recv(65536):
                data += chunk
                if len(data) > LIMIT:
                    return None
            files = json.loads(data)["files"]
            if not isinstance(files, list) or not all(isinstance(name, str) for name in files):
                return None
            link.sendall(b"ok")
            return files
        except (OSError, ValueError, KeyError, TypeError, RecursionError):
            return None


def close(server):
    where = server.getsockname()
    server.close()
    try:
        os.unlink(where)
    except OSError:
        pass
