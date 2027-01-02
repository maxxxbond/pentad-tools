"""The closed room an extension runs in, made by bubblewrap.

Inside there are the programs of the system, the files the person gave (read-only), an
empty folder for the results and a folder of the extension's own. The home folder, the
desktop session and other programs do not exist there. There is no way around it: without
a working bubblewrap the code of an extension does not run.
"""

from functools import lru_cache
import os
import shutil
import subprocess

FOLDERS = ("/usr/local/bin", "/usr/bin", "/bin", "/usr/local/sbin", "/usr/sbin", "/sbin",
           "/run/current-system/sw/bin")
PATH = ":".join(FOLDERS)
SYSTEM = ("/usr", "/bin", "/sbin", "/lib", "/lib32", "/lib64", "/opt", "/nix/store", "/gnu/store",
          "/run/current-system")
# Only what programs need to start, show letters and check certificates.
SETTINGS = ("alternatives", "fonts", "ld.so.cache", "ld.so.conf", "ld.so.conf.d", "localtime", "locale.conf",
            "magic", "mime.types", "OpenCL", "vulkan", "ImageMagick-6", "ImageMagick-7")
NETWORK = ("resolv.conf", "hosts", "nsswitch.conf", "gai.conf", "services", "protocols", "ssl", "pki",
           "ca-certificates", "crypto-policies")
GRAPHICS = ("/dev/dri", "/dev/kfd", "/dev/nvidia0", "/dev/nvidia1", "/dev/nvidiactl", "/dev/nvidia-modeset",
            "/dev/nvidia-uvm", "/dev/nvidia-uvm-tools")


def find(name):
    """A program as the extension sees it: one in the home folder does not count."""
    return shutil.which(name, path=PATH)


def base(network=False, graphics=False):
    argv = [find("bwrap") or "bwrap", "--unshare-all", "--die-with-parent", "--new-session", "--clearenv",
            "--cap-drop", "ALL", "--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp"]
    if network:
        argv.append("--share-net")
    for folder in SYSTEM:
        # /bin and its like are often links into /usr; keep them links.
        if os.path.islink(folder):
            argv += ["--symlink", os.readlink(folder), folder]
        elif os.path.isdir(folder):
            argv += ["--ro-bind", folder, folder]
    for name in SETTINGS + (NETWORK if network else ()):
        argv += ["--ro-bind-try", "/etc/" + name, "/etc/" + name]
    if graphics:
        for device in GRAPHICS:
            argv += ["--dev-bind-try", device, device]
        argv += ["--ro-bind-try", "/sys", "/sys"]
    return argv


@lru_cache(maxsize=1)
def works():
    """Some systems install bubblewrap and forbid what it does, so try it once."""
    if find("bwrap") is None:
        return False
    try:
        return subprocess.run([*base(), "--", find("true") or "true"], stdin=subprocess.DEVNULL,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def command(package, worker, output, data, inputs, *, network=False, graphics=False, variables=()):
    """The argument list for one run. `inputs` are pairs of a real path and its place inside."""
    argv = base(network, graphics)
    argv += ["--ro-bind", str(package), "/extension", "--bind", str(output), "/out", "--bind", str(data), "/data"]
    for path, place in inputs:
        argv += ["--ro-bind", str(path), place]
    settings = {"HOME": "/data", "PATH": PATH, "TMPDIR": "/tmp", "LANG": "C.UTF-8", "PYTHONDONTWRITEBYTECODE": "1",
                "PYTHONNOUSERSITE": "1", **dict(variables)}
    for name, value in settings.items():
        argv += ["--setenv", name, value]
    start = {"py": ["python3"], "sh": ["sh"]}.get(worker.rpartition(".")[2], [])
    return [*argv, "--chdir", "/out", "--", *start, "/extension/" + worker, *(place for _, place in inputs)]
