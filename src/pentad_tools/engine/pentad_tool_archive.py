"""Archive and checksum operations of the sidebar file tools.
"""
import hashlib
import re
import errno
import os
import stat
import time
import binascii

from .pentad_tool_core import TAR_SUFFIXES, ToolError, check_cancelled, choice, each, report, run, split_name


# Limits cover the complete batch, including implicitly created directories.
_MAX_ENTRIES = 10_000
_MAX_NODES = 20_000
_MAX_FILE = 1024 ** 3
_MAX_TOTAL = 2 * 1024 ** 3
_MAX_TAR = _MAX_TOTAL + 64 * 1024 ** 2
_MAX_LIST = 2 * 1024 ** 2
_MAX_NATIVE_ERR = 512 * 1024
_CHUNK = 1024 ** 2
_TIMEOUT = 900


def _member_parts(name, directory):
    # Archive members are portable relative paths, never platform-specific
    # paths. A leading "./" and root directory marker are common in TAR.
    if not name or name.startswith('/') or len(name.encode('utf-8', 'strict')) > 4096 or any(
            ord(ch) < 32 or ord(ch) == 127 or ch in '\\:' for ch in name):
        raise ToolError('Archive contains an unsafe member name')
    while name.startswith('./'):
        name = name[2:]
    if directory:
        name = name.rstrip('/')
        if not name or name == '.':
            return ()
    parts = tuple(name.split('/'))
    if len(parts) > 64 or any(p in ('', '.', '..') or len(p.encode('utf-8')) > 255 for p in parts):
        raise ToolError('Archive contains an unsafe member path')
    return parts


class _Extraction:
    def __init__(self):
        self.entries = self.total = self.nodes = 0
        self.deadline = time.monotonic() + _TIMEOUT

    def remaining(self):
        check_cancelled()
        left = self.deadline - time.monotonic()
        if left <= 0:
            raise ToolError('Archive extraction timed out', reason='timeout')
        return left

    def destination(self, root, name, directory, size, seen, tree):
        self.remaining()
        self.entries += 1
        self.total += size
        if self.entries > _MAX_ENTRIES or not 0 <= size <= _MAX_FILE or self.total > _MAX_TOTAL:
            raise ToolError('Archive exceeds extraction limits')
        parts = _member_parts(name, directory)
        if parts in seen:
            raise ToolError('Archive contains duplicate member paths')
        seen.add(parts)
        if not parts:
            return root
        # Track the implied parent directories as well as explicit entries,
        # so a file cannot replace a directory, nor can a deep archive make
        # arbitrarily many filesystem nodes.
        for depth in range(1, len(parts) + 1):
            prefix = parts[:depth]
            is_dir = depth < len(parts) or directory
            if prefix in tree:
                if not is_dir or not tree[prefix]:
                    raise ToolError('Archive contains conflicting member paths')
            else:
                self.nodes += 1
                if self.nodes > _MAX_NODES:
                    raise ToolError('Archive contains too many paths')
                tree[prefix] = is_dir
                if is_dir:
                    root.joinpath(*prefix).mkdir(mode=0o700)
        return root.joinpath(*parts)


def _private_file(path):
    return os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600), 'wb')


class _BoundedTar:
    # tarfile can request a whole attacker-controlled PAX or longname header
    # in one read. Regular member payloads below are read in 1 MiB chunks.
    def __init__(self, handle):
        self.handle = handle
        self.metadata = True
        self.metadata_bytes = 0

    def read(self, size=-1):
        if not 0 <= size <= 4 * _CHUNK:
            raise ToolError('Archive metadata exceeds extraction limits')
        if self.metadata:
            self.metadata_bytes += size
            if self.metadata_bytes > 64 * _CHUNK:
                raise ToolError('Archive metadata exceeds extraction limits')
        return self.handle.read(size)

    def seek(self, offset, whence=0):
        return self.handle.seek(offset, whence)

    def tell(self):
        return self.handle.tell()


