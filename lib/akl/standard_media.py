"""Validation helpers for standard scraper media.

These helpers do not download, publish, modify or delete files.
Validation is structural or signature-based, not full media decoding.
Existing local artwork is outside the scope of this module.
"""

import io
import re
import struct
import zipfile

from urllib.parse import urlsplit

from akl import constants
from akl.bulk_artwork import validate_artwork_image


STANDARD_IMAGE_EXTENSIONS = frozenset((
    "png", "jpg", "jpeg", "gif", "bmp",
    "tif", "tiff", "webp",
))

STANDARD_MANUAL_EXTENSIONS = frozenset((
    "pdf", "cbz", "cbr",
))

STANDARD_VIDEO_EXTENSIONS = frozenset((
    "mov", "divx", "xvid", "wmv", "avi",
    "mpg", "mpeg", "mp4", "mkv", "avc",
    "webm",
))

STANDARD_TRAILER_EXTENSIONS = (
    STANDARD_VIDEO_EXTENSIONS | frozenset(("strm", "url"))
)

STANDARD_FILE_EXTENSIONS = (
    STANDARD_IMAGE_EXTENSIONS
    | STANDARD_MANUAL_EXTENSIONS
    | STANDARD_VIDEO_EXTENSIONS
    | frozenset(("strm",))
)


STANDARD_ASSET_IDS = frozenset(
    constants.CATEGORY_ASSET_ID_LIST
    + constants.COLLECTION_ASSET_ID_LIST
    + constants.LAUNCHER_ASSET_ID_LIST
    + constants.ROM_ASSET_ID_LIST
    + constants.MAPPABLE_ROM_ASSET_ID_LIST
)


def normalize_standard_extension(extension):
    """Normalize a single safe filename extension."""

    if not isinstance(extension, str):
        raise ValueError("Invalid media extension type.")

    if extension.startswith("."):
        extension = extension[1:]

    if not re.fullmatch(r"[A-Za-z0-9]{1,16}", extension):
        raise ValueError("Invalid media extension.")

    return extension.lower()


def standard_asset_extension_supported(asset_id, extension):
    """Check the media format against its intended asset category."""

    if (
        not isinstance(asset_id, str)
        or asset_id not in STANDARD_ASSET_IDS
    ):
        return False

    try:
        extension = normalize_standard_extension(extension)
    except ValueError:
        return False

    if asset_id == constants.ASSET_MANUAL_ID:
        return extension in STANDARD_MANUAL_EXTENSIONS

    if asset_id == constants.ASSET_TRAILER_ID:
        return extension in STANDARD_TRAILER_EXTENSIONS

    return extension in STANDARD_IMAGE_EXTENSIONS


def validate_standard_media_url(url, allow_plugin=False):
    """Validate a remote media URL without accessing the network."""

    if not isinstance(url, str) or not url:
        raise ValueError("Invalid media URL.")

    if url != url.strip():
        raise ValueError("Invalid media URL whitespace.")

    if any(ord(character) < 32 or ord(character) == 127
           for character in url):
        raise ValueError("Invalid media URL control character.")

    if any(character.isspace() for character in url):
        raise ValueError("Invalid media URL whitespace.")

    if "\\" in url:
        raise ValueError("Invalid media URL separator.")

    try:
        parts = urlsplit(url)
        hostname = parts.hostname
        port = parts.port
    except ValueError:
        raise ValueError("Malformed media URL.") from None

    if not hostname:
        raise ValueError("Missing media URL host.")

    if parts.username is not None or parts.password is not None:
        raise ValueError("Embedded media URL credentials.")

    if parts.scheme in ("http", "https"):
        return True

    if allow_plugin and parts.scheme == "plugin":
        if (
            parts.netloc != "plugin.video.youtube"
            or port is not None
        ):
            raise ValueError("Invalid plugin media URL.")

        return True

    raise ValueError("Unsupported media URL scheme.")


def _validate_tiff(payload):
    """Check classic TIFF or BigTIFF directory boundaries."""

    if len(payload) < 8:
        raise ValueError("Incomplete TIFF header.")

    if payload[:2] == b"II":
        order = "little"
    elif payload[:2] == b"MM":
        order = "big"
    else:
        raise ValueError("Invalid TIFF byte order.")

    magic = int.from_bytes(payload[2:4], order)

    if magic == 42:
        header_size = 8
        count_size = 2
        entry_size = 12
        offset_size = 4
        first = int.from_bytes(payload[4:8], order)

    elif magic == 43:
        if (
            len(payload) < 16
            or int.from_bytes(payload[4:6], order) != 8
            or payload[6:8] != b"\x00\x00"
        ):
            raise ValueError("Invalid BigTIFF header.")

        header_size = 16
        count_size = 8
        entry_size = 20
        offset_size = 8
        first = int.from_bytes(payload[8:16], order)

    else:
        raise ValueError("Invalid TIFF signature.")

    if first < header_size:
        raise ValueError("Missing TIFF image directory.")

    visited = set()
    offset = first

    while offset:
        if offset in visited:
            raise ValueError("Cyclic TIFF image directory.")

        visited.add(offset)

        if offset < header_size or offset + count_size > len(payload):
            raise ValueError("Invalid TIFF directory offset.")

        count = int.from_bytes(
            payload[offset:offset + count_size], order
        )

        if not count:
            raise ValueError("Empty TIFF image directory.")

        end = offset + count_size + count * entry_size

        if end + offset_size > len(payload):
            raise ValueError("Incomplete TIFF image directory.")

        offset = int.from_bytes(
            payload[end:end + offset_size], order
        )

    return True


