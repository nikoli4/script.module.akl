# -*- coding: utf-8 -*-
"""Shared, read-only ROM path recognition rules.

These functions identify structural characteristics of ROM paths.
Recognition does not establish file existence, scanner provenance,
source ownership or authorization to remove a database record.

No Kodi dependencies, filesystem access or database access.
"""

CANONICAL_EBOOT = "canonical_eboot"
PS3_SUPPLEMENTAL = "ps3_supplemental"
PS3_UNRELATED_BIN = "ps3_unrelated_bin"
UNCLASSIFIED = "unclassified"

_PS3_EBOOT_SUFFIX = "/ps3_game/usrdir/eboot.bin"


def _normalized_path(path):
    """Normalize separators and case as in the existing folder scanner."""
    if not isinstance(path, str) or not path.strip():
        return ""

    return path.replace("\\", "/").rstrip("/").lower()


def is_canonical_ps3_eboot(path):
    """Recognize the canonical PS3 disc-folder launch path."""
    return _normalized_path(path).endswith(_PS3_EBOOT_SUFFIX)


def recognize_ps3_path(
    path,
    extension,
    *,
    ps3_disc_folder_source=False,
    is_ps3_platform=False,
):
    """Apply the existing PS3 structural recognition rules.

    The caller supplies independently established source context.
    The extension is supplied by the caller to preserve the scanner's
    existing file-extension semantics.

    UNCLASSIFIED is not a declaration that a file is a valid ROM.
    Rejection classifications are not removal authorizations.
    """
    normalized = _normalized_path(path)

    if not normalized:
        return UNCLASSIFIED

    if not isinstance(extension, str):
        return UNCLASSIFIED

    if not (ps3_disc_folder_source or is_ps3_platform):
        return UNCLASSIFIED

    # Preserve the existing scanner's precedence: supplemental
    # content is rejected even if it contains an EBOOT-like path.
    if "/ps3_extra/" in normalized:
        return PS3_SUPPLEMENTAL

    if extension.lower() == ".bin":
        if is_canonical_ps3_eboot(path):
            return CANONICAL_EBOOT

        return PS3_UNRELATED_BIN

    return UNCLASSIFIED


def has_ps3_disc_folder_structure(paths):
    """Detect canonical EBOOT paths in a candidate inventory."""
    return any(is_canonical_ps3_eboot(path) for path in paths)
