"""Temporary artwork staging for bulk ROM scraping."""

import os
import struct
import tempfile
import zlib
from pathlib import Path


def validate_artwork_image(payload, extension):
    """Perform basic image format and completeness validation."""

    if not isinstance(payload, bytes) or not payload:
        raise ValueError("Artwork response is empty or invalid.")

    extension = extension.lower().lstrip(".")

    if extension == "png":
        if not payload.startswith(b"\x89PNG\r\n\x1a\n"):
            raise ValueError("Invalid PNG signature.")

        offset = 8
        first = True
        has_image_data = False
        complete = False

        while offset + 12 <= len(payload):
            size = struct.unpack_from(">I", payload, offset)[0]
            kind = payload[offset + 4:offset + 8]
            end = offset + 12 + size

            if end > len(payload):
                raise ValueError("Incomplete PNG chunk.")

            data = payload[offset + 8:offset + 8 + size]

            expected_crc = struct.unpack_from(
                ">I", payload, offset + 8 + size
            )[0]

            actual_crc = zlib.crc32(kind + data) & 0xffffffff

            if expected_crc != actual_crc:
                raise ValueError("Invalid PNG chunk checksum.")

            if first:
                if kind != b"IHDR" or size != 13:
                    raise ValueError("Invalid PNG header.")

                width, height = struct.unpack_from(">II", data)

                if width == 0 or height == 0:
                    raise ValueError("Invalid PNG dimensions.")

                first = False

            if kind == b"IDAT":
                has_image_data = True

            if kind == b"IEND":
                if size != 0 or end != len(payload):
                    raise ValueError("Invalid PNG ending.")

                complete = True
                break

            offset = end

        if not complete or not has_image_data:
            raise ValueError("Incomplete PNG artwork.")

    elif extension in ("jpg", "jpeg"):
        if (
            len(payload) < 4
            or not payload.startswith(b"\xff\xd8\xff")
            or not payload.endswith(b"\xff\xd9")
        ):
            raise ValueError("Invalid or incomplete JPEG artwork.")

    elif extension == "gif":
        if (
            len(payload) < 14
            or payload[:6] not in (b"GIF87a", b"GIF89a")
            or not payload.endswith(b";")
        ):
            raise ValueError("Invalid or incomplete GIF artwork.")

    elif extension == "webp":
        if (
            len(payload) < 20
            or payload[:4] != b"RIFF"
            or payload[8:12] != b"WEBP"
            or int.from_bytes(payload[4:8], "little") + 8
            != len(payload)
        ):
            raise ValueError("Invalid or incomplete WebP artwork.")

    elif extension == "bmp":
        if (
            len(payload) < 26
            or payload[:2] != b"BM"
            or int.from_bytes(payload[2:6], "little")
            != len(payload)
        ):
            raise ValueError("Invalid or incomplete BMP artwork.")

    else:
        raise ValueError("Unsupported artwork extension.")

    return True



BULK_IMAGE_EXTENSIONS = frozenset((
    "png", "jpg", "jpeg", "gif", "webp", "bmp"
))

BULK_VIDEO_EXTENSIONS = frozenset(("mp4",))

BULK_FILE_EXTENSIONS = (
    BULK_IMAGE_EXTENSIONS | BULK_VIDEO_EXTENSIONS | frozenset(("strm",))
)

BULK_MAX_FILE_BYTES = 64 * 1024 * 1024


def bulk_asset_extension_supported(asset_id, extension):
    """Check the file format against its AKL asset type."""
    if not isinstance(extension, str):
        return False

    extension = extension.lower().lstrip(".")

    if asset_id == "manual":
        return False

    if asset_id == "trailer":
        return extension in BULK_VIDEO_EXTENSIONS or extension == "strm"

    return extension in BULK_IMAGE_EXTENSIONS


def validate_bulk_mp4(payload):
    """Check MP4 container boundaries and required boxes."""
    if len(payload) < 24:
        raise ValueError("Incomplete MP4 container.")

    offset = 0
    found_ftyp = False
    found_moov = False
    found_mdat = False

    while offset < len(payload):
        if len(payload) - offset < 8:
            raise ValueError("Incomplete MP4 box header.")

        size, kind = struct.unpack_from(
            ">I4s", payload, offset
        )

        header_size = 8

        if size == 1:
            if len(payload) - offset < 16:
                raise ValueError(
                    "Incomplete MP4 extended header."
                )

            size = struct.unpack_from(
                ">Q", payload, offset + 8
            )[0]

            header_size = 16

        elif size == 0:
            size = len(payload) - offset

        if kind == b"uuid":
            header_size += 16

        if size < header_size:
            raise ValueError("Invalid MP4 box size.")

        end = offset + size

        if end > len(payload):
            raise ValueError("Incomplete MP4 box.")

        data_size = size - header_size

        if kind == b"ftyp":
            if data_size < 8 or data_size % 4:
                raise ValueError("Invalid MP4 file type box.")

            found_ftyp = True

        elif kind == b"moov":
            if data_size < 8:
                raise ValueError("Empty MP4 movie box.")

            found_moov = True

        elif kind == b"mdat":
            if data_size > 0:
                found_mdat = True

        offset = end

    if not (found_ftyp and found_moov and found_mdat):
        raise ValueError(
            "Missing required MP4 container boxes."
        )

    return True