def _validate_pdf(payload):
    """Check PDF header and final end-of-file marker."""

    if not re.match(
        rb"%PDF-[0-9]+\.[0-9]+(?:\r|\n)",
        payload[:32]
    ):
        raise ValueError("Invalid PDF header.")

    if not payload.rstrip(b" \t\r\n\f\x00").endswith(b"%%EOF"):
        raise ValueError("Incomplete PDF document.")

    return True


def _validate_cbz(payload):
    """Check ZIP directory and presence of comic image entries.

    Do not extract or decompress archive members.
    """

    if not payload.startswith(b"PK\x03\x04"):
        raise ValueError("Invalid CBZ archive signature.")

    try:
        with zipfile.ZipFile(io.BytesIO(payload), "r") as archive:
            entries = archive.infolist()

            image_entries = [
                entry for entry in entries
                if not entry.is_dir()
                and entry.file_size > 0
                and entry.filename.rsplit(".", 1)[-1].lower()
                in STANDARD_IMAGE_EXTENSIONS
            ]

            if not image_entries:
                raise ValueError("CBZ contains no image entries.")

    except (zipfile.BadZipFile, OSError, EOFError):
        raise ValueError("Invalid CBZ archive.") from None

    return True


def _validate_cbr(payload):
    """Recognize RAR4 and RAR5 comic archive headers."""

    rar4 = b"Rar!\x1a\x07\x00"
    rar5 = b"Rar!\x1a\x07\x01\x00"

    if payload.startswith(rar4):
        if len(payload) < len(rar4) + 7:
            raise ValueError("Incomplete RAR4 archive.")

    elif payload.startswith(rar5):
        if len(payload) < len(rar5) + 7:
            raise ValueError("Incomplete RAR5 archive.")

    else:
        raise ValueError("Invalid CBR archive signature.")

    return True


def _validate_iso_video(payload, extension):
    """Check ISO BMFF or QuickTime top-level box boundaries."""

    if len(payload) < 16:
        raise ValueError("Incomplete video container.")

    offset = 0
    found_ftyp = False
    found_moov = False
    found_mdat = False

    while offset < len(payload):
        if len(payload) - offset < 8:
            raise ValueError("Incomplete video box header.")

        size, kind = struct.unpack_from(
            ">I4s", payload, offset
        )

        header_size = 8

        if size == 1:
            if len(payload) - offset < 16:
                raise ValueError("Incomplete extended video box.")

            size = struct.unpack_from(
                ">Q", payload, offset + 8
            )[0]

            header_size = 16

        elif size == 0:
            size = len(payload) - offset

        if kind == b"uuid":
            header_size += 16

        if size < header_size:
            raise ValueError("Invalid video box size.")

        end = offset + size

        if end > len(payload):
            raise ValueError("Incomplete video box.")

        data_size = size - header_size

        if kind == b"ftyp":
            if data_size < 8 or data_size % 4:
                raise ValueError("Invalid video file type box.")

            found_ftyp = True

        elif kind == b"moov":
            if data_size < 8:
                raise ValueError("Empty video movie box.")

            found_moov = True

        elif kind == b"mdat" and data_size > 0:
            found_mdat = True

        offset = end

    if not found_moov or not found_mdat:
        raise ValueError("Missing required video boxes.")

    if extension == "mp4" and not found_ftyp:
        raise ValueError("Missing MP4 file type box.")

    return True


def _validate_avi(payload):
    """Check RIFF AVI container boundaries, including AVIX."""

    offset = 0
    first = True

    while offset < len(payload):
        if (
            len(payload) - offset < 12
            or payload[offset:offset + 4] != b"RIFF"
        ):
            raise ValueError("Invalid AVI container.")

        size = int.from_bytes(
            payload[offset + 4:offset + 8], "little"
        )

        kind = payload[offset + 8:offset + 12]

        if first and kind != b"AVI ":
            raise ValueError("Invalid AVI file type.")

        if not first and kind != b"AVIX":
            raise ValueError("Invalid AVI continuation.")

        if size <= 4:
            raise ValueError("Empty AVI container.")

        end = offset + 8 + size

        if end > len(payload):
            raise ValueError("Incomplete AVI container.")

        if size % 2:
            end += 1

        if end > len(payload):
            raise ValueError("Incomplete AVI padding.")

        first = False
        offset = end

    return True


