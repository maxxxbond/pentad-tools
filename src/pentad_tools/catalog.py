"""Local operation registry; shared by the GUI, CLI and capability discovery."""

from dataclasses import dataclass
import re
from functools import cached_property
from shutil import which
from . import __version__, HOST_PROTOCOL
from .image_formats import COMPRESSIBLE_IMAGES

PROTOCOL = 1


@dataclass(frozen=True)
class Field:
    id: str
    kind: str = "choice"
    choices: tuple[str, ...] = ()
    default: str | bool = ""
    required: bool = False
    label: str = ""
    when: tuple[str, ...] = ()
    texts: tuple[tuple[str, str], ...] = ()
    hint: str = ""
    low: int | None = None
    high: int | None = None

    def active(self, values):
        return not self.when or values.get(self.when[0]) in self.when[1:]

    def describe(self):
        return {
            "id": self.id,
            "kind": self.kind,
            "choices": self.choices,
            "default": self.default,
            "required": self.required,
            **({"sensitive": True} if self.kind == "secret" else {}),
            "label": self.label or self.id.capitalize(),
            **({"texts": dict(self.texts)} if self.texts else {}),
            **(
                {"when": {"field": self.when[0], "values": self.when[1:]}}
                if self.when
                else {}
            ),
        }


@dataclass(frozen=True)
class Tool:
    id: str
    label: str
    extensions: tuple[str, ...]
    requires: tuple[str, ...] = ()
    minimum: int = 1
    maximum: int = 100
    option: str = ""
    choices: tuple[str, ...] = ()
    read_only: bool = False
    extra: tuple[Field, ...] = ()
    primary_kind: str = "choice"
    gui: bool = True
    choice_requires: tuple[tuple[str, tuple[str, ...]], ...] = ()
    extension_requires: tuple[tuple[str, tuple[str, ...]], ...] = ()
    text: bool = False  # Takes a text instead of files.

    @property
    def output(self):
        """What the next step of a chain gets: the new files, or the text."""
        return "text" if self.read_only else "files"

    def describe(self, availability=None):
        return {
            "id": self.id,
            "label": self.label,
            "minimum": self.minimum,
            "maximum": self.maximum,
            "requires": self.requires,
            "missing": self.missing(availability),
            **self.conditional_availability(availability),
            "options": ({self.option: self.choices} if self.option else {}),
            "optionFields": [field.describe() for field in self.fields],
            "readOnly": self.read_only,
            **({"acceptsText": True} if self.text or self.id == "checksum" else {}),
            "gui": self.gui,
            "extensions": self.extensions,
        }

    @cached_property
    def fields(self):
        first = (
            (
                Field(
                    self.option,
                    self.primary_kind,
                    self.choices,
                    self.choices[0],
                    True,
                    when=("mode", "side") if self.id == "image.resize" else (),
                ),
            )
            if self.option
            else ()
        )
        return first + self.extra

    @cached_property
    def backends(self):
        return tuple(dict.fromkeys((*self.requires, *(cmd for _, cmds in
            self.choice_requires + self.extension_requires for cmd in cmds))))

    def missing(self, availability=None, *, values=None, names=()):
        required = list(self.requires)
        if values is not None and self.choice_requires:
            required.extend(dict(self.choice_requires).get(values.get(self.option, self.choices[0]), ()))
        if self.extension_requires:
            for name in names:
                suffix = next((extension for extension, _ in self.extension_requires
                               if name.lower().endswith("." + extension)), None)
                if suffix is not None:
                    required.extend(dict(self.extension_requires)[suffix])
                else:
                    # Unknown extensions may be autodetected by 7z.
                    required.append("7z")
        required = dict.fromkeys(required)
        if availability is None:
            return [cmd for cmd in required if which(cmd) is None]
        return [cmd for cmd in required if not availability[cmd]]

    def conditional_availability(self, availability):
        result = {}
        if self.choice_requires:
            result["requiresByChoice"] = dict(self.choice_requires)
            result["missingByChoice"] = {name: [cmd for cmd in cmds if not availability[cmd]]
                                         for name, cmds in self.choice_requires}
        if self.extension_requires:
            result["requiresByExtension"] = dict(self.extension_requires)
            result["missingByExtension"] = {name: [cmd for cmd in cmds if not availability[cmd]]
                                            for name, cmds in self.extension_requires}
        return result