def _extract_tar(path, target, job, suffix, budget):
    import tarfile
    decompressor = {
        '.tar.gz': ['gzip', '-dc'], '.tgz': ['gzip', '-dc'],
        '.tar.bz2': ['bzip2', '-dc'], '.tbz2': ['bzip2', '-dc'], '.tbz': ['bzip2', '-dc'],
        '.tar.xz': ['xz', '-dc', '--memlimit-decompress=128MiB'], '.txz': ['xz', '-dc', '--memlimit-decompress=128MiB'],
        '.tar.zst': ['zstd', '-dc', '-M128MiB'], '.tzst': ['zstd', '-dc', '-M128MiB'],
    }.get(suffix)
    scratch = None
    if decompressor is not None:
        scratch = job.scratch(target.name + '.tar')
        try:
            with _private_file(scratch) as out:
                run([*decompressor, '--', str(path)], job.work, budget.remaining(),
                    stdout_sink=out, max_stdout_bytes=_MAX_TAR, max_output=_MAX_NATIVE_ERR)
        except ToolError as error:
            if error.reason in ('unavailable', 'timeout'):
                raise
            raise ToolError('Could not decompress archive within safety limits') from None
        path = scratch
    try:
        if path.stat().st_size > _MAX_TAR:
            raise ToolError('Archive exceeds extraction limits')
        seen, tree = set(), {}
        with path.open('rb') as raw:
            bounded = _BoundedTar(raw)
            with tarfile.open(fileobj=bounded, mode='r:') as archive:
                _copy_tar_members(archive, bounded, target, budget, seen, tree)
    except (tarfile.TarError, UnicodeError, EOFError, ValueError):
        raise ToolError('Invalid or unsupported TAR archive') from None
    finally:
        if scratch is not None:
            scratch.unlink(missing_ok=True)


def _copy_tar_members(archive, bounded, target, budget, seen, tree):
    for member in archive:
        budget.remaining()
        if not (member.isdir() or member.isreg()) or member.issparse():
            raise ToolError('Archive contains links or special files')
        directory = member.isdir()
        if directory and member.size != 0:
            raise ToolError('Archive contains a malformed directory')
        dest = budget.destination(target, member.name, directory, member.size, seen, tree)
        if directory:
            continue
        bounded.metadata = False
        with archive.extractfile(member) as original, _private_file(dest) as out:
            remaining = member.size
            while remaining:
                budget.remaining()
                data = original.read(min(_CHUNK, remaining))
                if not data:
                    raise ToolError('Archive member is truncated')
                out.write(data)
                remaining -= len(data)
        bounded.metadata = True


class _BoundedZip:
    """Let zipfile use its own format parser, limiting each metadata read.
    Its central-directory table is read as one block before member iteration.
    This also bounds the memory consumed before our entry count check."""
    def __init__(self, handle):
        self.handle = handle
        self.size = os.fstat(handle.fileno()).st_size

    def read(self, size=-1):
        if size == -1:
            size = max(0, self.size - self.handle.tell())
        if not 0 <= size <= _MAX_LIST:
            raise ToolError('ZIP metadata exceeds extraction limits')
        return self.handle.read(size)

    def seek(self, offset, whence=0):
        return self.handle.seek(offset, whence)

    def tell(self):
        return self.handle.tell()

    def seekable(self):
        return True


