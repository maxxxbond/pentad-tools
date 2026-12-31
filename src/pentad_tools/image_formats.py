"""Lightweight owner metadata for same-format image compression.

These are output suffixes, not a proof of decoder/encoder availability or
image content. The engine resolves and validates the actual input paths.
"""

COMPRESSION_FORMATS = {
    ".png": "PNG", ".jpg": "JPEG", ".webp": "WebP", ".avif": "AVIF",
    ".heic": "HEIC", ".jxl": "JXL",
}
JPEG_ALIASES = (".jpeg", ".jpe")
COMPRESSIBLE_IMAGES = tuple(
    ext[1:] for suffix in COMPRESSION_FORMATS
    for ext in ((suffix, *JPEG_ALIASES) if suffix == ".jpg" else (suffix,))
)
COMPRESSION_FORMAT_LABEL = ", ".join(COMPRESSION_FORMATS.values())


def output_image_suffix(suffix):
    suffix = suffix.lower()
    return ".jpg" if suffix in JPEG_ALIASES else suffix or ".png"
