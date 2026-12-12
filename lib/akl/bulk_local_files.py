# Local file discovery for authorized bulk scraping.

from akl import constants
from akl.utils import io, text


def find_local_nfo(rom):
    """Find an NFO alongside the original scanned ROM."""
    rom_path = rom.get_scanned_data_element_as_file("file")

    if not rom_path:
        return None

    nfo_path = rom_path.changeExtension(".nfo")

    if nfo_path and nfo_path.exists():
        return nfo_path

    return None


def find_local_artwork(rom, asset_ids, cached_directories=None):
    """Discover existing artwork without modifying files."""
    identifier = text.str_to_filename_str(
        rom.get_identifier()
    )

    if not identifier:
        return {}

    results = {}
    if cached_directories is None:
        cached_directories = set()

    for asset_id in dict.fromkeys(asset_ids):
        if asset_id not in constants.ROM_ASSET_ID_LIST:
            continue

        if asset_id == constants.ASSET_MANUAL_ID:
            continue

        directory = rom.get_asset_path(asset_id)

        if directory is None:
            continue

        extensions = constants.IMAGE_EXTENSION_LIST

        if asset_id == constants.ASSET_TRAILER_ID:
            extensions = constants.TRAILER_EXTENSION_LIST

        search_extensions = (
            io.get_filesearch_extension_list(extensions)
        )

        directory_key = directory.getPath()

        if not directory_key:
            continue

        if directory_key not in cached_directories:
            io.misc_add_file_cache(directory)
            cached_directories.add(directory_key)

        asset = io.misc_search_file_cache(
            directory,
            identifier,
            search_extensions
        )

        if asset and asset.exists():
            results[asset_id] = asset

    return results


def read_local_metadata(rom, metadata_ids, ignore_title=False):
    """Read selected metadata from an existing local NFO.

    Return a detached ROM and the fields actually read.
    Return (None, []) when no readable NFO exists.
    """
    import copy

    nfo_path = find_local_nfo(rom)

    if nfo_path is None:
        return None, []

    document = nfo_path.readXml()

    if document is None:
        return None, []

    result = copy.deepcopy(rom)
    selected = set(metadata_ids)
    applied = []

    fields = (
        ("title", "title", "set_name"),
        ("year", "year", "set_releaseyear"),
        ("genre", "genre", "set_genre"),
        ("developer", "developer", "set_developer"),
        ("rating", "rating", "set_rating"),
        ("plot", "plot", "set_plot"),
        ("nplayers", "nplayers", "set_number_of_players"),
        ("esrb", "esrb", "set_esrb_rating"),
        ("pegi", "pegi", "set_pegi_rating"),
    )

    for field_id, xml_name, setter_name in fields:
        if field_id not in selected:
            continue

        if field_id == constants.META_TITLE_ID and ignore_title:
            continue

        element = document.find(xml_name)

        if xml_name == "developer" and (
            element is None
            or not (element.text or "").strip()
        ):
            element = document.find("publisher")

        if element is None:
            continue

        value = (element.text or "").strip()

        if not value:
            continue

        getattr(result, setter_name)(value)
        applied.append(field_id)

    return result, applied