def _validate_asf(payload):
    """Check the ASF header used by WMV files."""

    signature = bytes.fromhex(
        "3026b2758e66cf11a6d900aa0062ce6c"
    )

    if len(payload) < 30 or payload[:16] != signature:
        raise ValueError("Invalid ASF video header.")

    size = int.from_bytes(payload[16:24], "little")

    if size < 30 or size >= len(payload):
        raise ValueError("Incomplete ASF video container.")

    return True


def _validate_ebml(payload):
    """Check EBML header boundaries and Matroska segment presence."""

    if len(payload) < 12 or payload[:4] != b"\x1a\x45\xdf\xa3":
        raise ValueError("Invalid EBML video signature.")

    first = payload[4]
    width = 1
    marker = 0x80

    while marker and not first & marker:
        width += 1
        marker >>= 1

    if not marker or width > 8 or 4 + width > len(payload):
        raise ValueError("Invalid EBML header size.")

    size = first & (marker - 1)

    for byte in payload[5:4 + width]:
        size = (size << 8) | byte

    if size == (1 << (7 * width)) - 1:
        raise ValueError("Unknown EBML header size.")

    end = 4 + width + size

    if size == 0 or end >= len(payload):
        raise ValueError("Incomplete EBML header.")

    header = payload[4 + width:end]

    if b"matroska" not in header and b"webm" not in header:
        raise ValueError("Unsupported EBML document type.")

    if b"\x18\x53\x80\x67" not in payload[end:]:
        raise ValueError("Missing Matroska segment.")

    return True


def _validate_mpeg(payload):
    """Recognize MPEG program or elementary video streams."""

    signatures = (
        b"\x00\x00\x01\xba",
        b"\x00\x00\x01\xb3",
    )

    if len(payload) < 12 or not payload.startswith(signatures):
        raise ValueError("Invalid MPEG video signature.")

    return True


def _validate_mpeg4_elementary(payload):
    """Recognize MPEG-4 Visual elementary streams."""

    if len(payload) < 12 or payload[:3] != b"\x00\x00\x01":
        raise ValueError("Invalid MPEG-4 video signature.")

    if payload[3] not in (0xb0, 0xb5, 0xb6) and not (
        0x00 <= payload[3] <= 0x2f
    ):
        raise ValueError("Invalid MPEG-4 start code.")

    return True


def _validate_avc(payload):
    """Recognize Annex B AVC streams or AVC video containers."""

    if len(payload) < 12:
        raise ValueError("Incomplete AVC video.")

    if payload[4:8] == b"ftyp":
        return _validate_iso_video(payload, "mp4")

    if payload.startswith(b"\x00\x00\x00\x01"):
        offset = 4
    elif payload.startswith(b"\x00\x00\x01"):
        offset = 3
    else:
        raise ValueError("Invalid AVC start code.")

    nal_header = payload[offset]
    nal_type = nal_header & 0x1f

    if nal_header & 0x80 or not 1 <= nal_type <= 23:
        raise ValueError("Invalid AVC NAL header.")

    return True


def validate_standard_asset_file(
        payload, asset_id, extension, expected_url=None):
    """Validate downloaded standard media before publication.

    This function does not validate or modify existing local assets.
    """

    if not isinstance(payload, bytes) or not payload:
        raise ValueError("Empty or invalid media payload.")

    extension = normalize_standard_extension(extension)

    if not standard_asset_extension_supported(asset_id, extension):
        raise ValueError("Unsupported media format for asset.")

    if extension == "url":
        raise ValueError("URL assets are not physical files.")

    if extension in ("png", "jpg", "jpeg", "gif", "bmp", "webp"):
        return validate_artwork_image(payload, extension)

    if extension in ("tif", "tiff"):
        return _validate_tiff(payload)

    if extension == "pdf":
        return _validate_pdf(payload)

    if extension == "cbz":
        return _validate_cbz(payload)

    if extension == "cbr":
        return _validate_cbr(payload)

    if extension in ("mp4", "mov"):
        return _validate_iso_video(payload, extension)

    if extension == "avi":
        return _validate_avi(payload)

    if extension in ("divx", "xvid"):
        if payload.startswith(b"RIFF"):
            return _validate_avi(payload)

        if payload[4:8] == b"ftyp":
            return _validate_iso_video(payload, "mp4")

        return _validate_mpeg4_elementary(payload)

    if extension == "wmv":
        return _validate_asf(payload)

    if extension in ("mkv", "webm"):
        return _validate_ebml(payload)

    if extension in ("mpg", "mpeg"):
        return _validate_mpeg(payload)

    if extension == "avc":
        return _validate_avc(payload)

    if extension == "strm":
        try:
            url = payload.decode("utf-8")
        except UnicodeDecodeError:
            raise ValueError("Invalid streaming URL encoding.") from None

        validate_standard_media_url(url)

        if expected_url is not None and url != expected_url:
            raise ValueError("Streaming URL content mismatch.")

        return True

    raise ValueError("Unsupported standard media format.")