def _extract_zip(path, target, budget):
    """Common ZIP/JAR uses one bounded stdlib reader, not one process per
    member. Return False before making changes for encryption/custom codecs
    that the optional native backend owns."""
    import zipfile
    import zlib
    started = False
    try:
        with path.open('rb') as raw, zipfile.ZipFile(_BoundedZip(raw)) as packed:
            items = packed.infolist()
            if len(items) + budget.entries > _MAX_ENTRIES:
                raise ToolError('Archive exceeds extraction limits')
            if any(info.flag_bits & 1 or info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                   for info in items):
                return False
            started = True
            seen, tree, members = set(), {}, []
            for info in items:
                mode = info.external_attr >> 16
                kind = stat.S_IFMT(mode)
                directory = info.is_dir()
                if info.create_system == 3 and kind not in (0, stat.S_IFREG, stat.S_IFDIR):
                    raise ToolError('Archive contains links or special files')
                if (kind == stat.S_IFDIR and not directory) or (kind == stat.S_IFREG and directory):
                    raise ToolError('Archive contains conflicting member types')
                if directory and info.file_size:
                    raise ToolError('Archive contains a malformed directory')
                # orig_filename retains embedded NUL/name characters that the
                # ZIP implementation might normalize before exposing filename.
                dest = budget.destination(target, info.orig_filename, directory, info.file_size, seen, tree)
                if not directory:
                    members.append((info, dest))
            for index, (info, dest) in enumerate(members):
                with packed.open(info) as original, _private_file(dest) as out:
                    remaining = info.file_size
                    while remaining:
                        budget.remaining()
                        data = original.read(min(_CHUNK, remaining))
                        if not data:
                            raise ToolError('Archive member is truncated')
                        out.write(data)
                        remaining -= len(data)
                    if original.read(1):
                        raise ToolError('Archive member size does not match')
                report((index + 1) / max(1, len(members)))
            return True
    except NotImplementedError:
        # ZipFile can reject unsupported archive versions during metadata
        # parsing; after publication has started, do not attempt a second
        # extraction into the same paths.
        if not started:
            return False
        raise ToolError('Unsupported ZIP archive method') from None
    except (zipfile.BadZipFile, UnicodeError, EOFError, ValueError, RuntimeError, zlib.error):
        raise ToolError('Invalid or damaged ZIP archive') from None


def _seven_records(data):
    # Structured 7z listing is text, not a length-delimited protocol. Reject
    # malformed/ambiguous records, never use it to let 7z create paths.
    try:
        text = data.decode('utf-8', 'strict').strip('\n')
    except UnicodeError:
        raise ToolError('Archive member names are not valid UTF-8') from None
    # With encrypted names 7z asks for the password before the list; 7-Zip 26 shortened the wording.
    text = re.sub(r'\AEnter password(?: \(will not be echoed\))?:\n+', '', text)
    if not text:
        return
    for block in text.split('\n\n'):
        record = {}
        for line in block.split('\n'):
            key, sep, value = line.partition(' = ')
            if not sep or not re.fullmatch(r'[A-Za-z][A-Za-z0-9 ]{0,47}', key) or key in record or any(
                    ord(ch) < 32 or ord(ch) == 127 for ch in value):
                raise ToolError('Archive listing is ambiguous or malformed')
            record[key] = value
        if ('Path' not in record or not re.fullmatch(r'[0-9]{1,12}', record.get('Size', ''))
                or any(key in record for key in ('Symbolic Link', 'Hard Link', 'Alternate Stream', 'Anti'))):
            raise ToolError('Archive contains unsupported members')
        attrs = record.get('Attributes', '')
        modes = re.findall(r'(?:^| )([bcdlps-][rwxstST-]{9})(?: |$)', attrs)
        if modes and modes[0][0] not in ('-', 'd'):
            raise ToolError('Archive contains links or special files')
        if 'L' in attrs.split(' ')[0]:
            raise ToolError('Archive contains links or special files')
        folder = record.get('Folder')
        if folder not in (None, '+', '-'):
            raise ToolError('Archive contains malformed folder metadata')
        directory = folder == '+' or (folder is None and ('D' in attrs.split(' ')[0] or bool(modes and modes[0][0] == 'd')))
        if modes and directory != (modes[0][0] == 'd'):
            raise ToolError('Archive contains conflicting member types')
        size = int(record['Size'])
        crc = record.get('CRC', '')
        if (directory and size) or (not directory and crc and not re.fullmatch(r'[0-9A-Fa-f]{8}', crc)):
            raise ToolError('Archive contains malformed member metadata')
        yield record['Path'], directory, size, crc


class _CheckedOutput:
    def __init__(self, handle):
        self.handle, self.size, self.crc = handle, 0, 0

    def write(self, data):
        self.handle.write(data)
        self.size += len(data)
        self.crc = binascii.crc32(data, self.crc)