IMAGES = ("png", "jpg", "jpeg", "webp", "avif", "heic", "bmp", "tiff", "ppm", "gif")
BARCODE_IMAGES = IMAGES + ("tif",)
VIDEO = ("mp4", "m4v", "mkv", "webm", "mov", "avi", "ogv")
AUDIO = VIDEO + ("wav", "flac", "mp3", "ogg", "m4a", "opus")
SPEECH_LANGUAGES = ("auto", "en", "uk", "de", "fr", "es", "it", "pl", "pt", "nl", "cs", "ja", "zh", "ko", "tr", "sv")
# Compound suffixes first. Executable availability is not a codec guarantee.
ARCHIVE_BACKENDS = (
    ("tar.gz", ("gzip",)), ("tgz", ("gzip",)),
    ("tar.bz2", ("bzip2",)), ("tbz2", ("bzip2",)), ("tbz", ("bzip2",)),
    ("tar.xz", ("xz",)), ("txz", ("xz",)),
    ("tar.zst", ("zstd",)), ("tzst", ("zstd",)),
    ("tar", ()), ("zip", ()), ("7z", ("7z",)), ("rar", ("7z",)), ("jar", ()),
)
TOOLS = {
    t.id: t
    for t in (
        Tool(
            "image.convert",
            "Convert image",
            IMAGES,
            ("magick",),
            option="format",
            choices=("jpg", "png", "webp", "avif", "heic"),
        ),
        Tool(
            "image.resize",
            "Resize image",
            IMAGES,
            ("magick",),
            option="size",
            choices=("1280", "1920", "2560", "3840", "50%", "640"),
            primary_kind="size",
            extra=(
                Field(
                    "mode",
                    choices=("side", "fit", "fill"),
                    default="side",
                    label="Resize mode",
                ),
                Field(
                    "width",
                    "pixels",
                    required=True,
                    label="Width (px)",
                    when=("mode", "fit", "fill"),
                ),
                Field(
                    "height",
                    "pixels",
                    required=True,
                    label="Height (px)",
                    when=("mode", "fit", "fill"),
                ),
            ),
        ),
        # The crop editor first obtains a current source stamp and oriented geometry.
        # These are host/client actions; the basic desktop file form does not pretend
        # to provide a crop canvas. Discover them for richer clients instead.
        Tool(
            "image.frame",
            "Read image framing metadata",
            IMAGES,
            ("magick",),
            maximum=1,
            read_only=True,
            extra=(Field("preview", "boolean", default=False),),
            gui=False,
        ),
        Tool(
            "image.crop",
            "Crop image",
            IMAGES,
            ("magick",),
            maximum=1,
            gui=False,
            extra=(
                Field("x", "coordinate", required=True),
                Field("y", "coordinate", required=True),
                Field("cropWidth", "extent", required=True),
                Field("cropHeight", "extent", required=True),
                Field("sourceStamp", "stamp", required=True),
                Field("outputSize", "pixels"),
            ),
        ),
        Tool(
            "image.rotate",
            "Rotate or flip",
            IMAGES,
            ("magick",),
            option="transform",
            choices=("90", "180", "270", "flip-h", "flip-v"),
        ),
        Tool("image.strip", "Remove image metadata", IMAGES, ("magick",)),
        Tool(
            "image.compress",
            "Compress image",
            COMPRESSIBLE_IMAGES,
            ("magick",),
            option="quality",
            choices=("75", "60", "85"),
        ),
        Tool("image.pdf", "Images to PDF", IMAGES, ("magick",)),
        Tool(
            "image.ocr",
            "Read text from image",
            IMAGES,
            ("tesseract",),
            maximum=20,
            read_only=True,
            extra=(Field("language", "language", label="OCR languages (optional)"),),
        ),
        Tool(
            "ocr.languages",
            "List installed OCR languages",
            (),
            ("tesseract",),
            minimum=0,
            maximum=0,
            read_only=True,
            gui=False,
        ),
        Tool(
            "image.barcode",
            "Read QR code or barcode",
            BARCODE_IMAGES,
            ("zbarimg",),
            maximum=20,
            read_only=True,
            extra=(Field("qrOnly", "boolean", default=False, label="QR codes only"),),
        ),
        Tool("pdf.merge", "Merge PDFs", ("pdf",), ("qpdf",), minimum=2),
        Tool(
            "pdf.extract",
            "Extract PDF pages",
            ("pdf",),
            ("qpdf",),
            maximum=1,
            extra=(Field("pages", "pages", required=True, label="Pages"),),
        ),
        Tool(
            "pdf.delete",
            "Remove PDF pages (copy)",
            ("pdf",),
            ("qpdf",),
            maximum=1,
            extra=(Field("pages", "pages", required=True, label="Pages to remove"),),
        ),
        Tool("pdf.text", "PDF to text", ("pdf",), ("qpdf", "pdftotext"), maximum=1),
        Tool(
            "pdf.lock", "Protect PDF with password", ("pdf",), ("qpdf",),
            maximum=1, extra=(Field("password", "secret", required=True, label="New password"),),
        ),
        Tool(
            "pdf.unlock", "Unlock PDF (copy)", ("pdf",), ("qpdf",),
            maximum=1, extra=(Field("password", "secret", required=True, label="Current password"),),
        ),
        Tool(
            "pdf.compress",
            "Compress PDF",
            ("pdf",),
            ("qpdf", "gs"),
            option="level",
            choices=("ebook", "screen", "printer"),
        ),
        Tool(
            "pdf.split",
            "Split PDF",
            ("pdf",),
            ("qpdf",),
            maximum=1,
            option="every",
            choices=("1", "2", "5", "10"),
        ),
        Tool(
            "pdf.rotate",
            "Rotate PDF",
            ("pdf",),
            ("qpdf",),
            option="angle",
            choices=("90", "180", "270"),
            extra=(Field("pages", "pages", label="Pages (blank = all)"),),
        ),
        Tool(
            "pdf.images",
            "Render PDF",
            ("pdf",),
            ("qpdf", "pdftoppm"),
            maximum=1,
            option="format",
            choices=("png", "jpeg"),
            extra=(
                Field(
                    "dpi",
                    choices=("72", "150", "300"),
                    default="150",
                    label="Resolution (dpi)",
                ),
            ),
        ),
        Tool(
            "media.gif",
            "Video to GIF",
            VIDEO,
            ("ffmpeg",),
            maximum=10,
            option="width",
            choices=("480", "320", "640", "800"),
            extra=(
                Field(
                    "fps",
                    choices=("10", "15", "24"),
                    default="15",
                    label="Frames per second",
                ),
            ),
        ),
        Tool(
            "media.video",
            "Compress video",
            VIDEO,
            ("ffmpeg",),
            maximum=20,
            option="quality",
            choices=("balanced", "small", "high"),
            extra=(
                Field(
                    "height",
                    choices=("keep", "1080", "720", "480"),
                    default="keep",
                    label="Height (px)",
                ),
            ),
        ),
        Tool(
            "media.trim",
            "Trim media",
            AUDIO,
            ("ffmpeg", "ffprobe"),
            maximum=1,
            extra=(
                Field("start", "time", label="Start (optional)"),
                Field("end", "time", label="End (optional)"),
            ),
        ),
        Tool(
            "media.vertical", "Vertical video (9:16)", VIDEO,
            ("ffmpeg", "ffprobe"), maximum=10, option="fit", choices=("crop", "blur"),
            extra=(
                Field("marks", choices=("on", "off"), default="on", label="Caption"),
                Field("title", "caption", label="Caption text (optional)", when=("marks", "on")),
                Field("start", "time", label="Start (optional)"),
                Field("end", "time", label="End (optional)"),
            ),
        ),
        Tool(
            "media.subtitles", "Create subtitles (local)", AUDIO,
            ("ffmpeg", "ffprobe", "whisper-ctranslate2"), maximum=5,
            extra=(
                Field("language", choices=SPEECH_LANGUAGES, default="auto"),
                Field("format", choices=("srt", "vtt"), default="srt"),
                Field("words", choices=("5", "7", "12"), default="7", label="Words per cue"),
                Field("burn", choices=("no", "yes"), default="no", label="Burn into video"),
            ),
        ),
        Tool(
            "media.silence", "Trim silence (local)", AUDIO,
            ("ffmpeg", "ffprobe", "whisper-ctranslate2", "auto-editor"), maximum=1,
            extra=(
                Field("language", choices=SPEECH_LANGUAGES, default="auto"),
                Field("padding", choices=("small", "normal", "loose"), default="normal", label="Around words"),
                Field("subtitles", choices=("no", "yes"), default="no"),
            ),
        ),
        Tool(
            "media.fit",
            "Fit video to file size",
            VIDEO,
            ("ffmpeg", "ffprobe"),
            maximum=10,
            option="size",
            choices=("10", "8", "25", "50"),
            extra=(
                Field("start", "time", label="Start (optional)"),
                Field("end", "time", label="End (optional)"),
            ),
        ),
        Tool(
            "media.audio",
            "Extract audio",
            AUDIO,
            ("ffmpeg",),
            maximum=100,
            option="format",
            choices=("mp3", "m4a", "flac", "wav", "opus"),
        ),
        Tool(
            "archive.create", "Create archive", (), option="format",
            choices=("zip", "7z", "tar.zst"),
            choice_requires=(("zip", ()), ("7z", ("7z",)), ("tar.zst", ("tar", "zstd"))),
        ),
        Tool(
            "archive.extract", "Extract archive", tuple(name for name, _ in ARCHIVE_BACKENDS),
            maximum=20, extra=(Field("password", "secret", label="Password (optional)"),),
            extension_requires=ARCHIVE_BACKENDS,
        ),
        Tool(
            "checksum",
            "File checksum",
            (),
            option="algorithm",
            choices=("sha256", "sha512", "blake2b", "sha1", "md5"),
            read_only=True,
            extra=(Field("expected", "hash", label="Expected checksum (optional)"),),
        ),
    )
}


