"""Private staging for standard scraper artwork.

This module does not publish final artwork or modify ROM data.
The caller owns successfully returned pending artwork records.
"""

import os
import stat
import tempfile
from pathlib import Path

from akl.standard_media import (
    normalize_standard_extension,
    standard_asset_extension_supported,
    validate_standard_media_url,
    validate_standard_asset_file,
)


def _require_regular_staged_file(path):
    info = path.lstat()

    if (
        not stat.S_ISREG(info.st_mode)
        or info.st_nlink != 1
        or getattr(info, "st_file_attributes", 0)
        & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    ):
        raise ValueError("Unsafe staged artwork file.")

    return info


def stage_standard_artwork(
        rom_id,
        asset_id,
        original_path,
        final_path,
        translated_path,
        image_url,
        download,
        is_cancelled,
        overwrite_existing=False):
    """Stage one physical asset without changing its final destination.

    download receives the URL and an absolute native temporary filename.
    It must return the native filename actually downloaded.

    Return a pending artwork record, or None when cancelled or when
    an existing destination is protected by the overwrite setting.

    Publication and database ownership checks belong to the caller's
    storage transaction.
    """

    if not isinstance(rom_id, str) or not rom_id.strip():
        raise ValueError("Invalid ROM identifier.")

    if not isinstance(original_path, str):
        raise ValueError("Invalid original artwork path.")

    if not isinstance(final_path, str) or not final_path.strip():
        raise ValueError("Invalid final artwork path.")

    if type(overwrite_existing) is not bool:
        raise ValueError("Invalid artwork overwrite setting.")

    if not callable(download) or not callable(is_cancelled):
        raise ValueError("Invalid artwork staging callbacks.")

    if is_cancelled():
        return None

    if (
        isinstance(translated_path, str)
        and translated_path.lower().startswith("smb://")
    ):
        from akl.standard_smb_artwork import stage_smb_artwork

        return stage_smb_artwork(
            rom_id,
            asset_id,
            original_path,
            final_path,
            translated_path,
            image_url,
            download,
            is_cancelled,
            overwrite_existing=overwrite_existing,
        )

    destination = Path(translated_path)

    if not destination.is_absolute():
        raise ValueError("Artwork staging requires a native absolute path.")

    if not destination.parent.is_dir():
        raise ValueError("Artwork destination directory is unavailable.")

    extension = normalize_standard_extension(destination.suffix)

    if (
        extension == "url"
        or not standard_asset_extension_supported(asset_id, extension)
    ):
        raise ValueError("Unsupported physical artwork format.")

    validate_standard_media_url(image_url)

    if os.path.lexists(str(destination)):
        _require_regular_staged_file(destination)

        if not overwrite_existing:
            return None

    pending_path = None
    completed = False

    try:
        with tempfile.TemporaryDirectory(
            prefix=".akl-download-",
            dir=str(destination.parent)
        ) as private_directory:

            temporary = (
                Path(private_directory) / ("asset." + extension)
            )

            if is_cancelled():
                return None

            result = download(image_url, str(temporary))

            if is_cancelled():
                return None

            if not isinstance(result, (str, os.PathLike)):
                raise IOError("Provider did not return staged artwork.")

            if Path(result) != temporary:
                raise IOError("Provider returned an unexpected artwork path.")

            info = _require_regular_staged_file(temporary)

            if info.st_size <= 0:
                raise ValueError("Empty staged artwork.")

            payload = temporary.read_bytes()

            if len(payload) != info.st_size:
                raise IOError("Staged artwork size changed.")

            validate_standard_asset_file(
                payload, asset_id, extension, image_url
            )

            if is_cancelled():
                return None

            # Transfer validated bytes to the existing pending-artwork
            # filename convention. Never publish to the final filename.

            with tempfile.NamedTemporaryFile(
                mode="wb",
                prefix=".akl-artwork-",
                suffix=".tmp",
                dir=str(destination.parent),
                delete=False
            ) as output:

                pending_path = Path(output.name)

                written = output.write(payload)

                if written != len(payload):
                    raise IOError("Incomplete pending artwork write.")

                output.flush()
                os.fsync(output.fileno())

            _require_regular_staged_file(pending_path)

            if pending_path.read_bytes() != payload:
                raise IOError("Pending artwork verification failed.")

            if is_cancelled():
                return None

        # The private provider download directory has now been removed.

        if is_cancelled():
            return None

        if os.path.lexists(str(destination)):
            _require_regular_staged_file(destination)

            if not overwrite_existing:
                return None

        record = {
            "rom_id": rom_id,
            "asset_id": asset_id,
            "original_path": original_path,
            "final_path": final_path,
            "temporary_path": str(pending_path),
        }

        completed = True
        return record

    finally:
        if not completed and pending_path is not None:
            pending_path.unlink(missing_ok=True)