def _extract_seven(path, target, job, password, budget):
    stdin = (password + '\n').encode('utf-8') if password else None
    try:
        _, listing, _ = run(['7z', 'l', '-slt', '-ba', '-sccUTF-8', str(path)],
                            job.work, budget.remaining(), stdin=stdin, max_output=_MAX_LIST)
    except ToolError as error:
        if error.reason in ('unavailable', 'timeout'):
            raise
        raise ToolError('Could not read archive; check its format and password') from None
    seen, tree, members = set(), {}, []
    # Preflight all entries before processing payloads; even if a hostile
    # textual listing lies, only our own regular files can be created.
    for name, directory, size, crc in _seven_records(listing):
        dest = budget.destination(target, name, directory, size, seen, tree)
        if not directory:
            members.append((name, dest, size, crc))
    for index, (name, dest, size, crc) in enumerate(members):
        try:
            with _private_file(dest) as raw:
                output = _CheckedOutput(raw)
                run(['7z', 'x', '-so', '-spd', '-bd', '-bso0', '-bsp0', str(path), '--', name],
                    job.work, budget.remaining(), stdin=stdin, stdout_sink=output,
                    max_stdout_bytes=size, max_output=_MAX_NATIVE_ERR)
                if output.size != size or (crc and output.crc != int(crc, 16)):
                    raise ToolError('Archive member size or checksum does not match')
        except ToolError as error:
            if error.reason in ('unavailable', 'timeout'):
                raise
            raise ToolError('Could not extract archive member safely; check its password and integrity') from None
        report((index + 1) / max(1, len(members)))


def archive_extract(job, options):
    password = options.get('password') or ''
    if not isinstance(password, str) or len(password) > 512 or any(ch in password for ch in ('\n', '\r', '\0')):
        raise ToolError('Invalid archive password')
    budget = _Extraction()
    for path in each(job.inputs):
        stem, suffix = split_name(path.name)
        suffix = suffix.lower()
        target = job.scratch('out-' + str(len(job.outputs)))
        target.mkdir(mode=0o700)
        staged = job.scratch('archive-' + str(len(job.outputs)) +
                             (suffix if re.fullmatch(r'\.[a-z0-9.]{1,20}', suffix) else '.archive'))
        _stage_regular(path, staged)
        try:
            if suffix in TAR_SUFFIXES:
                _extract_tar(staged, target, job, suffix, budget)
            elif suffix not in ('.zip', '.jar') or not _extract_zip(staged, target, budget):
                _extract_seven(staged, target, job, password, budget)
        finally:
            staged.unlink(missing_ok=True)
        entries = list(target.iterdir())
        if not entries:
            raise ToolError('Archive is empty')
        if len(entries) == 1 and entries[0].is_dir():
            job.publish(entries[0], entries[0].name)
        else:
            job.publish(target, stem)
    return {}