def discovery():
    """Probe each backend once per catalog response, not once per operation.

    Never save availability across calls: installs or PATH changes are seen
    on the next discovery. The package version lets clients namespace their
    cache without launching a second interpreter just for --version.
    """
    from .qr_catalog import theme_catalog

    required = dict.fromkeys(cmd for tool in TOOLS.values() for cmd in tool.backends)
    availability = {cmd: which(cmd) is not None for cmd in required}
    return {
        "protocol": PROTOCOL,
        "version": __version__,
        "qrProtocol": 1,
        "hostProtocol": HOST_PROTOCOL,
        "qrThemes": theme_catalog(),
        "operations": [tool.describe(availability) for tool in TOOLS.values()],
    }


# Validate before dispatch without inspecting file contents or launching a backend.
# The engine still owns file-dependent page, dimension and language validation.
def validate_options(spec, values):
    fields = {field.id: field for field in spec.fields}
    if not isinstance(values, dict) or set(values) - set(fields):
        raise ValueError("Unsupported options for " + spec.label)
    merged = {field.id: field.default for field in fields.values()}
    merged.update(values)
    result = {}
    for key, field in fields.items():
        value = merged[key]
        if field.kind == "boolean":
            if type(value) is not bool:
                raise ValueError("Invalid value for " + key)
            result[key] = value
            continue
        if not isinstance(value, str):
            raise ValueError("Invalid value for " + key)
        if field.kind == "secret":
            if not value:
                if field.required and field.active(merged):
                    raise ValueError("Enter " + (field.label or key).lower())
                continue
            try:
                encoded = value.encode("utf-8", "strict")
            except UnicodeError:
                raise ValueError("Invalid password") from None
            if any(ch in value for ch in ("\n", "\r", "\x00")) or len(value) > 512:
                raise ValueError("The password cannot contain line breaks or NUL and is limited to 512 characters")
            # AES-256 PDF passwords are limited to 127 UTF-8 bytes. Reject
            # longer new passwords rather than creating a silently truncated one.
            if spec.id == "pdf.lock" and len(encoded) > 127:
                raise ValueError("A new PDF password is limited to 127 UTF-8 bytes")
            if field.active(merged):
                result[key] = value
            continue
        if not value:
            if (
                field.required or (field.default and field.kind == "choice")
            ) and field.active(merged):
                raise ValueError("Enter " + (field.label or key).lower())
            continue
        if len(value) > {"pages": 1000, "text": 2000}.get(field.kind, 200) or "\x00" in value:
            raise ValueError("Invalid value for " + key)
        if field.kind == "choice":
            ok = value in field.choices
        elif field.kind in ("pixels", "size"):
            ok = (field.kind == "size" and value == "50%") or bool(
                re.fullmatch(r"[0-9]{1,5}", value) and 1 <= int(value) <= 32768
            )
        elif field.kind in ("coordinate", "extent"):
            ok = bool(
                re.fullmatch(r"[0-9]{1,7}", value)
                and (0 if field.kind == "coordinate" else 1) <= int(value) <= 1_000_000
            )
        elif field.kind == "stamp":
            ok = bool(re.fullmatch(r"[0-9]+:[0-9]+:[0-9]+:-?[0-9]+:-?[0-9]+", value))
        elif field.kind == "pages":
            parts = re.sub(r"\s+", "", value.lower()).split(",")
            value = ",".join(parts)
            ok = bool(
                parts
                and all(
                    re.fullmatch(
                        r"(?:[0-9]{1,9}|z|end|last)(?:-(?:[0-9]{1,9}|z|end|last)?)?|-([0-9]{1,9}|z|end|last)",
                        part,
                    )
                    for part in parts
                )
            )
        elif field.kind == "integer":
            ok = bool(re.fullmatch(r"-?[0-9]{1,9}", value)) and (
                (field.low is None or int(value) >= field.low) and (field.high is None or int(value) <= field.high))
        elif field.kind == "language":
            ok = bool(re.fullmatch(r"[A-Za-z_]+(?:\+[A-Za-z_]+)*", value))
        elif field.kind == "time":
            ok = bool(
                re.fullmatch(
                    r"(?:(?:[0-9]{1,8}):){0,2}[0-9]{1,8}(?:\.[0-9]{1,6})?", value
                )
            )
        elif field.kind in ("caption", "text"):
            ok = not any(ord(ch) < 32 or ord(ch) == 127 or 0xD800 <= ord(ch) <= 0xDFFF for ch in value)
        elif field.kind == "hash":
            value = re.sub(r"\s+", "", value).lower()
            length = {
                "sha256": 64,
                "sha512": 128,
                "blake2b": 128,
                "sha1": 40,
                "md5": 32,
            }[merged["algorithm"]]
            ok = len(value) == length and bool(re.fullmatch(r"[0-9a-f]+", value))
        else:
            ok = False
        if not ok:
            raise ValueError("Unsupported value for " + key)
        if field.active(merged):
            result[key] = value
    return result