def validate_bulk_asset_file(payload, extension):
    """Validate a supported bulk asset before publication."""
    if not isinstance(payload, bytes) or not payload:
        raise ValueError("Asset response is empty or invalid.")

    if len(payload) > BULK_MAX_FILE_BYTES:
        raise ValueError("Bulk asset exceeds file size limit.")

    extension = extension.lower().lstrip(".")

    if extension in BULK_IMAGE_EXTENSIONS:
        return validate_artwork_image(payload, extension)

    if extension in BULK_VIDEO_EXTENSIONS:
        return validate_bulk_mp4(payload)

    if extension == "strm":
        from akl.standard_media import validate_standard_asset_file

        return validate_standard_asset_file(payload, "trailer", extension)

    raise ValueError("Unsupported bulk asset extension.")


def stage_bulk_artwork(image_url, final_path, fetch=None):
    """Download artwork beside its intended final destination.

    The caller supplies the normal AKL artwork filename.

    Return the temporary file path. Do not create, overwrite,
    rename or delete the final artwork file.

    The caller owns the temporary file after successful staging.
    """

    if not isinstance(image_url, str) or not image_url.startswith(
        ("https://", "http://")
    ):
        raise ValueError("Invalid artwork download URL.")

    destination = Path(final_path)

    if not destination.is_absolute():
        raise ValueError("Artwork destination must be absolute.")

    directory = destination.parent

    if not directory.is_dir():
        raise ValueError("Artwork destination directory is unavailable.")

    extension = destination.suffix.lower().lstrip(".")

    if extension not in BULK_FILE_EXTENSIONS:
        raise ValueError("Unsupported artwork extension.")

    if extension == "strm":
        from akl.standard_media import validate_standard_media_url

        validate_standard_media_url(image_url)
        payload = image_url.encode("utf-8")
    else:
        if fetch is None:
            from akl.utils import net

            def fetch(url):
                return net.get_URL(
                    url,
                    url_log="[asset URL hidden]",
                    verify_ssl=True,
                    content_type=net.ContentType.BYTES
                )

        payload, http_code = fetch(image_url)

        if http_code != 200:
            raise IOError(
                "Artwork download failed with HTTP status {}".format(
                    http_code
                )
            )

    validate_bulk_asset_file(payload, extension)

    fd, temporary = tempfile.mkstemp(
        prefix=".akl-artwork-",
        suffix=".tmp",
        dir=str(directory)
    )

    temporary = Path(temporary)

    try:
        with os.fdopen(fd, "wb") as output:
            output.write(payload)
            output.flush()
            os.fsync(output.fileno())

        if temporary.stat().st_size != len(payload):
            raise IOError("Staged artwork file size mismatch.")

        return str(temporary)

    except BaseException:
        if temporary.exists():
            temporary.unlink()
        raise


def download_system_artwork_safely(
        image_url,
        final_path,
        asset_id,
        overwrite_existing=False,
        fetch=None):
    """Validate and atomically publish an authorized system asset.

    The caller must authorize ownership of the destination.
    Existing files are protected unless overwrite is explicitly enabled.
    """
    import stat
    import hashlib

    if type(overwrite_existing) is not bool:
        raise ValueError("Invalid artwork overwrite setting.")

    destination = Path(final_path)

    if not destination.is_absolute():
        raise ValueError("System artwork destination must be absolute.")

    if not destination.parent.is_dir():
        raise ValueError("System artwork directory is unavailable.")

    if (destination.suffix.lower() == ".strm"
            or not bulk_asset_extension_supported(
                asset_id, destination.suffix
            )):
        raise ValueError("Unsupported system artwork format.")

    def inspect_destination():
        try:
            info = destination.lstat()
        except FileNotFoundError:
            return None

        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_nlink != 1
            or getattr(info, "st_file_attributes", 0)
            & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
        ):
            raise ValueError("Unsafe system artwork destination.")

        # Windows may report different ctime values through
        # lstat and fstat for the same unchanged file.
        # Content integrity is verified separately with SHA-256.
        def fingerprint(file_info):
            return (
                file_info.st_dev,
                file_info.st_ino,
                file_info.st_mode,
                file_info.st_nlink,
                file_info.st_size,
                file_info.st_mtime_ns,
            )

        before = fingerprint(info)

        # An existing file that cannot be overwritten does not
        # require content hashing.
        if not overwrite_existing:
            return before

        digest = hashlib.sha256()

        with destination.open("rb") as existing_file:
            if fingerprint(os.fstat(existing_file.fileno())) != before:
                raise IOError(
                    "System artwork changed before content verification."
                )

            for block in iter(
                lambda: existing_file.read(1024 * 1024),
                b""
            ):
                digest.update(block)

            if fingerprint(os.fstat(existing_file.fileno())) != before:
                raise IOError(
                    "System artwork changed during content verification."
                )

        if fingerprint(destination.lstat()) != before:
            raise IOError(
                "System artwork destination changed during verification."
            )

        return before + (digest.hexdigest(),)

    original = inspect_destination()

    if original is not None and not overwrite_existing:
        return None

    temporary = None

    try:
        temporary = Path(
            stage_bulk_artwork(
                image_url,
                str(destination),
                fetch=fetch
            )
        )

        if inspect_destination() != original:
            raise IOError(
                "System artwork destination changed during download."
            )

        if original is None:
            # Publish without replacing a file created during download.
            os.link(str(temporary), str(destination))
        else:
            # The existing file remains intact until publication.
            os.replace(str(temporary), str(destination))

        return str(destination)

    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