def _stage_regular(source, destination, max_size=_MAX_TAR):
    """Expose only the chosen regular file, never a link for the archiver to follow."""
    check_cancelled()
    try:
        before = source.lstat()
        if before.st_size > max_size:
            raise ToolError('Archive input exceeds size limits')
        if not stat.S_ISREG(before.st_mode):
            raise ToolError('Archive inputs must be regular files')
        try:
            os.link(source, destination, follow_symlinks=False)
        except OSError as error:
            if error.errno not in (errno.EXDEV, errno.EPERM, errno.EACCES, errno.EMLINK, errno.ENOTSUP):
                raise
            # Cross-volume input: use a private regular copy instead.
            fd = os.open(source, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
            with os.fdopen(fd, 'rb') as original:
                info = os.fstat(original.fileno())
                if not stat.S_ISREG(info.st_mode) or not os.path.samestat(info, before):
                    raise ToolError('An archive input changed before packing')
                with os.fdopen(os.open(destination, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'wb') as copied:
                    remaining = before.st_size
                    for chunk in iter(lambda: original.read(_CHUNK), b''):
                        check_cancelled()
                        remaining -= len(chunk)
                        if remaining < 0:
                            raise ToolError('An archive input changed before packing')
                        copied.write(chunk)
                    if remaining or os.fstat(original.fileno()).st_mtime_ns != before.st_mtime_ns:
                        raise ToolError('An archive input changed before packing')
        else:
            info = destination.lstat()
            if not stat.S_ISREG(info.st_mode) or not os.path.samestat(info, before):
                destination.unlink()
                raise ToolError('An archive input changed before packing')
    except OSError:
        raise ToolError('Could not stage a selected archive input') from None


def archive_create(job, options):
    archive_format = choice(options, 'format', ('zip', '7z', 'tar.zst'), 'zip')
    source = job.scratch('src')
    source.mkdir(mode=0o700)
    names = []
    used = set()
    total = 0
    for path in job.inputs:
        check_cancelled()
        stem, suffix = split_name(path.name)
        name = path.name
        _member_parts(name, False)
        for index in range(2, 1000):
            if name not in used:
                break
            name = f'{stem} ({index}){suffix}'
        _member_parts(name, False)
        _stage_regular(path, source / name, min(_MAX_FILE, _MAX_TOTAL - total))
        size = (source / name).stat().st_size
        total += size
        if size > _MAX_FILE or total > _MAX_TOTAL:
            raise ToolError('Archive inputs exceed size limits')
        used.add(name)
        names.append(name)
    out = job.scratch('out.' + archive_format)
    if archive_format == 'tar.zst':
        # Staged entries are actual regular files. Do not follow symlinks,
        # and emit separate regular members even for hard-linked originals.
        run(['tar', '--zstd', '--hard-dereference', '-cf', str(out), '-C', str(source), '--', *names],
            job.work, 1800, max_output=512 * 1024)
    elif archive_format == 'zip':
        import zipfile
        # The stdlib has a literal-name API and needs no optional executable.
        # Stream each regular file with cancellation rather than ZipFile.write.
        deadline = time.monotonic() + 1800
        written = 0
        with zipfile.ZipFile(out, 'w', compression=zipfile.ZIP_DEFLATED, strict_timestamps=False) as packed:
            for name in names:
                path = source / name
                info = zipfile.ZipInfo.from_file(path, arcname=name, strict_timestamps=False)
                info.compress_type = zipfile.ZIP_DEFLATED
                remaining = info.file_size
                with path.open('rb') as original, packed.open(info, 'w') as destination:
                    while remaining:
                        check_cancelled()
                        if time.monotonic() > deadline:
                            raise ToolError('Archive creation timed out', reason='timeout')
                        data = original.read(min(_CHUNK, remaining))
                        if not data:
                            raise ToolError('An archive input changed during packing')
                        destination.write(data)
                        remaining -= len(data)
                        written += len(data)
                        if total:
                            report(written / total)
                    if original.read(1):
                        raise ToolError('An archive input changed during packing')
    else:
        # A literal ./ prefix and -- prevent switch/listfile parsing; -spd
        # prevents the archiver interpreting '*' in a Linux filename.
        run(['7z', 'a', f'-t{archive_format}', '-bd', '-bso0', '-bsp0', '-spd', str(out), '--',
             *('./' + name for name in names)], source, 1800, max_output=512 * 1024)
    stem = split_name(job.inputs[0].name)[0] if len(job.inputs) == 1 else 'Archive'
    out.chmod(0o600)
    job.publish(out, stem, '.' + archive_format)
    return {'summary': f'{len(names)} file{"s" if len(names) != 1 else ""} packed'}


HASHES = ('sha256', 'sha1', 'md5', 'sha512', 'blake2b')


def checksum(job, options, text=None):
    algorithm = choice(options, 'algorithm', HASHES, 'sha256')
    expected = re.sub(r'\s+', '', str(options.get('expected') or '')).lower()
    lines = []
    digests = []
    total = sum(path.stat().st_size for path in job.inputs)
    read = 0
    for path in job.inputs:
        digest = hashlib.new(algorithm)
        with open(path, 'rb') as handle:
            # In the worker a cancelled or timed-out checksum must give its job thread back.
            check_cancelled()
            for chunk in iter(lambda: handle.read(1024 * 1024), b''):
                digest.update(chunk)
                read += len(chunk)
                if total:
                    report(read / total)
                check_cancelled()
        digests.append(digest.hexdigest())
        lines.append(f'{digests[-1]}  {path.name}')
    if text is not None:
        digests.append(hashlib.new(algorithm, text.encode('utf-8')).hexdigest())
        lines.append(digests[-1])
    result = {'text': '\n'.join(lines)}
    if expected:
        result['summary'] = 'Match' if expected in digests else 'No match'
        result['match'] = expected in digests
    return result
