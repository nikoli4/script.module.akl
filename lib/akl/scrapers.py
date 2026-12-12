# -*- coding: utf-8 -*-

# Advanced Kodi Launcher scraping engine.
#
# --- Information about scraping ---
# https://github.com/muldjord/skyscraper
# https://github.com/muldjord/skyscraper/blob/master/docs/SCRAPINGMODULES.md

# Copyright (c) Chrisism <crizizz@gmail.com>
# Copyright (c) 2016-2019 Wintermute0110 <wintermute0110@gmail.com>
#
# This program is free software; you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation; version 2 of the License.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.
# See the GNU General Public License for more details.


# --- Python standard library ---
from __future__ import unicode_literals
from __future__ import division
from __future__ import annotations

import logging
import typing
import abc
import time
from datetime import datetime
import os
import re
import json

# Kodi libs
import xbmcgui

# AKL libs
from akl.utils import kodi, io, net, text
from akl import constants, platforms, settings
from akl import api

from akl.api import ROMObj


# --- Scraper use cases ---------------------------------------------------------------------------
# THIS DOCUMENTATION IS OBSOLETE, IT MUST BE UPDATED TO INCLUDE THE SCRAPER DISK CACHE.
#
# The ScraperFactory class is resposible to create a ScraperStrategy object according to the
# addon settings and to keep a cached dictionary of Scraper objects.
#
# The actual scraping is done by the ScraperStrategy object, which has the logic to download
# images, rename them, etc., and to interact with the scraped object (ROM, Std Launchers).
#
# The Scraper objects only know of to pull information from websites or offline XML databases.
# Scraper objects do not need to reference Launcher or ROM objects. Pass to them the required
# properties like platform. Launcher and ROM objects are know by the ScraperStrategy but not
# by the Scraper objects.
#
# --- NOTES ---
# 1) There is one and only one global ScraperFactory object named g_scraper_factory.
#
# 2) g_scraper_factory keeps a list of instantiated scraper objects. Scrapers are identified
#    with a numerical list index. This is required to identify a concrete scraper object
#    from the addon settings.
#
# 3) g_scraper_factory must be able to report each scraper capabilities.
#
# 4) The actual object metadata/asset scraping is done by an scrap_strategy object instance.
#
# 5) progress_dialog_obj object instance is passed to the scrap_strategy instance.
#    In the ROM scanner the progress dialog is created in the scanner instance and
#    changed by the scanner/scraper objects.
#
# --- Use case A: ROM scanner ---------------------------------------------------------------------
# The ROM scanner case also applies when the user selects "Rescrape ROM assets" in the Launcher
# context menu.
#
# --- Algorithm ---
# 1) Create a ScraperFactory global object g_scraper_factory.
# 1.1) For each scraper class one and only one object is instantiated and initialised.
#      This per-scraper unique object simplifies the coding of the scraper cache.
#      The unique scraper objects are stored inside the global g_scraper_factory and can
#      be reused.
#
# 2) Create a ScraperStrategy object with the g_scraper_factory object.
# 2.1) g_scraper_factory checks for unset artwork directories. Disable unconfigured assets.
# 2.2) Check for duplicate artwork directories. Disable assets for duplicated directories.
# 2.3) Read the addon settings and create the metadata scraper to process ROMs.
# 2.4) For each asset type not disabled create the asset scraper.
# 2.5) Finally, create and return the ScraperStrategy object.
#
# 3) For each ROM object scrape the metadata and assets with the ScraperStrategy object.
#
# --- Code example ---
# scrap_strategy.process_ROM() scrapes all enabled assets in sequence using all the
# configured scrapers (primary, secondary).
#
# g_scraper_factory = ScraperFactory(g_PATHS, g_settings)
# scrap_strategy = g_scraper_factory.create_scanner(launcher_obj, progress_dialog_obj)
# scrap_strategy.process_ROM(rom_obj, None))
#
# --- Use case B: ROM context menu ---------------------------------------------------------------
# In the ROM context menu the scraper object may be called multiple times by the recursive
# context menu.
#
# Scrapers should report the assets they support to build the dynamic context menu.
#
# The scraping mode when using the context menu is always manual.
#
# --- Use case C: Standalone Launcher context menu -----------------------------------------------
# In the Standalone Launcher context menu the situation is similar to the ROM context menu.
# The difference is that rom_obj is a Launcher object instance instead of a ROM object.
# -----------------------------------------------------------------------------------------------
class ScraperSettings(object):

    def __init__(self):
        self.scrape_metadata_policy = constants.SCRAPE_POLICY_TITLE_ONLY
        self.scrape_assets_policy = constants.SCRAPE_POLICY_LOCAL_ONLY

        self.search_term_mode = constants.SCRAPE_AUTOMATIC
        self.game_selection_mode = constants.SCRAPE_AUTOMATIC
        self.asset_selection_mode = constants.SCRAPE_AUTOMATIC

        self.metadata_IDs_to_scrape = constants.METADATA_IDS
        self.asset_IDs_to_scrape = constants.ROM_ASSET_ID_LIST

        self.overwrite_existing_meta = False
        self.overwrite_existing_assets = False

        self.ignore_scrap_title = False
        self.clean_tags = False
        self.update_nfo_files = False
        self.show_info_verbose = False

    def get_data_dic(self) -> dict:
        return self.__dict__

    @staticmethod
    def from_addon_settings():
        scraper_settings = ScraperSettings()

        scraper_settings.scrape_metadata_policy = settings.getSettingAsInt('scrape_metadata_policy')
        scraper_settings.scrape_assets_policy = settings.getSettingAsInt('scrape_assets_policy')
        scraper_settings.game_selection_mode = settings.getSettingAsInt('game_selection_mode')
        scraper_settings.asset_selection_mode = settings.getSettingAsInt('asset_selection_mode')

        scraper_settings.ignore_scrap_title = settings.getSettingAsBool('scan_ignore_scrap_title')
        scraper_settings.clean_tags = settings.getSettingAsBool('scan_clean_tags')
        scraper_settings.update_nfo_files = settings.getSettingAsBool('scan_update_NFO_files')

        return scraper_settings

    @staticmethod
    def from_settings_dict(settings: dict):
        scraper_settings = ScraperSettings()

        scraper_settings.scrape_metadata_policy = settings['scrape_metadata_policy']
        scraper_settings.scrape_assets_policy = settings['scrape_assets_policy']
        scraper_settings.search_term_mode = settings['search_term_mode']
        scraper_settings.game_selection_mode = settings['game_selection_mode']
        scraper_settings.asset_selection_mode = settings['asset_selection_mode']
        scraper_settings.metadata_IDs_to_scrape = settings['metadata_IDs_to_scrape']
        scraper_settings.asset_IDs_to_scrape = settings['asset_IDs_to_scrape']
        scraper_settings.overwrite_existing_meta = settings['overwrite_existing_meta']
        scraper_settings.overwrite_existing_assets = settings['overwrite_existing_assets']

        scraper_settings.ignore_scrap_title = settings['ignore_scrap_title']
        scraper_settings.clean_tags = settings['clean_tags']
        scraper_settings.update_nfo_files = settings['update_nfo_files']
        scraper_settings.show_info_verbose = settings['show_info_verbose']

        return scraper_settings


# This class is used to filter No-Intro BIOS ROMs and MAME BIOS, Devices and Mecanichal machines.
# No-Intro BIOSes are easy to filter, filename starts with '[BIOS]'
# MAME is more complicated. The Offline Scraper includes 3 JSON filenames
#   MAME_BIOSes.json
#   MAME_Devices.json
#   MAME_Mechanical.json
# used to filter MAME machines.
# This class is (will be) used in the ROM Scanner.
class FilterROM(object):
    def __init__(self, PATHS, settings, platform):
        self.logger = logging.getLogger(__name__)
        self.logger.debug('FilterROM.__init__() BEGIN...')

        self.PATHS = PATHS
        self.settings = settings
        self.platform = platform
        self.addon_dir = self.settings['scraper_akloffline_addon_code_dir']

        # If platform is MAME load the BIOS, Devices and Mechanical databases.
        if self.platform == platforms.PLATFORM_MAME_LONG:
            BIOS_path = os.path.join(self.addon_dir, 'data-AOS', 'MAME_BIOSes.json')
            Devices_path = os.path.join(self.addon_dir, 'data-AOS', 'MAME_Devices.json')
            Mechanical_path = os.path.join(self.addon_dir, 'data-AOS', 'MAME_Mechanical.json')
            BIOS_list = self._load_JSON(BIOS_path)
            Devices_list = self._load_JSON(Devices_path)
            Mechanical_list = self._load_JSON(Mechanical_path)
            # Convert lists to sets to execute efficiently 'x in y' operation.
            self.BIOS_set = {i for i in BIOS_list}
            self.Devices_set = {i for i in Devices_list}
            self.Mechanical_set = {i for i in Mechanical_list}

    def _load_JSON(self, filename):
        self.logger.debug('FilterROM::_load_JSON() Loading "{}"'.format(filename))
        with open(filename) as file:
            data = json.load(file)

        return data

    # Returns True if ROM is filtered, False otherwise.
    def ROM_is_filtered(self, basename):
        self.logger.debug('FilterROM::ROM_is_filtered() Testing "{}"'.format(basename))
        if not self.settings['scan_ignore_bios']:
            self.logger.debug('FilterROM::ROM_is_filtered() Filters disabled. Return False.')
            return False

        if self.platform == platforms.PLATFORM_MAME_LONG:
            if basename in self.BIOS_set:
                self.logger.debug('FilterROM::ROM_is_filtered() Filtered MAME BIOS "{}"'.format(basename))
                return True
            if basename in self.Devices_set:
                self.logger.debug('FilterROM::ROM_is_filtered() Filtered MAME Device "{}"'.format(basename))
                return True
            if basename in self.Mechanical_set:
                self.logger.debug('FilterROM::ROM_is_filtered() Filtered MAME Mechanical "{}"'.format(basename))
                return True
        else:
            # If it is not MAME it is No-Intro
            # Name of bios is: '[BIOS] Rom name example (Rev A).zip'
            BIOS_m = re.findall(r'\[BIOS\]', basename)
            if BIOS_m:
                self.logger.debug('FilterROM::ROM_is_filtered() Filtered No-Intro BIOS "{}"'.format(basename))
                return True

        return False


#
# Main scraping logic.
#
class ScrapeStrategy(object):

    # --- Class variables ------------------------------------------------------------------------
    # --- Metadata actions ---
    ACTION_META_NONE = 0
    ACTION_META_TITLE_ONLY = 100
    ACTION_META_NFO_FILE = 200
    ACTION_META_SCRAPER = 300

    # --- Asset actions ---
    ACTION_ASSET_NONE = 0
    ACTION_ASSET_LOCAL_ASSET = 100
    ACTION_ASSET_SCRAPER = 200

    SCRAPE_ROM = 'ROM'
    SCRAPE_LAUNCHER = 'Launcher'

    # --- Constructor ----------------------------------------------------------------------------
    # @param settings: [dict] Addon settings.
    def __init__(self,
                 webservice_host: str,
                 webservice_port: int,
                 scraper_settings: ScraperSettings,
                 scraper: Scraper,
                 progress_dialog: kodi.ProgressDialog):

        self.logger = logging.getLogger(__name__)
        self.logger.debug('ScrapeStrategy.__init__() Initializing ScrapeStrategy...')

        self.webservice_host = webservice_host
        self.webservice_port = webservice_port
        self.scraper_settings = scraper_settings

        # default set to given scraper so that reference exists
        self.meta_scraper_obj: Scraper = scraper
        self.asset_scraper_obj: Scraper = scraper

        # Check if scraper is ready for operation (missing API keys, etc.). If not disable scraper.
        # Display error reported in status_dic as Kodi dialogs.
        status_dic = kodi.new_status_dic('No error')
        if scraper is not None:
            scraper.check_before_scraping(status_dic)
            if not status_dic['status']:
                kodi.dialog_OK(status_dic['msg'])
                self.scraper_settings.scrape_metadata_policy = constants.SCRAPE_ACTION_NONE
                self.scraper_settings.scrape_assets_policy = constants.SCRAPE_ACTION_NONE

        if self.scraper_settings.scrape_metadata_policy == constants.SCRAPE_POLICY_TITLE_ONLY or \
            self.scraper_settings.scrape_metadata_policy == constants.SCRAPE_POLICY_LOCAL_ONLY or \
                self.scraper_settings.scrape_metadata_policy == constants.SCRAPE_ACTION_NONE:
            self.meta_scraper_obj = Null_Scraper()
        if self.scraper_settings.scrape_assets_policy == constants.SCRAPE_ACTION_NONE:
            self.asset_scraper_obj = Null_Scraper()

        self.meta_and_asset_scraper_same = self.meta_scraper_obj is self.asset_scraper_obj
        self.pdialog = progress_dialog
        self._pending_standard_artwork = []
        self._standard_submission_started = False
        self._standard_completed_rom_ids = set()
        self._standard_artwork_identifier = None
        self.pdialog_verbose = scraper_settings.show_info_verbose

        self.logger.debug('========================== Applied scraper settings ==========================')
        self.logger.debug('Metadata policy:      {}'.format(self._translate(scraper_settings.scrape_metadata_policy)))
        self.logger.debug('Search term input:    {}'.format(self._translate(scraper_settings.search_term_mode)))
        self.logger.debug('Game selection:       {}'.format(self._translate(scraper_settings.game_selection_mode)))
        self.logger.debug('Metadata IDs:         {}'.format(', '.join(scraper_settings.metadata_IDs_to_scrape)))
        self.logger.debug('Assets policy:        {}'.format(self._translate(scraper_settings.scrape_assets_policy)))
        self.logger.debug('Asset selection:      {}'.format(self._translate(scraper_settings.asset_selection_mode)))
        self.logger.debug('Asset IDs:            {}'.format(', '.join(scraper_settings.asset_IDs_to_scrape)))
        self.logger.debug('Overwrite existing:')
        self.logger.debug(' - Metadata           {}'.format('Yes' if scraper_settings.overwrite_existing_meta else 'No'))
        self.logger.debug(' - Assets             {}'.format('Yes' if scraper_settings.overwrite_existing_assets else 'No'))
        self.logger.debug('Ignore scrape title:  {}'.format('Yes' if scraper_settings.ignore_scrap_title else 'No'))
        self.logger.debug('Update NFO files:     {}'.format('Yes' if scraper_settings.update_nfo_files else 'No'))
        self.logger.debug('==============================================================================')

    def process_roms(self, entity_type: int, entity_id) -> typing.List[ROMObj]:
        if not self._begin_standard_processing():
            return None

        if not self._standard_processing_enabled():
            return None

        completed = []
        retain_results = False
        progress_started = False

        try:
            if entity_type == constants.OBJ_SOURCE:
                roms = api.client_get_roms_in_source(
                    self.webservice_host,
                    self.webservice_port,
                    entity_id,
                )
            elif entity_type == constants.OBJ_ROMCOLLECTION:
                roms = api.client_get_roms_in_collection(
                    self.webservice_host,
                    self.webservice_port,
                    entity_id,
                )
            else:
                raise ValueError("Unsupported standard scraper entity.")

            if not isinstance(roms, list) or not roms:
                return None

            inventory = set()

            for rom in roms:
                rom_id = rom.get_id()

                if (
                    not isinstance(rom_id, str)
                    or not rom_id.strip()
                    or rom_id in inventory
                ):
                    raise ValueError("Invalid or duplicate ROM inventory.")

                inventory.add(rom_id)

            if self.pdialog.isCanceled():
                return None

            self.pdialog.startProgress(
                "Scraping multiple ROMs",
                len(roms),
            )

            progress_started = True

            all_paths = []

            for rom in roms:
                all_paths.extend(rom.get_all_asset_paths())

            self._cache_assets(all_paths)

            for index, rom in enumerate(roms):
                if self.pdialog.isCanceled():
                    break

                self.pdialog.updateProgress(index)

                self.pdialog.updateMessage(
                    "Scraping ROM {}...".format(rom.get_name() or rom.get_identifier())
                )

                try:
                    result = self._process_standard_rom(rom)

                    if result is not None:
                        completed.append(result)

                except Exception:
                    self.logger.exception(
                        "Could not scrape ROM %s",
                        rom.get_id(),
                    )

                    kodi.notify_warn(
                        "Could not scrape {}".format(
                            rom.get_name() or rom.get_identifier()
                        )
                    )

                if self.pdialog.isCanceled():
                    break

            cancelled = self.pdialog.isCanceled()

            self.pdialog.endProgress()
            progress_started = False

            cancelled = cancelled or self.pdialog.isCanceled()

            if cancelled:
                if not completed:
                    return None

                if not kodi.dialog_yesno(
                    "Stopping ROM scraping. "
                    "Store currently scraped items anyway?"
                ):
                    return None

            if not completed:
                return None

            retain_results = True
            return completed

        except Exception:
            self.logger.exception(
                "Standard collection or source scraping failed."
            )

            return None

        finally:
            try:
                if progress_started:
                    self.pdialog.endProgress()
            finally:
                if not retain_results:
                    self.discard_pending_standard_artwork()
                    self._standard_completed_rom_ids.clear()



    def _stage_bulk_rom_artwork(self, rom, scraper, identifier):
        """Stage selected images without changing the ROM or final files.

        The scraper must already have the correct ROM candidate.

        Return pending artwork records, or None on cancellation.
        The caller owns returned temporary files.
        """

        from pathlib import Path
        from akl.bulk_artwork import (
            stage_bulk_artwork,
            bulk_asset_extension_supported,
        )

        settings = self.scraper_settings

        if settings.scrape_assets_policy == constants.SCRAPE_ACTION_NONE:
            return []

        if settings.scrape_assets_policy not in (constants.SCRAPE_POLICY_SCRAPE_ONLY, constants.SCRAPE_POLICY_LOCAL_AND_SCRAPE):
            raise ValueError("Unsupported bulk artwork policy.")

        if settings.asset_selection_mode not in (constants.SCRAPE_AUTOMATIC, constants.SCRAPE_MANUAL):
            raise ValueError("Unsupported bulk artwork selection mode.")

        if scraper is None or not scraper.candidate:
            return []

        pending = []
        completed = False

        try:
            for asset_id in dict.fromkeys(settings.asset_IDs_to_scrape):

                if self.pdialog.isCanceled():
                    return None

                if asset_id not in constants.ROM_ASSET_ID_LIST:
                    raise ValueError("Unsupported bulk artwork type.")

                if not scraper.supports_asset_ID(asset_id):
                    continue

                existing = rom.get_asset(asset_id)

                if existing and not settings.overwrite_existing_assets:
                    continue

                directory = rom.get_asset_path(asset_id)

                if directory is None:
                    self.logger.warning(
                        "Bulk artwork: No directory for %s / %s",
                        identifier,
                        asset_id
                    )
                    continue

                self.pdialog.updateMessage(
                    "Scraping {} artwork for {}...".format(
                        asset_id,
                        rom.get_name() or identifier
                    )
                )

                staged_path = None
                prepared_fetch = None
                prepared_discard = None

                try:
                    prepared_fetch = getattr(
                        scraper,
                        "fetch_prepared_bulk_artwork",
                        None
                    )

                    prepared_discard = getattr(
                        scraper,
                        "discard_prepared_bulk_artwork",
                        None
                    )

                    if prepared_fetch is not None and (
                        not callable(prepared_fetch)
                        or not callable(prepared_discard)
                    ):
                        raise ValueError(
                            "Invalid prepared bulk artwork interface."
                        )
                    status = kodi.new_status_dic("No error")

                    candidates = scraper.get_assets(
                        asset_id,
                        status
                    )

                    if self.pdialog.isCanceled():
                        return None

                    if not status["status"]:
                        if status["dialog"] == kodi.KODI_MESSAGE_CANCEL:
                            return None
                        self._record_bulk_retrieval_issue(
                            rom, "error_rom_ids"
                        )
                        continue

                    if not candidates:
                        continue

                    asset_index = 0

                    if settings.asset_selection_mode == constants.SCRAPE_MANUAL:
                        import xbmcgui

                        options = []

                        for item in candidates:
                            thumbnail = item.get("url_thumb", "")
                            list_item = xbmcgui.ListItem(
                                label=item.get("display_name", asset_id),
                                label2=thumbnail
                            )

                            if thumbnail:
                                list_item.setArt({"icon": thumbnail, "thumb": thumbnail})

                            options.append(list_item)

                        self.pdialog.close()
                        try:
                            asset_index = xbmcgui.Dialog().select(
                                "Select {} for {}".format(asset_id, identifier),
                                options,
                                useDetails=True
                            )
                        finally:
                            self.pdialog.reopen()

                        if (
                            asset_index is None
                            or asset_index < 0
                            or asset_index >= len(candidates)
                        ):
                            return None

                    selected = candidates[asset_index]

                    url, url_log = scraper.resolve_asset_URL(
                        selected,
                        status
                    )

                    if not status["status"] or not url:
                        if status["dialog"] == kodi.KODI_MESSAGE_CANCEL:
                            return None
                        self._record_bulk_retrieval_issue(
                            rom, "error_rom_ids"
                        )
                        continue

                    extension = scraper.resolve_asset_URL_extension(
                        selected,
                        url,
                        status
                    )

                    if self.pdialog.isCanceled():
                        return None

                    if not status["status"]:
                        if status["dialog"] == kodi.KODI_MESSAGE_CANCEL:
                            return None
                        self._record_bulk_retrieval_issue(
                            rom, "error_rom_ids"
                        )
                        continue

                    if not isinstance(extension, str):
                        self._record_bulk_retrieval_issue(
                            rom, "error_rom_ids"
                        )
                        continue

                    extension = extension.lower().lstrip(".")

                    if not bulk_asset_extension_supported(
                        asset_id, extension
                    ):
                        self._record_bulk_retrieval_issue(
                            rom, "error_rom_ids"
                        )
                        self.logger.info(
                            "Bulk artwork: Unsupported staged format %s",
                            extension
                        )
                        continue

                    filename = text.str_to_filename_str(identifier)

                    if (
                        not filename
                        or filename in (".", "..")
                        or "/" in filename
                        or chr(92) in filename
                        or ":" in filename
                    ):
                        raise ValueError("Invalid artwork filename.")

                    destination_FN = (
                        directory + filename
                    ).append("." + extension)

                    destination = Path(
                        destination_FN.getPathTranslated()
                    )

                    if not destination.is_absolute():
                        raise ValueError(
                            "Bulk artwork requires a local absolute path."
                        )

                    if not destination.parent.is_dir():
                        self.logger.warning(
                            "Bulk artwork: Destination directory unavailable."
                        )
                        continue

                    if (
                        destination.exists()
                        and not settings.overwrite_existing_assets
                    ):
                        continue

                    if prepared_fetch is None:
                        staged_path = stage_bulk_artwork(
                            url,
                            str(destination)
                        )
                    else:
                        def fetch_prepared(requested_url):
                            if requested_url != url:
                                raise ValueError(
                                    "Prepared artwork URL changed."
                                )

                            return prepared_fetch(
                                requested_url,
                                extension
                            )

                        staged_path = stage_bulk_artwork(
                            url,
                            str(destination),
                            fetch=fetch_prepared
                        )

                    if self.pdialog.isCanceled():
                        return None

                    pending.append({
                        "rom_id": rom.get_id(),
                        "asset_id": asset_id,
                        "original_path": existing or "",
                        "final_path": destination_FN.getPath(),
                        "temporary_path": staged_path,
                    })

                    staged_path = None

                    self.logger.info(
                        "BULK_ARTWORK: Staged %s for %s",
                        asset_id,
                        identifier
                    )

                except Exception as exc:
                    self._record_bulk_retrieval_issue(
                        rom, "error_rom_ids"
                    )
                    self.logger.warning(
                        "Bulk artwork staging failed for %s / %s (%s)",
                        identifier,
                        asset_id,
                        type(exc).__name__
                    )

                finally:
                    try:
                        if staged_path is not None:
                            Path(staged_path).unlink(missing_ok=True)
                    finally:
                        if callable(prepared_discard):
                            prepared_discard()

            if self.pdialog.isCanceled():
                return None

            completed = True
            return pending

        finally:
            if not completed:
                for item in pending:
                    Path(item["temporary_path"]).unlink(
                        missing_ok=True
                    )

    def process_bulk_roms(self, session_id: str):
        """Process an authorized bulk scrape inventory.

        Return successful ROMs, or None if the user cancels.
        Stage artwork separately from final ROM references.
        Never publish artwork or submit results here.
        """
        local_cached_directories = set()
        if not isinstance(session_id, str) or not session_id.strip():
            raise ValueError("A valid bulk session ID is required.")

        from pathlib import Path
        import copy

        from akl.bulk_local_files import (
            find_local_artwork,
            read_local_metadata,
        )

        self._pending_bulk_artwork = []

        # Reporting only. Never authorize storage from these records.
        self._bulk_retrieval_diagnostics = {
            "error_rom_ids": set(),
            "no_match_rom_ids": set(),
        }
        self._bulk_diagnostics_session_id = session_id

        settings = self.scraper_settings

        if settings.scrape_metadata_policy not in (
            constants.SCRAPE_ACTION_NONE,
            constants.SCRAPE_POLICY_TITLE_ONLY,
            constants.SCRAPE_POLICY_LOCAL_ONLY,
            constants.SCRAPE_POLICY_LOCAL_AND_SCRAPE,
            constants.SCRAPE_POLICY_SCRAPE_ONLY,
        ):
            raise ValueError(
                "Unsupported bulk metadata policy."
            )

        if settings.scrape_assets_policy not in (
            constants.SCRAPE_ACTION_NONE,
            constants.SCRAPE_POLICY_LOCAL_ONLY,
            constants.SCRAPE_POLICY_LOCAL_AND_SCRAPE,
            constants.SCRAPE_POLICY_SCRAPE_ONLY,
        ):
            raise ValueError(
                "Unsupported bulk artwork policy."
            )

        metadata_enabled = (
            settings.scrape_metadata_policy in (
                constants.SCRAPE_POLICY_TITLE_ONLY,
                constants.SCRAPE_POLICY_LOCAL_ONLY,
                constants.SCRAPE_POLICY_LOCAL_AND_SCRAPE,
                constants.SCRAPE_POLICY_SCRAPE_ONLY,
            )
            and bool(settings.metadata_IDs_to_scrape)
        )

        artwork_enabled = (
            settings.scrape_assets_policy in (
                constants.SCRAPE_POLICY_LOCAL_ONLY,
                constants.SCRAPE_POLICY_LOCAL_AND_SCRAPE,
                constants.SCRAPE_POLICY_SCRAPE_ONLY,
            )
            and bool(settings.asset_IDs_to_scrape)
        )

        if not metadata_enabled and not artwork_enabled:
            raise ValueError(
                "No bulk metadata or artwork selected."
            )

        if settings.search_term_mode not in (constants.SCRAPE_AUTOMATIC, constants.SCRAPE_MANUAL):
            raise ValueError("Unsupported bulk search term mode.")

        if settings.game_selection_mode not in (constants.SCRAPE_AUTOMATIC, constants.SCRAPE_MANUAL):
            raise ValueError("Unsupported bulk game selection mode.")

        if (
            artwork_enabled
            and settings.asset_selection_mode
            not in (constants.SCRAPE_AUTOMATIC, constants.SCRAPE_MANUAL)
        ):
            raise ValueError(
                "Unsupported bulk asset selection mode."
            )


        title_only = (
            settings.scrape_metadata_policy
            == constants.SCRAPE_POLICY_TITLE_ONLY
            and constants.META_TITLE_ID
            in settings.metadata_IDs_to_scrape
        )

        local_metadata = (
            metadata_enabled
            and settings.scrape_metadata_policy in (
                constants.SCRAPE_POLICY_LOCAL_ONLY,
                constants.SCRAPE_POLICY_LOCAL_AND_SCRAPE,
            )
        )

        local_artwork = (
            artwork_enabled
            and settings.scrape_assets_policy in (
                constants.SCRAPE_POLICY_LOCAL_ONLY,
                constants.SCRAPE_POLICY_LOCAL_AND_SCRAPE,
            )
        )

        remote_metadata = (
            metadata_enabled
            and settings.scrape_metadata_policy in (
                constants.SCRAPE_POLICY_LOCAL_AND_SCRAPE,
                constants.SCRAPE_POLICY_SCRAPE_ONLY,
            )
        )

        remote_artwork = (
            artwork_enabled
            and settings.scrape_assets_policy in (
                constants.SCRAPE_POLICY_LOCAL_AND_SCRAPE,
                constants.SCRAPE_POLICY_SCRAPE_ONLY,
            )
        )

        remote_required = remote_metadata or remote_artwork

        scraper = (
            self.meta_scraper_obj
            if remote_metadata
            else self.asset_scraper_obj
        )

        if remote_required and (
            scraper is None
            or isinstance(scraper, Null_Scraper)
        ):
            raise RuntimeError(
                "Bulk scraper is unavailable."
            )

        if remote_artwork:
            asset_scraper = self.asset_scraper_obj

            if (
                asset_scraper is None
                or isinstance(asset_scraper, Null_Scraper)
            ):
                raise RuntimeError(
                    "Bulk artwork scraper is unavailable."
                )

            if (
                remote_metadata
                and asset_scraper is not scraper
            ):
                raise ValueError(
                    "Combined bulk scraping requires one provider."
                )

        roms = api.client_get_bulk_scrape_roms(
            self.webservice_host,
            self.webservice_port,
            session_id
        )

        if not roms:
            return []

        successful = []
        pending_artwork = []
        completed = False

        self.pdialog.startProgress(
            "Scraping selected ROMs",
            len(roms)
        )

        try:
            for index, rom in enumerate(roms):
                if self.pdialog.isCanceled():
                    return None

                self.pdialog.updateProgress(index)

                identifier = rom.get_identifier()

                self.pdialog.updateMessage(
                    "Scraping ROM {}...".format(rom.get_name() or identifier)
                )

                try:
                    platform = rom.get_platform()
                    rom_path = rom.get_scanned_data_element_as_file("file")

                    if rom_path:
                        search_term = text.format_ROM_name_for_scraping(
                            rom_path.getBaseNoExt()
                        )
                    else:
                        search_term = rom.get_name()

                    metadata_success = False
                    staged = []
                    title_rom = None

                    if title_only and rom_path:
                        import copy

                        title_rom = copy.deepcopy(rom)
                        title_rom.set_name(
                            text.format_ROM_title(
                                rom_path.getBaseNoExt(),
                                settings.clean_tags
                            )
                        )
                        metadata_success = True

                    # Determine local availability before
                    # contacting the remote provider.

                    local_metadata_found = False
                    local_assets = {}

                    if local_metadata:
                        local_result, local_fields = read_local_metadata(
                            rom,
                            settings.metadata_IDs_to_scrape,
                            ignore_title=settings.ignore_scrap_title
                        )

                        if local_result is not None:
                            local_metadata_found = True
                            title_rom = local_result
                            metadata_success = True

                    eligible_assets = [
                        asset_id
                        for asset_id in settings.asset_IDs_to_scrape
                        if (
                            settings.overwrite_existing_assets
                            or not rom.get_asset(asset_id)
                        )
                        and asset_id != constants.ASSET_MANUAL_ID
                    ] if artwork_enabled else []

                    if local_artwork:
                        local_assets = find_local_artwork(rom, eligible_assets, cached_directories=local_cached_directories)

                    remote_asset_ids = [
                        asset_id
                        for asset_id in eligible_assets
                        if asset_id not in local_assets
                    ] if remote_artwork else []

                    rom_needs_remote_metadata = (
                        remote_metadata
                        and not local_metadata_found
                    )

                    rom_needs_remote_artwork = bool(
                        remote_asset_ids
                    )

                    candidate_available = False

                    if (
                        rom_needs_remote_metadata
                        or rom_needs_remote_artwork
                    ):
                        try:
                            scraper.clear_cache(identifier, platform)
                            scraper.set_candidate(
                                identifier, platform, None
                            )

                            status = kodi.new_status_dic("No error")

                            if settings.search_term_mode == constants.SCRAPE_MANUAL:
                                import xbmc

                                self.pdialog.close()
                                try:
                                    keyboard = xbmc.Keyboard(
                                        search_term,
                                        "Search term for {}".format(identifier)
                                    )
                                    keyboard.doModal()

                                    if not keyboard.isConfirmed():
                                        return None

                                    search_term = keyboard.getText().strip()

                                    if not search_term:
                                        return None
                                finally:
                                    self.pdialog.reopen()

                            candidates = scraper.get_candidates(
                                search_term,
                                rom,
                                platform,
                                status
                            )

                            if self.pdialog.isCanceled():
                                return None

                            if not status["status"]:
                                if status["dialog"] == kodi.KODI_MESSAGE_CANCEL:
                                    return None

                                self._record_bulk_retrieval_issue(rom, "error_rom_ids")
                                self.logger.warning(
                                    "Bulk candidate search failed for %s",
                                    identifier
                                )

                            elif candidates:
                                candidate_index = 0

                                if settings.game_selection_mode == constants.SCRAPE_MANUAL:
                                    self.pdialog.close()
                                    try:
                                        candidate_index = kodi.ListDialog().select(
                                            title="Select game for ROM {}".format(identifier),
                                            options_list=[
                                                candidate["display_name"]
                                                for candidate in candidates
                                            ]
                                        )
                                    finally:
                                        self.pdialog.reopen()

                                    if (
                                        candidate_index is None
                                        or candidate_index < 0
                                        or candidate_index >= len(candidates)
                                    ):
                                        return None

                                scraper.set_candidate(
                                    identifier,
                                    platform,
                                    candidates[candidate_index]
                                )

                                candidate_available = bool(
                                    scraper.candidate
                                )

                                if not candidate_available:
                                    self._record_bulk_retrieval_issue(
                                        rom, "error_rom_ids"
                                    )

                            else:
                                self._record_bulk_retrieval_issue(
                                    rom, "no_match_rom_ids"
                                )
                                self.logger.info(
                                    "No bulk scrape candidate for %s",
                                    identifier
                                )

                        except Exception:
                            self._record_bulk_retrieval_issue(rom, "error_rom_ids")
                            self.logger.exception(
                                "Bulk candidate processing failed for %s",
                                identifier
                            )

                    if self.pdialog.isCanceled():
                        return None



                    # Stage artwork using the original ROM
                    # identifier and original artwork paths.
                    if rom_needs_remote_artwork and candidate_available:
                        try:
                            # Restrict staging to artwork that
                            # was not found locally.
                            original_asset_ids = (
                                settings.asset_IDs_to_scrape
                            )

                            try:
                                settings.asset_IDs_to_scrape = (
                                    remote_asset_ids
                                )

                                staged = self._stage_bulk_rom_artwork(
                                    rom,
                                    scraper,
                                    identifier
                                )
                            finally:
                                settings.asset_IDs_to_scrape = (
                                    original_asset_ids
                                )

                            if staged is None:
                                return None

                            pending_artwork.extend(staged)

                        except Exception:
                            self._record_bulk_retrieval_issue(rom, "error_rom_ids")
                            self.logger.exception(
                                "Bulk artwork retrieval failed for %s",
                                identifier
                            )
                            staged = []

                    if self.pdialog.isCanceled():
                        return None

                    # Metadata retrieval is independent of
                    # artwork availability and download success.
                    if rom_needs_remote_metadata and candidate_available:
                        try:
                            import copy

                            status = kodi.new_status_dic(
                                "No error"
                            )

                            metadata = scraper.get_metadata(
                                status
                            )

                            if self.pdialog.isCanceled():
                                return None

                            if not status["status"]:
                                if (
                                    status["dialog"]
                                    == kodi.KODI_MESSAGE_CANCEL
                                ):
                                    return None

                                self._record_bulk_retrieval_issue(rom, "error_rom_ids")
                                self.logger.warning(
                                    "Bulk metadata retrieval failed for %s",
                                    identifier
                                )

                            elif metadata:
                                # Avoid retaining partially
                                # applied metadata on failure.
                                metadata_rom = copy.deepcopy(rom)

                                metadata_success = bool(
                                    self._apply_candidate_on_metadata(
                                        metadata,
                                        metadata_rom
                                    )
                                )

                                if metadata_success:
                                    rom = metadata_rom

                        except Exception:
                            self._record_bulk_retrieval_issue(rom, "error_rom_ids")
                            self.logger.exception(
                                "Bulk metadata processing failed for %s",
                                identifier
                            )

                    if self.pdialog.isCanceled():
                        return None

                    # Submit ROMs with successful metadata,
                    # staged artwork, or both.
                    if title_rom is not None:
                        rom = title_rom

                    # The storage service independently
                    # verifies local artwork references.
                    if metadata_success or staged or local_assets:
                        successful.append(rom)

                except Exception:
                    self._record_bulk_retrieval_issue(rom, "error_rom_ids")
                    self.logger.exception(
                        "Could not bulk scrape ROM %s",
                        identifier
                    )

                    if self.pdialog.isCanceled():
                        return None

            if self.pdialog.isCanceled():
                return None

            self.pdialog.updateProgress(len(roms))

            self._pending_bulk_artwork = pending_artwork
            completed = True

            return successful

        finally:
            try:
                if not completed:
                    for item in pending_artwork:
                        try:
                            Path(
                                item["temporary_path"]
                            ).unlink(missing_ok=True)
                        except OSError:
                            self.logger.exception(
                                "Could not remove staged bulk artwork."
                            )

                    self._pending_bulk_artwork = []
            finally:
                self.pdialog.endProgress()

    def discard_pending_bulk_artwork(self):
        """Discard unused staged files when cleanup is authorized.

        Never call after an uncertain server submission.
        """
        from pathlib import Path

        pending = getattr(self, "_pending_bulk_artwork", [])
        removed = 0
        remaining = []

        for item in pending:
            try:
                temporary = Path(item["temporary_path"])

                if (
                    not temporary.is_absolute()
                    or not temporary.name.startswith(".akl-artwork-")
                    or temporary.name.startswith(".akl-artwork-backup-")
                    or temporary.suffix != ".tmp"
                    or temporary.is_symlink()
                ):
                    remaining.append(item)
                    continue

                if not temporary.exists():
                    continue

                if (
                    not temporary.is_file()
                    or temporary.stat().st_nlink != 1
                ):
                    remaining.append(item)
                    continue

                temporary.unlink()
                removed += 1

            except Exception as exc:
                remaining.append(item)
                self.logger.warning(
                    "Bulk artwork temporary cleanup failed: %s",
                    type(exc).__name__,
                )

        self._pending_bulk_artwork = remaining

        self.logger.info(
            "BULK_ARTWORK: Cleanup removed=%d remaining=%d",
            removed,
            len(remaining),
        )

        return removed


    def _record_bulk_retrieval_issue(self, rom, category):
        """Record a reporting-only issue without affecting scraping."""
        try:
            diagnostics = getattr(
                self, "_bulk_retrieval_diagnostics", None
            )

            if diagnostics is None:
                return

            if category not in ("error_rom_ids", "no_match_rom_ids"):
                return

            rom_id = rom.get_id()

            if isinstance(rom_id, str) and rom_id.strip():
                diagnostics[category].add(rom_id)

        except Exception:
            # Diagnostics must never interrupt result retrieval.
            pass

    def _get_bulk_retrieval_diagnostics(self, session_id):
        """Return JSON-compatible diagnostics for this session only."""
        try:
            if getattr(
                self, "_bulk_diagnostics_session_id", None
            ) != session_id:
                return None

            diagnostics = getattr(
                self, "_bulk_retrieval_diagnostics", None
            )

            if diagnostics is None:
                return None

            return {
                "error_rom_ids": sorted(diagnostics["error_rom_ids"]),
                "no_match_rom_ids": sorted(diagnostics["no_match_rom_ids"]),
            }

        except Exception:
            return None

    def store_bulk_scraped_roms(
            self,
            scraper_id: str,
            session_id: str,
            scraped_roms):
        """Submit one completed bulk batch without automatic retries."""

        if scraped_roms is None:
            self.discard_pending_bulk_artwork()
            return False

        try:
            if not isinstance(scraped_roms, list):
                raise ValueError("Bulk results must be a list.")

            roms = [
                rom.get_data_dic()
                for rom in scraped_roms
            ]

        except Exception:
            # No API submission has occurred.
            self.discard_pending_bulk_artwork()
            raise

        pending_artwork = getattr(
            self,
            "_pending_bulk_artwork",
            []
        )

        retrieval_diagnostics = (
            self._get_bulk_retrieval_diagnostics(session_id)
        )

        reporting_kwargs = {}

        if retrieval_diagnostics is not None:
            reporting_kwargs["retrieval_diagnostics"] = retrieval_diagnostics

        if pending_artwork:
            stored = api.client_post_bulk_scraped_roms(
                self.webservice_host,
                self.webservice_port,
                session_id,
                scraper_id,
                roms,
                pending_artwork=pending_artwork,
                **reporting_kwargs
            )
            if stored is True:
                self.discard_pending_bulk_artwork()

            # Never remove recovery-related files after an
            # unsuccessful or uncertain submission.
            return stored

        return api.client_post_bulk_scraped_roms(
            self.webservice_host,
            self.webservice_port,
            session_id,
            scraper_id,
            roms,
            **reporting_kwargs
        )

    def discard_pending_standard_artwork(self, rom_ids=None):
        """Discard client-owned staging files before submission only."""
        import stat
        from pathlib import Path

        if self._standard_submission_started:
            self.logger.warning(
                "Standard artwork cleanup blocked after submission."
            )
            return 0

        selected = None if rom_ids is None else set(rom_ids)

        remaining = []
        removed = 0

        for item in self._pending_standard_artwork:
            if selected is not None and item["rom_id"] not in selected:
                remaining.append(item)
                continue

            try:
                if item["temporary_path"].lower().startswith("smb://"):
                    from akl.standard_smb_artwork import (
                        discard_smb_pending_artwork,
                    )

                    if discard_smb_pending_artwork(item):
                        removed += 1

                    continue

                temporary = Path(item["temporary_path"])

                if (
                    not temporary.is_absolute()
                    or not temporary.name.startswith(".akl-artwork-")
                    or temporary.name.startswith(".akl-artwork-backup-")
                    or temporary.suffix != ".tmp"
                ):
                    remaining.append(item)
                    continue

                try:
                    info = temporary.lstat()
                except FileNotFoundError:
                    continue

                if (
                    not stat.S_ISREG(info.st_mode)
                    or info.st_nlink != 1
                    or getattr(info, "st_file_attributes", 0)
                    & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
                ):
                    remaining.append(item)
                    continue

                temporary.unlink()
                removed += 1

            except Exception as exc:
                remaining.append(item)

                self.logger.warning(
                    "Standard artwork cleanup failed: %s",
                    type(exc).__name__,
                )

        self._pending_standard_artwork = remaining

        return removed

    def _begin_standard_processing(self):
        """Prepare a new client-owned standard scraping operation."""
        if self._standard_submission_started:
            self.logger.warning(
                "Previous standard submission is unresolved."
            )
            return False

        self.discard_pending_standard_artwork()

        if self._pending_standard_artwork:
            self.logger.warning(
                "Previous standard artwork cleanup is incomplete."
            )
            return False

        self._standard_completed_rom_ids.clear()

        if self.pdialog.isCanceled():
            return False

        return True

    def _standard_processing_enabled(self):
        return (
            self.scraper_settings.scrape_metadata_policy
            != constants.SCRAPE_ACTION_NONE
            or self.scraper_settings.scrape_assets_policy
            != constants.SCRAPE_ACTION_NONE
        )

    def _process_standard_rom(self, rom):
        """Process an independent ROM result and track completed work."""
        import copy

        rom_id = rom.get_id()
        completed = False

        try:
            if self.pdialog.isCanceled():
                return None

            result = copy.deepcopy(rom)

            self._process_ROM(result)

            if self.pdialog.isCanceled():
                return None

            if result.get_id() != rom_id:
                raise ValueError("Scraped ROM identity changed.")

            # Completion and modification are separate concepts.
            # Unchanged completed ROMs still participate in requested
            # NFO exports and source or collection completion.
            # The server independently determines actual changes.
            self._standard_completed_rom_ids.add(rom_id)

            completed = True
            return result

        finally:
            if not completed:
                self.discard_pending_standard_artwork({rom_id})

    def _submit_standard_results(self, post_data, post_function):
        """Submit once; retain recovery files on uncertain outcomes."""
        if self._standard_submission_started:
            self.logger.warning(
                "Repeated standard submission blocked."
            )
            return False

        post_data["pending_artwork"] = [
            dict(item)
            for item in self._pending_standard_artwork
        ]

        # Ownership may transfer as soon as the HTTP request starts.
        self._standard_submission_started = True

        try:
            stored = post_function(
                self.webservice_host,
                self.webservice_port,
                post_data,
            )

        except Exception:
            self.logger.exception(
                "Standard scraper submission could not be confirmed."
            )

            return False

        if stored is not True:
            self.logger.warning(
                "Standard scraper storage was not confirmed. "
                "Pending recovery files retained."
            )
            return False

        self._standard_submission_started = False

        self.discard_pending_standard_artwork()

        self._standard_completed_rom_ids.clear()

        return True

    def process_single_rom(self, rom_id: str) -> ROMObj:
        if not self._begin_standard_processing():
            return None

        if not self._standard_processing_enabled():
            return None

        completed = False
        progress_started = False

        try:
            if not isinstance(rom_id, str) or not rom_id.strip():
                raise ValueError("Invalid requested ROM ID.")

            rom = api.client_get_rom(
                self.webservice_host,
                self.webservice_port,
                rom_id,
            )

            if rom is None or rom.get_id() != rom_id:
                raise ValueError("Retrieved ROM identity mismatch.")

            if self.pdialog.isCanceled():
                return None

            self.pdialog.startProgress(
                "Scraping ROM {}...".format(rom.get_name() or rom.get_identifier())
            )

            progress_started = True

            self._cache_assets(rom.get_all_asset_paths())

            result = self._process_standard_rom(rom)

            if result is None:
                return None

            # Closing the progress dialog can capture a late
            # cancellation. Check it before returning the result.
            self.pdialog.endProgress()
            progress_started = False

            if self.pdialog.isCanceled():
                return None

            completed = True
            return result

        except Exception:
            self.logger.exception("Could not scrape requested ROM.")
            kodi.notify_warn("Could not scrape requested ROM.")
            return None

        finally:
            try:
                if progress_started:
                    self.pdialog.endProgress()
            finally:
                if not completed:
                    self.discard_pending_standard_artwork()
                    self._standard_completed_rom_ids.clear()


    def _process_ROM(self, rom: ROMObj):
        self.logger.debug(
            'ScrapeStrategy._process_ROM() Determining metadata and asset actions...'
        )

        if self.pdialog.isCanceled():
            return

        self._standard_artwork_identifier = rom.get_identifier()

        metadata_enabled = (
            self.scraper_settings.scrape_metadata_policy
            != constants.SCRAPE_ACTION_NONE
        )

        assets_enabled = (
            self.scraper_settings.scrape_assets_policy
            != constants.SCRAPE_ACTION_NONE
        )

        if metadata_enabled:
            self._process_ROM_metadata_begin(rom)

        if self.pdialog.isCanceled():
            return

        if assets_enabled:
            self._process_ROM_assets_begin(rom)

        if self.pdialog.isCanceled():
            return

        metadata_search = (
            metadata_enabled
            and self.metadata_action == ScrapeStrategy.ACTION_META_SCRAPER
        )

        artwork_search = (
            assets_enabled
            and any(
                action == ScrapeStrategy.ACTION_ASSET_SCRAPER
                for action in self.asset_action_list.values()
            )
        )

        metadata_search_ok = True

        if metadata_search or artwork_search:
            ROM_path = rom.get_scanned_data_element_as_file('file')

            if ROM_path:
                search_term = text.format_ROM_name_for_scraping(
                    ROM_path.getBaseNoExt()
                )
            else:
                search_term = rom.get_name()

            if self.scraper_settings.search_term_mode == constants.SCRAPE_MANUAL:
                self.pdialog.close()

                try:
                    search_term = kodi.dialog_keyboard(
                        'Search term', search_term
                    )
                finally:
                    self.pdialog.reopen()

                if search_term is None:
                    self.pdialog.cancel()
                    return

            if self.pdialog.isCanceled():
                return

            if metadata_search:
                metadata_status = kodi.new_status_dic('No error')

                self._get_candidate(
                    rom,
                    search_term,
                    self.meta_scraper_obj,
                    metadata_status
                )

                if self.pdialog.isCanceled():
                    return

                metadata_search_ok = (
                    metadata_status['status']
                    and self.meta_scraper_obj.candidate is not None
                )

            if artwork_search:
                if self.meta_and_asset_scraper_same and metadata_search:
                    self.logger.debug(
                        'Reusing metadata candidate for artwork.'
                    )

                    artwork_search_ok = metadata_search_ok
                else:
                    artwork_status = kodi.new_status_dic('No error')

                    self._get_candidate(
                        rom,
                        search_term,
                        self.asset_scraper_obj,
                        artwork_status
                    )

                    if self.pdialog.isCanceled():
                        return

                    artwork_search_ok = (
                        artwork_status['status']
                        and self.asset_scraper_obj.candidate is not None
                    )

                if not artwork_search_ok:
                    self.logger.debug(
                        'Artwork search failed. Preserving local fallback.'
                    )

                    self.asset_scraper_obj.set_candidate(
                        rom.get_identifier(),
                        rom.get_platform(),
                        None
                    )

        if self.pdialog.isCanceled():
            return

        if metadata_enabled:
            if not metadata_search or metadata_search_ok:
                self._process_ROM_metadata(rom)
            else:
                self.logger.debug(
                    'Metadata search failed. Preserving existing metadata.'
                )

        if self.pdialog.isCanceled():
            return

        if assets_enabled:
            self._process_ROM_assets(rom)

    # Called by the ROM scanner. Fills in the ROM metadata.
    #
    # @param ROM: [Rom] ROM object.
    def _process_ROM_metadata(self, rom: ROMObj):
        self.logger.debug('ScrapeStrategy::scanner_process_ROM_metadata() Processing metadata action...')
        if self.metadata_action == ScrapeStrategy.ACTION_META_NONE:
            return

        if self.metadata_action == ScrapeStrategy.ACTION_META_TITLE_ONLY:
            if self.pdialog_verbose:
                self.pdialog.updateMessage('Formatting ROM name...')
            ROM_path = rom.get_scanned_data_element_as_file('file')
            if ROM_path:
                rom.set_name(text.format_ROM_title(ROM_path.getBaseNoExt(), self.scraper_settings.clean_tags))

        elif self.metadata_action == ScrapeStrategy.ACTION_META_NFO_FILE:
            ROM_path = rom.get_scanned_data_element_as_file('file')
            if ROM_path:
                NFO_file = io.FileName(ROM_path.getPathNoExt() + '.nfo')
            else:
                NFO_file = io.FileName(rom.get_identifier() + '.nfo')

            if self.pdialog_verbose:
                self.pdialog.updateMessage('Loading NFO file {0}'.format(NFO_file.getPath()))
            rom.update_with_nfo_file(NFO_file)

        elif self.metadata_action == ScrapeStrategy.ACTION_META_SCRAPER:
            self._scrap_ROM_metadata(rom)
        else:
            raise ValueError('Invalid metadata_action value {0}'.format(self.metadata_action))

    # Called by the ROM scanner. Fills in the ROM assets.
    #
    # @param rom: [ROM] ROM data object. Mutable and edited by assignment.
    def _process_ROM_assets(self, rom: ROMObj):
        self.logger.debug('Processing asset actions...')

        if all(asset_action == ScrapeStrategy.ACTION_ASSET_NONE for asset_action in self.asset_action_list.values()):
            return

        # --- Process asset by asset actions ---
        # --- Asset scraping ---
        for asset_id in self.scraper_settings.asset_IDs_to_scrape:
            if self.pdialog.isCanceled():
                return
            asset_name = asset_id.capitalize()
            if self.asset_action_list[asset_id] == ScrapeStrategy.ACTION_ASSET_NONE:
                self.logger.debug(f'Skipping asset scraping for {asset_name}')
                continue
            elif not self.scraper_settings.overwrite_existing_assets and rom.has_asset(asset_id):
                self.logger.debug(f'Asset {asset_name} already exists. Skipping (no overwrite)')
                continue
            elif self.asset_action_list[asset_id] == ScrapeStrategy.ACTION_ASSET_LOCAL_ASSET:
                self.logger.debug(f'Using local asset for {asset_name}')
                local_asset = self.local_asset_list[asset_id]
                if local_asset:
                    rom.set_asset(asset_id, local_asset.getPath())
            elif self.asset_action_list[asset_id] == ScrapeStrategy.ACTION_ASSET_SCRAPER:
                asset_path = self._scrap_ROM_asset(asset_id, self.local_asset_list[asset_id], rom)
                if self.pdialog.isCanceled():
                    return
                if asset_path is None:
                    self.logger.debug(f'No asset scraped. Skipping {asset_name}')
                    continue
                rom.set_asset(asset_id, asset_path.getPath())
            else:
                raise ValueError(f'Asset ID {asset_id} unknown action {self.asset_action_list[asset_id]}')

        romdata = rom.get_data_dic()
        # --- Print some debug info ---
        self.logger.debug('Set Title     file "{}"'.format(romdata['assets'][constants.ASSET_TITLE_ID]))
        self.logger.debug('Set Snap      file "{}"'.format(romdata['assets'][constants.ASSET_SNAP_ID]))
        self.logger.debug('Set Boxfront  file "{}"'.format(romdata['assets'][constants.ASSET_BOXFRONT_ID]))
        self.logger.debug('Set Boxback   file "{}"'.format(romdata['assets'][constants.ASSET_BOXBACK_ID]))
        self.logger.debug('Set Cartridge file "{}"'.format(romdata['assets'][constants.ASSET_CARTRIDGE_ID]))
        self.logger.debug('Set Fanart    file "{}"'.format(romdata['assets'][constants.ASSET_FANART_ID]))
        self.logger.debug('Set Banner    file "{}"'.format(romdata['assets'][constants.ASSET_BANNER_ID]))
        self.logger.debug('Set Clearlogo file "{}"'.format(romdata['assets'][constants.ASSET_CLEARLOGO_ID]))
        self.logger.debug('Set Flyer     file "{}"'.format(romdata['assets'][constants.ASSET_FLYER_ID]))
        self.logger.debug('Set Map       file "{}"'.format(romdata['assets'][constants.ASSET_MAP_ID]))
        self.logger.debug('Set Manual    file "{}"'.format(romdata['assets'][constants.ASSET_MANUAL_ID]))
        self.logger.debug('Set Trailer   file "{}"'.format(romdata['assets'][constants.ASSET_TRAILER_ID]))

        return rom

    # Determine the actions to be carried out by process_ROM_metadata()
    def _process_ROM_metadata_begin(self, rom: ROMObj):
        self.logger.debug('Determining metadata actions...')

        if self.meta_scraper_obj is None:
            self.logger.debug('No metadata scraper set, disabling metadata scraping.')
            self.metadata_action = ScrapeStrategy.ACTION_META_NONE
            return

        # --- Determine metadata action ----------------------------------------------------------
        # --- Test if NFO file exists ---
        ROM_path = rom.get_scanned_data_element_as_file('file')
        if ROM_path:
            self.NFO_file = io.FileName(ROM_path.getPathNoExt() + '.nfo')
        else:
            self.NFO_file = io.FileName(rom.get_identifier() + '.nfo')

        NFO_file_found = True if self.NFO_file.exists() else False
        if NFO_file_found:
            self.logger.debug('NFO file found "{0}"'.format(self.NFO_file.getPath()))
        else:
            self.logger.debug('NFO file NOT found "{0}"'.format(self.NFO_file.getPath()))

        # Action depends configured metadata policy and wheter the NFO files was found or not.
        if self.scraper_settings.scrape_metadata_policy == constants.SCRAPE_POLICY_TITLE_ONLY:
            self.logger.debug('Metadata policy: Read NFO file OFF | Scraper OFF')
            self.logger.debug('Metadata policy: Only cleaning ROM name.')
            self.metadata_action = ScrapeStrategy.ACTION_META_TITLE_ONLY

        elif self.scraper_settings.scrape_metadata_policy == constants.SCRAPE_POLICY_LOCAL_ONLY:
            self.logger.debug('Metadata policy: Read NFO file ON | Scraper OFF')
            if NFO_file_found:
                self.logger.debug('Metadata policy: NFO file found.')
                self.metadata_action = ScrapeStrategy.ACTION_META_NFO_FILE
            else:
                self.logger.debug('Metadata policy: NFO file not found. Only cleaning ROM name')
                self.metadata_action = ScrapeStrategy.ACTION_META_TITLE_ONLY

        elif self.scraper_settings.scrape_metadata_policy == constants.SCRAPE_POLICY_LOCAL_AND_SCRAPE:
            self.logger.debug('Metadata policy: Read NFO file ON | Scraper ON')
            if NFO_file_found:
                self.logger.debug('Metadata policy: NFO file found. Scraper not used.')
                self.metadata_action = ScrapeStrategy.ACTION_META_NFO_FILE
            else:
                self.logger.debug('Metadata policy: NFO file not found. Using scraper.')
                self.metadata_action = ScrapeStrategy.ACTION_META_SCRAPER

        elif self.scraper_settings.scrape_metadata_policy == constants.SCRAPE_POLICY_SCRAPE_ONLY:
            self.logger.debug('Metadata policy: Read NFO file OFF | Scraper ON')
            self.logger.debug('Metadata policy: Using metadata scraper {}'.format(self.meta_scraper_obj.get_name()))
            self.metadata_action = ScrapeStrategy.ACTION_META_SCRAPER

        else:
            raise ValueError('Invalid scrape_metadata_policy value {0}'.format(self.scraper_settings.scrape_metadata_policy))

    # Determine the actions to be carried out by _process_ROM_assets()
    def _process_ROM_assets_begin(self, rom: ROMObj):
        self.logger.debug('Determining asset actions...')

        if self.asset_scraper_obj is None:
            self.logger.debug('No asset scraper set, disabling asset scraping.')
            self.asset_action_list = {asset_id: ScrapeStrategy.ACTION_ASSET_NONE for asset_id in self.scraper_settings.asset_IDs_to_scrape}
            return

        # --- Determine Asset action -------------------------------------------------------------
        # --- Search for local artwork/assets ---
        # Always look for local assets whatever the scanner settings. For unconfigured assets
        # local_asset_list will have the default database value empty string ''.
        self.local_asset_list = self._get_local_assets(rom, self.scraper_settings.asset_IDs_to_scrape)
        self.asset_action_list = {}

        # Print information to the log
        if self.scraper_settings.scrape_assets_policy == constants.SCRAPE_POLICY_LOCAL_ONLY:
            self.logger.debug('Asset policy: Local images ON | Scraper OFF')
        elif self.scraper_settings.scrape_assets_policy == constants.SCRAPE_POLICY_LOCAL_AND_SCRAPE:
            self.logger.debug('Asset policy: Local images ON | Scraper ON')
        elif self.scraper_settings.scrape_assets_policy == constants.SCRAPE_POLICY_SCRAPE_ONLY:
            self.logger.debug('Asset policy: Local images OFF | Scraper ON')
        else:
            raise ValueError('Invalid scrape_assets_policy value {0}'.format(self.scraper_settings.scrape_assets_policy))
        # Process asset by asset (only enabled ones)
        for asset_info_id in self.scraper_settings.asset_IDs_to_scrape:
            # Local artwork.
            if not self.scraper_settings.overwrite_existing_assets and rom.has_asset(asset_info_id):
                self.logger.debug(f'ROM has {asset_info_id} assigned. Overwrite existing disabled.')
                self.asset_action_list[asset_info_id] = ScrapeStrategy.ACTION_ASSET_NONE
            elif self.scraper_settings.scrape_assets_policy == constants.SCRAPE_POLICY_LOCAL_ONLY:
                if self.local_asset_list[asset_info_id]:
                    self.logger.debug(f'Local {asset_info_id} FOUND')
                else:
                    self.logger.debug(f'Local {asset_info_id} NOT found.')
                self.asset_action_list[asset_info_id] = ScrapeStrategy.ACTION_ASSET_LOCAL_ASSET
            # Local artwork + Scrapers.
            elif self.scraper_settings.scrape_assets_policy == constants.SCRAPE_POLICY_LOCAL_AND_SCRAPE:
                if self.local_asset_list[asset_info_id]:
                    self.logger.debug('Local {0} FOUND'.format(asset_info_id))
                    self.asset_action_list[asset_info_id] = ScrapeStrategy.ACTION_ASSET_LOCAL_ASSET
                elif self.asset_scraper_obj.supports_asset_ID(asset_info_id):
                    # Scrape only if scraper supports asset.
                    self.logger.debug('Local {0} NOT found. Scraping.'.format(asset_info_id))
                    self.asset_action_list[asset_info_id] = ScrapeStrategy.ACTION_ASSET_SCRAPER
                else:
                    self.logger.debug('Local {0} NOT found. No scraper support.'.format(asset_info_id))
                    self.asset_action_list[asset_info_id] = ScrapeStrategy.ACTION_ASSET_LOCAL_ASSET
            # Scrapers.
            elif self.scraper_settings.scrape_assets_policy == constants.SCRAPE_POLICY_SCRAPE_ONLY:
                # Scraper does not support asset but local asset found.
                if not self.asset_scraper_obj.supports_asset_ID(asset_info_id) and self.local_asset_list[asset_info_id]:
                    self.logger.debug('Scraper {} does not support {}. Using local asset.'.format(
                        self.asset_scraper_obj.get_name(), asset_info_id))
                    self.asset_action_list[asset_info_id] = ScrapeStrategy.ACTION_ASSET_LOCAL_ASSET
                # Scraper does not support asset and local asset not found.
                elif not self.asset_scraper_obj.supports_asset_ID(asset_info_id) and not self.local_asset_list[asset_info_id]:
                    self.logger.debug('Scraper {} does not support {}. Local asset not found.'.format(
                        self.asset_scraper_obj.get_name(), asset_info_id))
                    self.asset_action_list[asset_info_id] = ScrapeStrategy.ACTION_ASSET_LOCAL_ASSET
                # Scraper supports asset. Scrape wheter local asset is found or not.
                elif self.asset_scraper_obj.supports_asset_ID(asset_info_id):
                    self.logger.debug('Scraping {} with {}.'.format(asset_info_id, self.asset_scraper_obj.get_name()))
                    self.asset_action_list[asset_info_id] = ScrapeStrategy.ACTION_ASSET_SCRAPER
                else:
                    raise ValueError('Logical error')

    # Get a candidate game in the ROM scanner.
    # Returns nothing.
    def _get_candidate(self, rom: ROMObj, search_term: str, scraper_obj: Scraper, status_dic):
        # Never carry an active candidate from a previous ROM.
        rom_platform = rom.get_platform()
        rom_identifier = rom.get_identifier()

        scraper_obj.set_candidate(
            rom_identifier, rom_platform, None
        )

        def cancel_selection():
            scraper_obj.set_candidate(
                rom_identifier, rom_platform, None
            )
            status_dic['status'] = False
            status_dic['dialog'] = kodi.KODI_MESSAGE_CANCEL
            self.pdialog.cancel()

        if self.pdialog.isCanceled():
            cancel_selection()
            return

        if self.pdialog_verbose:
            scraper_text = 'Searching games with scraper {}...'.format(
                scraper_obj.get_name()
            )
            self.pdialog.updateMessage(scraper_text)

        self.logger.debug(
            'Searching games with scraper {} for platform {}'.format(
                scraper_obj.get_name(), rom_platform
            )
        )

        try:
            use_from_cache = scraper_obj.check_candidates_cache(
                rom_identifier, rom_platform
            )

            if self.pdialog.isCanceled():
                cancel_selection()
                return

            if use_from_cache:
                self.logger.debug(
                    'ROM "{}" in candidates cache.'.format(
                        rom_identifier
                    )
                )

                scraper_obj.set_candidate_from_cache(
                    rom_identifier, rom_platform
                )

                scraper_obj.candidate = scraper_obj.prepare_cached_candidate(
                    scraper_obj.candidate, rom
                )

                if self.pdialog.isCanceled():
                    cancel_selection()

                return

            self.logger.debug(
                'ROM "{}" NOT in candidates cache.'.format(
                    rom_identifier
                )
            )

            # Clear previous data for this ROM before a fresh search.
            scraper_obj.clear_cache(
                rom_identifier, rom_platform
            )

            if self.pdialog.isCanceled():
                cancel_selection()
                return

            candidates = scraper_obj.get_candidates(
                search_term, rom, rom_platform, status_dic
            )

            if self.pdialog.isCanceled():
                cancel_selection()
                return

            # Never cache a response carrying a failed status.
            if not status_dic['status']:
                scraper_obj.set_candidate(
                    rom_identifier, rom_platform, None
                )

                if status_dic['dialog'] == kodi.KODI_MESSAGE_CANCEL:
                    cancel_selection()
                    return

                self.pdialog.close()

                try:
                    yesno_msg = f"{status_dic['msg']}\nStop scraping?"
                    stop_scraping = kodi.dialog_yesno_timer(
                        yesno_msg, 60000
                    )
                finally:
                    self.pdialog.reopen()

                if stop_scraping or self.pdialog.isCanceled():
                    cancel_selection()

                # Preserve failure status for the caller.
                return

            # None means unavailable or failed search.
            # It must never become a negative cache entry.
            if candidates is None:
                self.logger.debug(
                    'Error getting the candidate (None).'
                )
                scraper_obj.set_candidate(
                    rom_identifier, rom_platform, None
                )
                return

            # An empty list from a successful search is a
            # legitimate negative cache entry.
            if not candidates:
                self.logger.debug(
                    'Found no candidates after searching.'
                )
                scraper_obj.set_candidate(
                    rom_identifier, rom_platform, dict()
                )
                return

            self.logger.debug(
                'Scraper {} found {} candidate/s'.format(
                    scraper_obj.get_name(), len(candidates)
                )
            )

            if self.scraper_settings.game_selection_mode == constants.SCRAPE_MANUAL:
                if len(candidates) == 1:
                    select_candidate_idx = 0
                else:
                    self.pdialog.close()

                    try:
                        game_name_list = [
                            candidate['display_name']
                            for candidate in candidates
                        ]

                        select_candidate_idx = kodi.ListDialog().select(
                            title='Select game for ROM {}'.format(
                                rom_identifier
                            ),
                            options_list=game_name_list
                        )
                    finally:
                        self.pdialog.reopen()

                    if (
                        select_candidate_idx is None
                        or (
                            type(select_candidate_idx) is int
                            and select_candidate_idx < 0
                        )
                    ):
                        cancel_selection()
                        return

                    if (
                        type(select_candidate_idx) is not int
                        or select_candidate_idx >= len(candidates)
                    ):
                        self.logger.warning(
                            'Invalid game selection index: %r',
                            select_candidate_idx
                        )

                        status_dic['status'] = False
                        status_dic['msg'] = 'Invalid game selection'

                        scraper_obj.set_candidate(
                            rom_identifier, rom_platform, None
                        )

                        return

            elif self.scraper_settings.game_selection_mode == constants.SCRAPE_AUTOMATIC:
                select_candidate_idx = 0

            else:
                raise ValueError(
                    'Invalid game_selection_mode {}'.format(
                        self.scraper_settings.game_selection_mode
                    )
                )

            if self.pdialog.isCanceled():
                cancel_selection()
                return

            candidate = candidates[select_candidate_idx]

            scraper_obj.set_candidate(
                rom_identifier, rom_platform, candidate
            )

        except Exception:
            # Cache access, provider calls and selection errors
            # must not leave a previous candidate active.
            scraper_obj.set_candidate(
                rom_identifier, rom_platform, None
            )
            raise

    # Scraps ROM metadata in the ROM scanner.
    def _scrap_ROM_metadata(self, rom: ROMObj):
        self.logger.debug(
            'ScrapeStrategy._scrap_ROM_metadata() Scraping metadata...'
        )

        if self.pdialog.isCanceled():
            return

        if self.pdialog_verbose:
            scraper_text = 'Scraping metadata with {}...'.format(
                self.meta_scraper_obj.get_name()
            )
            self.pdialog.updateMessage(scraper_text)

        if self.meta_scraper_obj.candidate is None:
            self.logger.debug(
                'Metadata candidate unavailable. Preserving existing metadata.'
            )
            return

        if not self.meta_scraper_obj.candidate:
            self.logger.debug(
                'No candidates found. Cleaning ROM name only.'
            )

            ROM_file = rom.get_scanned_data_element_as_file('file')

            if ROM_file and not self.pdialog.isCanceled():
                rom.set_name(
                    text.format_ROM_title(
                        ROM_file.getBaseNoExt(),
                        self.scraper_settings.clean_tags
                    )
                )

            return

        if self.pdialog.isCanceled():
            return

        status_dic = kodi.new_status_dic('No error')
        game_data = self.meta_scraper_obj.get_metadata(status_dic)

        if self.pdialog.isCanceled():
            return

        if not status_dic['status']:
            if status_dic['dialog'] == kodi.KODI_MESSAGE_CANCEL:
                self.pdialog.cancel()
                return

            self.pdialog.close()

            try:
                yesno_msg = f"{status_dic['msg']}\nStop scraping?"
                stop_scraping = kodi.dialog_yesno_timer(
                    yesno_msg, 60000
                )
            finally:
                self.pdialog.reopen()

            if stop_scraping or self.pdialog.isCanceled():
                self.pdialog.cancel()

            return

        if self.pdialog.isCanceled():
            return

        scraper_applied = self._apply_candidate_on_metadata(
            game_data, rom
        )

        self.logger.debug(f"Scraper applied? {scraper_applied}")

    #
    # Returns a valid filename of the downloaded scrapped image, filename of local image
    # or empty string if scraper finds nothing or download failed.
    #
    # @param asset_info_id [str]
    # @param local_asset_path: [FileName]
    # @param rom: [Rom object]
    # @return: [str] Filename string with the asset path.
    def _scrap_ROM_asset(self, asset_info_id: str, local_asset_path: io.FileName, rom: ROMObj):
        if self.pdialog.isCanceled():
            return None

        from akl.standard_artwork import stage_standard_artwork
        from akl.standard_media import (
            normalize_standard_extension,
            standard_asset_extension_supported,
            validate_standard_media_url,
        )

        def handle_provider_failure(status):
            if (
                self.pdialog.isCanceled()
                or status['dialog'] == kodi.KODI_MESSAGE_CANCEL
            ):
                self.pdialog.cancel()
                return

            self.pdialog.close()
            try:
                stop = kodi.dialog_yesno_timer(
                    f"{status['msg']}\nStop scraping?",
                    60000
                )
            finally:
                self.pdialog.reopen()

            if stop or self.pdialog.isCanceled():
                self.pdialog.cancel()

        # --- Cached frequent used things ---
        asset_dir_FN = rom.get_asset_path(asset_info_id)
        if not asset_dir_FN:
            self.logger.warning(f'ROM is missing asset dir for asset#{asset_info_id}')
            return None

        identifier = (
            getattr(self, "_standard_artwork_identifier", None)
            or rom.get_identifier()
        )

        filename = text.str_to_filename_str(identifier)

        if (
            not filename
            or filename in (".", "..")
            or "/" in filename
            or chr(92) in filename
            or ":" in filename
        ):
            self.logger.warning("Invalid standard artwork filename.")
            return None

        asset_path_noext_FN = asset_dir_FN + filename
        asset_name = asset_info_id.capitalize()

        t = 'Scraping {} with scraper {} ------------------------------'
        self.logger.debug(t.format(asset_info_id, self.asset_scraper_obj.get_name()))
        status_dic = kodi.new_status_dic('No error')

        # By default always use local image if found in case scraper fails.
        ret_asset_path = local_asset_path
        self.logger.debug(f'Preparing local path for {asset_info_id} asset')

        # --- If no candidates available just clean the ROM Title and return ---
        if self.asset_scraper_obj.candidate is None:
            self.logger.debug('Asset candidate is None (previous error). Doing nothing.')
            return ret_asset_path
        if not self.asset_scraper_obj.candidate:
            self.logger.debug('Asset candidate is empty (no candidates found). Doing nothing.')
            return ret_asset_path

        # --- If scraper does not support particular asset return inmediately ---
        if not self.asset_scraper_obj.supports_asset_ID(asset_info_id):
            self.logger.debug('Scraper {} does not support asset {}.'.format(
                self.asset_scraper_obj.get_name(), asset_info_id))
            return ret_asset_path

        # --- Update scanner progress dialog ---
        if self.pdialog_verbose:
            scraper_text = 'Getting {} images from {}...'.format(
                asset_info_id, self.asset_scraper_obj.get_name())
            self.pdialog.updateMessage(scraper_text)

        # --- Grab list of images/assets for the selected candidate ---
        assetdata_list = self.asset_scraper_obj.get_assets(asset_info_id, status_dic)
        if self.pdialog.isCanceled():
            return None

        if not status_dic['status']:
            handle_provider_failure(status_dic)
            return None
        if assetdata_list is None or not assetdata_list:
            # If scraper returns no images return current local asset.
            self.logger.debug('{} {} found no images.'.format(self.asset_scraper_obj.get_name(), asset_info_id))
            return ret_asset_path
        # self.logger.debug('{} scraper returned {} images.'.format(asset_name, len(assetdata_list)))

        # Keep provider-owned and cached candidate lists unchanged.
        assetdata_list = list(assetdata_list)

        # --- Semi-automatic scraping (user choses an image from a list) ---
        if self.scraper_settings.asset_selection_mode == constants.SCRAPE_MANUAL:
            # If there is a local image add it to the list and show it to the user
            local_asset_in_list_flag = False
            if local_asset_path:
                local_asset = {
                    'asset_ID': asset_info_id,
                    'display_name': 'Current local image',
                    'url_thumb': local_asset_path.getPath(),
                }
                assetdata_list.insert(0, local_asset)
                local_asset_in_list_flag = True

            # Convert list returned by scraper into a list the select window uses.
            ListItem_list = []
            for item in assetdata_list:
                listitem_obj = xbmcgui.ListItem(label=item['display_name'], label2=item['url_thumb'])
                listitem_obj.setArt({'icon': item['url_thumb']})
                ListItem_list.append(listitem_obj)
            # ListItem_list has 1 or more elements at this point.
            # If assetdata_list has only 1 element do not show select dialog. Note that the
            # length of assetdata_list is 1 only if scraper returned 1 image and a local image
            # does not exist. If the scraper returned no images this point is never reached.
            if len(ListItem_list) == 1:
                image_selected_index = 0
            else:
                self.pdialog.close()
                try:
                    image_selected_index = xbmcgui.Dialog().select(
                        'Select {0} asset'.format(asset_name),
                        list=ListItem_list,
                        useDetails=True
                    )
                finally:
                    self.pdialog.reopen()

                if self.pdialog.isCanceled():
                    return None

                if (
                    image_selected_index is None
                    or (
                        type(image_selected_index) is int
                        and image_selected_index < 0
                    )
                ):
                    self.pdialog.cancel()
                    return None

                if (
                    type(image_selected_index) is not int
                    or image_selected_index >= len(assetdata_list)
                ):
                    self.logger.warning(
                        'Invalid artwork selection index.'
                    )
                    return None
            # User chose to keep current asset.
            if local_asset_in_list_flag and image_selected_index == 0:
                self.logger.debug('User chose local asset. Returning.')
                return ret_asset_path
        # --- Automatic scraping. Pick first image. ---
        elif self.scraper_settings.asset_selection_mode == constants.SCRAPE_AUTOMATIC:
            image_selected_index = 0
        else:
            raise constants.AddonError('Invalid asset_selection_mode {0}'.format(self.scraper_settings.asset_selection_mode))

        # --- Download scraped image --------------------------------------------------------------
        if self.pdialog.isCanceled():
            return None

        selected_asset = assetdata_list[image_selected_index]

        # --- Resolve asset URL ---
        self.logger.debug('Resolving asset URL...')
        if self.pdialog_verbose:
            scraper_text = 'Scraping {0} with {1} (Resolving URL...)'.format(
                asset_info_id, self.asset_scraper_obj.get_name())
            self.pdialog.updateMessage(scraper_text)
        image_url, image_url_log = self.asset_scraper_obj.resolve_asset_URL(
            selected_asset, status_dic)
        if self.pdialog.isCanceled():
            return None

        if not status_dic['status']:
            handle_provider_failure(status_dic)
            return None
        if image_url is None or not image_url:
            self.logger.debug('Error resolving URL')
            return ret_asset_path
        # Some providers return literal spaces in HTTP media URLs.
        # Preserve existing percent escapes and query parameters.
        if isinstance(image_url, str) and image_url.lower().startswith(
            ("http://", "https://")
        ):
            image_url = image_url.replace(" ", "%20")

        self.logger.debug('Resolved {} asset URL'.format(asset_info_id))

        # --- Resolve URL extension ---
        self.logger.debug('Resolving asset URL extension...')
        if self.pdialog.isCanceled():
            return None

        provider = self.asset_scraper_obj
        try:
            image_ext = self.asset_scraper_obj.resolve_asset_URL_extension(
                selected_asset, image_url, status_dic)
            if self.pdialog.isCanceled():
                return None

            if not status_dic['status']:
                handle_provider_failure(status_dic)
                return None
            if image_ext is None or not image_ext:
                self.logger.debug('Error resolving URL')
                return ret_asset_path
            self.logger.debug(f'Resolved URL extension "{image_ext}"')

            if self.pdialog.isCanceled():
                return None

            try:
                image_ext = normalize_standard_extension(image_ext)

                if not standard_asset_extension_supported(
                    asset_info_id, image_ext
                ):
                    self.logger.warning(
                        "Unsupported standard artwork format: %s",
                        image_ext,
                    )
                    return None

                if image_ext == "url":
                    validate_standard_media_url(
                        image_url, allow_plugin=True
                    )

                    if self.pdialog.isCanceled():
                        return None

                    return io.Url(image_url)

                validate_standard_media_url(image_url)

                if self.pdialog_verbose:
                    self.pdialog.updateMessage(
                        "Downloading {} from {}...".format(
                            asset_info_id,
                            self.asset_scraper_obj.get_name(),
                        )
                    )

                if self.pdialog.isCanceled():
                    return None

                destination = asset_path_noext_FN.append(
                    "." + image_ext
                )

                provider = self.asset_scraper_obj

                def download(url, temporary_path):
                    temporary_FN = io.FileName(temporary_path)

                    # Prefer the staged provider implementation. Preserve
                    # legacy custom download implementations when the
                    # provider has not supplied its own staged override.
                    provider_type = type(provider)

                    staged_method = getattr(
                        provider_type, "download_image_staged", None
                    )

                    legacy_method = getattr(
                        provider_type, "download_image", None
                    )

                    if (
                        staged_method is None
                        or (
                            staged_method is Scraper.download_image_staged
                            and legacy_method is not Scraper.download_image
                        )
                    ):
                        result = provider.download_image(
                            url, temporary_FN
                        )
                    else:
                        result = provider.download_image_staged(
                            url, temporary_FN
                        )

                    if hasattr(result, "getPathTranslated"):
                        return result.getPathTranslated()

                    return result

                pending = stage_standard_artwork(
                    rom.get_id(),
                    asset_info_id,
                    rom.get_asset(asset_info_id) or "",
                    destination.getPath(),
                    destination.getPathTranslated(),
                    image_url,
                    download,
                    self.pdialog.isCanceled,
                    overwrite_existing=(
                        self.scraper_settings.overwrite_existing_assets
                    ),
                )

                if pending is None:
                    return None

                self._pending_standard_artwork.append(pending)

                self.logger.info(
                    "STANDARD_ARTWORK: Staged %s for ROM %s",
                    asset_info_id,
                    rom.get_id(),
                )

                # Return the intended reference, not the temporary path.
                # The server transaction owns publication.
                return destination

            except Exception as exc:
                self.logger.warning(
                    "Standard artwork staging failed for %s (%s)",
                    asset_info_id,
                    type(exc).__name__,
                )

                status_dic["status"] = False
                status_dic["msg"] = (
                    "Cannot stage {} artwork.".format(asset_name)
                )

                handle_provider_failure(status_dic)
                return None
        finally:
            discard = getattr(provider, "discard_prepared_bulk_artwork", None)
            if callable(discard):
                discard()


    # This function to be used in AKL 0.10.x series.
    #
    # @param gamedata: Dictionary with game data.
    # @param rom: ROM object to apply metadata.
    # @return: True if metadata is valid an applied, False otherwise.
    def _apply_candidate_on_metadata(self, gamedata: dict, rom: ROMObj):
        if not gamedata:
            return False

        # --- Put metadata into ROM/Launcher object ---
        rom_file = rom.get_scanned_data_element_as_file('file')
        if self.scraper_settings.ignore_scrap_title:
            if rom_file:
                rom_name = text.format_ROM_title(rom_file.getBaseNoExt(), self.scraper_settings.clean_tags)
                rom.set_name(rom_name)
                self.logger.debug("User wants to ignore scraper name. Setting name to '{0}'".format(rom_name))
            else:
                self.logger.debug(
                    "Ignoring scraper name for fileless ROM. "
                    "Preserving existing name '{0}'".format(rom.get_name())
                )
        else:
            rom_name = gamedata['title']
            rom.set_name(rom_name)
            self.logger.debug("User wants scrapped name. Setting name to '{0}'".format(rom_name))

        rom.set_releaseyear(gamedata['year'])
        rom.set_genre(gamedata['genre'])
        rom.set_developer(gamedata['developer'])

        # Missing or invalid provider ratings must not erase
        # an existing numerical rating.
        rating = gamedata.get('rating')
        if type(rating) is str:
            if rating.isascii() and rating.isdecimal():
                try:
                    rating = int(rating)
                except ValueError:
                    rating = None
            else:
                rating = None

        if type(rating) is int and 1 <= rating <= 10:
            rom.set_rating(rating)

        rom.set_number_of_players(gamedata['nplayers'])
        rom.set_number_of_players_online(gamedata['nplayers_online'])
        rom.set_esrb_rating(gamedata['esrb'])
        rom.set_pegi_rating(gamedata['pegi'])
        rom.set_plot(gamedata['plot'])
        rom.set_tags(gamedata['tags'])

        return True

    #
    # Search for local assets and place found files into a list.
    # Returned list all has assets as defined in ROM_ASSET_LIST.
    #
    # ROM         -> Rom object
    # asset_infos -> list of assets to request
    #
    def _get_local_assets(self, rom: ROMObj, asset_info_ids: list):
        self.logger.debug('_get_local_assets() Searching for ROM local assets...')
        rom_identifier = text.str_to_filename_str(rom.get_identifier())
        local_assets = {}
        for asset_info_id in asset_info_ids:

            asset_exts = constants.IMAGE_EXTENSION_LIST
            if asset_info_id == constants.ASSET_MANUAL_ID:
                asset_exts = constants.MANUAL_EXTENSION_LIST
            if asset_info_id == constants.ASSET_TRAILER_ID:
                asset_exts = constants.TRAILER_EXTENSION_LIST
            search_exts = io.get_filesearch_extension_list(asset_exts)

            asset_path = rom.get_asset_path(asset_info_id)
            if asset_path is None:
                local_assets[asset_info_id] = None
                self.logger.warning('Asset Path not defined for ROM {0} asset {1:<9}'.format(rom_identifier, asset_info_id))
            else:
                local_asset = io.misc_search_file_cache(asset_path, rom_identifier, search_exts)
                if local_asset:
                    local_assets[asset_info_id] = local_asset
                    self.logger.debug('Found    {0:<9} "{1}"'.format(asset_info_id, local_asset))
                else:
                    local_assets[asset_info_id] = None
                    self.logger.debug('Missing  {0:<9}'.format(asset_info_id))

        return local_assets

    def _cache_assets(self, paths: typing.List[io.FileName]):
        duplicates = []
        for path in paths:
            if path is None:
                continue

            path_str = path.getPath()
            if path_str in duplicates or path_str == '':
                continue

            self.logger.debug('Caching directory "{}"'.format(path_str))
            io.misc_add_file_cache(path)
            duplicates.append(path_str)

    def store_scraped_rom(self, scraper_id: str, rom_id: str, rom: ROMObj):
        if self._standard_submission_started:
            return False

        if rom is None:
            self.discard_pending_standard_artwork()
            self._standard_completed_rom_ids.clear()
            return False

        try:
            if (
                rom.get_id() != rom_id
                or self._standard_completed_rom_ids != {rom_id}
            ):
                raise ValueError("Invalid completed single-ROM result.")

            if any(
                item["rom_id"] != rom_id
                for item in self._pending_standard_artwork
            ):
                raise ValueError("Unrelated pending artwork.")

            post_data = {
                "rom_id": rom_id,
                "akl_addon_id": scraper_id,
                "rom": rom.get_data_dic(),
                "applied_settings":
                    self.scraper_settings.get_data_dic(),
            }

        except Exception:
            self.logger.exception(
                "Invalid standard single-ROM submission."
            )

            self.discard_pending_standard_artwork()
            self._standard_completed_rom_ids.clear()
            return False

        stored = self._submit_standard_results(
            post_data,
            api.client_post_scraped_rom,
        )

        if not stored:
            kodi.notify_error("Failed to store scraped ROM")

        return stored


    def store_scraped_roms(self, scraper_id: str, entity_type: int, entity_id: str, scraped_roms: typing.List[ROMObj]):
        if self._standard_submission_started:
            return False

        if not scraped_roms:
            self.discard_pending_standard_artwork()
            self._standard_completed_rom_ids.clear()
            return False

        try:
            if not isinstance(scraped_roms, list):
                raise ValueError("Invalid standard result inventory.")

            if entity_type not in (
                constants.OBJ_SOURCE,
                constants.OBJ_ROMCOLLECTION,
            ):
                raise ValueError("Invalid standard scraper entity.")

            rom_ids = [rom.get_id() for rom in scraped_roms]

            if (
                len(set(rom_ids)) != len(rom_ids)
                or set(rom_ids) != self._standard_completed_rom_ids
            ):
                raise ValueError("Invalid completed ROM inventory.")

            if any(
                item["rom_id"] not in self._standard_completed_rom_ids
                for item in self._pending_standard_artwork
            ):
                raise ValueError("Unrelated pending artwork.")

            post_data = {
                "entity_type": int(entity_type),
                "entity_id": entity_id,
                "akl_addon_id": scraper_id,
                "roms": [
                    rom.get_data_dic()
                    for rom in scraped_roms
                ],
                "applied_settings":
                    self.scraper_settings.get_data_dic(),
            }

        except Exception:
            self.logger.exception(
                "Invalid standard collection submission."
            )

            self.discard_pending_standard_artwork()
            self._standard_completed_rom_ids.clear()
            return False

        stored = self._submit_standard_results(
            post_data,
            api.client_post_scraped_roms,
        )

        if not stored:
            kodi.notify_error("Failed to store scraped ROMs")

        return stored


    def store_scraped_system(
            self,
            scraper_id: str,
            romcollection_id: str,
            system: api.MetaDataObj,
            system_operation_id: str = None):

        if system is None:
            self.logger.warning(
                'Skipping store action. No system data provided.'
            )
            return

        post_data = {
            'romcollection_id': romcollection_id,
            'akl_addon_id': scraper_id,
            'system': system.get_data_dic(),
            'applied_settings': self.scraper_settings.get_data_dic()
        }

        if system_operation_id is not None:
            post_data['system_operation_id'] = system_operation_id

        is_stored = api.client_post_scraped_system(
            self.webservice_host,
            self.webservice_port,
            post_data
        )

        if not is_stored:
            kodi.notify_error('Failed to store scraped system')

        return is_stored

    def _translate(self, key):
        if key == constants.SCRAPE_ACTION_NONE:
            return 'No action'
        if key == constants.SCRAPE_POLICY_TITLE_ONLY:
            return 'Use title only'
        if key == constants.SCRAPE_POLICY_LOCAL_ONLY:
            return 'Use local files only'
        if key == constants.SCRAPE_POLICY_LOCAL_AND_SCRAPE:
            return 'Local / Scrape'
        if key == constants.SCRAPE_POLICY_SCRAPE_ONLY:
            return 'Scrape only'
        if key == constants.SCRAPE_MANUAL:
            return 'Manual selection'
        if key == constants.SCRAPE_AUTOMATIC:
            return 'Automatic selection'
        return key


#
# Abstract base class for all scrapers (offline or online, metadata or asset).
# The scrapers are Launcher and ROM agnostic. All the required Launcher/ROM properties are
# stored in the strategy object.
#
class Scraper(object):
    __metaclass__ = abc.ABCMeta

    # --- Class variables ------------------------------------------------------------------------
    # When then number of network error/exceptions is bigger than this threshold the scraper
    # is deactivated. This is useful in the ROM Scanner to not flood the user with error
    # messages in case something is wrong (for example, the internet connection is broken or
    # the number of API calls is exceeded).
    EXCEPTION_COUNTER_THRESHOLD = 5

    # Maximum amount of retries of certain requests
    RETRY_THRESHOLD = 4

    # Disk cache types. These string will be part of the cache file names.
    CACHE_CANDIDATES = 'candidates'
    CACHE_METADATA = 'metadata'
    CACHE_ASSETS = 'assets'
    CACHE_INTERNAL = 'internal'
    CACHE_LIST = [
        CACHE_CANDIDATES, CACHE_METADATA, CACHE_ASSETS, CACHE_INTERNAL,
    ]
    GLOBAL_CACHE_LIST = []

    JSON_indent = 1
    JSON_separators = (',', ':')

    # --- Constructor ----------------------------------------------------------------------------
    # @param cache_dir: [io.FileName] Path to scraper cache dir.
    def __init__(self, cache_dir: io.FileName):
        self.logger = logging.getLogger(__name__)
        self.verbose_flag = False
        self.dump_file_flag = False  # Dump DEBUG files only if this is true.
        self.dump_dir = None  # Directory to dump DEBUG files.
        self.debug_checksums_flag = False
        # Record the number of network error/exceptions. If this number is bigger than a
        # threshold disable the scraper.
        self.exception_counter = 0
        # If this is True the scraper is internally disabled. A disabled scraper alwats returns
        # empty data like the NULL scraper.
        self.scraper_disabled = False
        # Directory to store on-disk scraper caches.
        self.scraper_cache_dir = cache_dir
        if not self.scraper_cache_dir:
            self.scraper_cache_dir = kodi.getAddonDir().pjoin('cache', isdir=True)

        if isinstance(self.scraper_cache_dir, str):
            self.scraper_cache_dir = io.FileName(self.scraper_cache_dir, isdir=True)

        if not self.scraper_cache_dir.exists():
            self.scraper_cache_dir.makedirs()

        self.logger.info(f'Scraper cache dir set to: {self.scraper_cache_dir.getPath()}')
        self.last_http_call = datetime.now()

        # --- Disk caches ---
        # Independent cache state for each gaming platform.
        self._platform_disk_caches = {}
        self._active_cache_platform = None
        self._disk_cache_write_blocked = set()
        self.disk_caches = {}
        self.disk_caches_loaded = {}
        self.disk_caches_dirty = {}
        for cache_name in Scraper.CACHE_LIST:
            self.disk_caches[cache_name] = {}
            self.disk_caches_loaded[cache_name] = False
            self.disk_caches_dirty[cache_name] = False
        # Candidate game is set with functions set_candidate_from_cache() or set_candidate()
        # and used by functions get_metadata() and get_assets()
        self.candidate = None

        # --- Global disk caches ---
        self.global_disk_caches = {}
        self.global_disk_caches_loaded = {}
        self.global_disk_caches_dirty = {}
        for cache_name in Scraper.GLOBAL_CACHE_LIST:
            self.global_disk_caches[cache_name] = {}
            self.global_disk_caches_loaded[cache_name] = False
            self.global_disk_caches_dirty[cache_name] = False

    # --- Methods --------------------------------------------------------------------------------
    # Scraper is much more verbose (even more than AKL Debug level).
    def set_verbose_mode(self, verbose_flag):
        self.logger.debug('Scraper.set_verbose_mode() verbose_flag {0}'.format(verbose_flag))
        self.verbose_flag = verbose_flag

    # Dump scraper data into files for debugging. Used in the development scripts.
    def set_debug_file_dump(self, dump_file_flag, dump_dir):
        self.logger.debug('Scraper.set_debug_file_dump() dump_file_flag {0}'.format(dump_file_flag))
        self.logger.debug('Scraper.set_debug_file_dump() dump_dir {0}'.format(dump_dir))
        self.dump_file_flag = dump_file_flag
        self.dump_dir = dump_dir

    # ScreenScraper needs the checksum of the file scraped. This function sets the checksums
    # externally for debugging purposes, for example when debugging the scraper with
    # fake filenames.
    def set_debug_checksums(self, debug_checksums, crc_str='', md5_str='', sha1_str='', size=0):
        self.logger.debug('Scraper.set_debug_checksums() debug_checksums {0}'.format(debug_checksums))
        self.debug_checksums_flag = debug_checksums
        self.debug_crc = crc_str
        self.debug_md5 = md5_str
        self.debug_sha1 = sha1_str
        self.debug_size = size

    # Dump dictionary as JSON file for debugging purposes.
    # This function is used internally by the scrapers if the flag self.dump_file_flag is True.
    def _dump_json_debug(self, file_name, data_dic):
        if not self.dump_file_flag:
            return
        file_path = os.path.join(self.dump_dir, file_name)
        if constants.SCRAPER_CACHE_HUMAN_JSON:
            json_str = json.dumps(data_dic, indent=4, separators=(', ', ' : '))
        else:
            json_str = json.dumps(data_dic)
        io.FileName(file_path).writeAll(json_str)

    def _dump_file_debug(self, file_name, page_data):
        if not self.dump_file_flag:
            return
        file_path = os.path.join(self.dump_dir, file_name)
        io.FileName(file_path).writeAll(page_data)

    @abc.abstractmethod
    def get_name(self):
        pass

    @abc.abstractmethod
    def get_filename(self):
        pass

    @abc.abstractmethod
    def supports_disk_cache(self):
        pass

    @abc.abstractmethod
    def supports_search_string(self):
        pass

    @abc.abstractmethod
    def supports_metadata_ID(self, metadata_ID):
        pass

    @abc.abstractmethod
    def supports_metadata(self):
        pass

    @abc.abstractmethod
    def supports_asset_ID(self, asset_ID):
        pass

    @abc.abstractmethod
    def supports_assets(self):
        pass

    # Check if the scraper is ready to work. For example, check if required API keys are
    # configured, etc. If there is some fatal errors then deactivate the scraper.
    #
    # @return: [dic] kodi_new_status_dic() status dictionary.
    @abc.abstractmethod
    def check_before_scraping(self, status_dic):
        pass

    # The *_candidates_cache_*() functions use the low level cache functions which are internal
    # to the Scraper object. The functions next are public, however.

    # Returns True if candidate is in disk cache, False otherwise.
    # Lazy loads candidate cache from disk.
    def check_candidates_cache(self, rom_identifier: str, platform):
        self.cache_key = rom_identifier
        self.platform = platform

        return self._check_disk_cache(Scraper.CACHE_CANDIDATES, self.cache_key)

    # Not necesary to lazy load the cache because before calling this function
    # check_candidates_cache() must be called.
    def retrieve_from_candidates_cache(self, rom_identifier: str, platform):
        self.cache_key = rom_identifier
        self.platform = platform

        return self._retrieve_from_disk_cache(Scraper.CACHE_CANDIDATES, self.cache_key)

    def set_candidate_from_cache(self, rom_identifier: str, platform):
        self.cache_key = rom_identifier
        self.platform = platform
        self.candidate = self._retrieve_from_disk_cache(Scraper.CACHE_CANDIDATES, self.cache_key)

    def prepare_cached_candidate(self, candidate, rom):
        """Prepare a selected cached candidate for the current ROM."""
        return candidate

    def set_candidate(self, rom_identifier: str, platform, candidate: dict):
        self.cache_key = rom_identifier
        self.platform = platform
        self.candidate = candidate
        self.logger.debug('Scrape.set_candidate() Setting "{}" "{}"'.format(self.cache_key, platform))
        # Do not introduce None candidates in the cache so the game will be rescraped later.
        # Keep the None candidate in the object internal variables so later calls to
        # get_metadata() and get_assets() will know an error happened.
        if candidate is None:
            return
        self._update_disk_cache(Scraper.CACHE_CANDIDATES, self.cache_key, candidate)
        self.logger.debug('Scrape.set_candidate() Added "{}" to cache'.format(self.cache_key))

    # When the user decides to rescrape an item that was in the cache make sure all
    # the caches are purged.
    def clear_cache(self, rom_identifier: str, platform):
        self.candidate = None
        self.cache_key = rom_identifier
        self.platform = platform
        self.logger.debug('Scraper.clear_cache() Clearing caches "{}" "{}"'.format(
            self.cache_key, platform))
        for cache_type in Scraper.CACHE_LIST:
            if self._check_disk_cache(cache_type, self.cache_key):
                self._delete_from_disk_cache(cache_type, self.cache_key)

    # Only write to disk non-empty caches.
    # Only write to disk dirty caches. If cache has not been modified then do not write it.
    def _write_disk_cache_atomic(self, json_file_path, json_data):
        """Publish a complete UTF-8 cache file using atomic replacement."""
        import tempfile

        target = io.FileName(json_file_path).path_tr

        if not os.path.isabs(target):
            raise OSError("Cache path is not a translated filesystem path")

        directory = os.path.dirname(target)
        temporary_path = None

        try:
            with tempfile.NamedTemporaryFile(
                mode='w',
                encoding='utf-8',
                newline='',
                prefix='.akl-cache-',
                suffix='.tmp',
                dir=directory,
                delete=False
            ) as temporary_file:
                temporary_path = temporary_file.name
                temporary_file.write(json_data)
                temporary_file.flush()
                os.fsync(temporary_file.fileno())

            os.replace(temporary_path, target)
            temporary_path = None

        finally:
            if temporary_path is not None:
                try:
                    os.unlink(temporary_path)
                except FileNotFoundError:
                    pass
                except OSError:
                    self.logger.warning(
                        "Unable to remove temporary scraper cache file",
                        exc_info=True
                    )

    def flush_disk_cache(self, pdialog: kodi.ProgressDialog = None):
        # If scraper does not use disk cache (notably AKL Offline) return.
        if not self.supports_disk_cache():
            self.logger.debug('Scraper.flush_disk_cache() Scraper {} does not use disk cache.'.format(
                self.get_name()))
            return

        # Create progress dialog.
        num_steps = max(
            1,
            len(self._platform_disk_caches)
            * len(Scraper.CACHE_LIST),
        )
        step_count = 0
        if pdialog is not None:
            pdialog.startProgress('Flushing scraper disk caches...', num_steps)

        # --- Scraper caches ---
        self.logger.debug('Scraper.flush_disk_cache() Saving scraper {} disk cache...'.format(
            self.get_name()))
        # Flush each platform's independently owned cache state.
        for platform, state in self._platform_disk_caches.items():
            caches, loaded, dirty = state
            for cache_type in Scraper.CACHE_LIST:
                if pdialog is not None:
                    pdialog.updateProgress(step_count)
                    step_count += 1

                # Skip unloaded caches
                if not loaded[cache_type]:
                    self.logger.debug('Skipping {} (Unloaded)'.format(cache_type))
                    continue
                # Skip clean caches.
                if not dirty[cache_type]:
                    self.logger.debug('Skipping {} (Clean)'.format(cache_type))
                    continue

                # Never overwrite a cache that could not be safely read.
                if (platform, cache_type) in self._disk_cache_write_blocked:
                    self.logger.warning(
                        'Skipping write-blocked scraper cache: %s / %s',
                        platform, cache_type
                    )
                    continue

                # Get JSON data.
                json_data = json.dumps(
                    caches[cache_type], ensure_ascii=False, sort_keys=True,
                    indent=Scraper.JSON_indent, separators=Scraper.JSON_separators)

                # Write to disk
                json_file_path, json_fname = self._get_scraper_file_name(cache_type, platform)
                self._write_disk_cache_atomic(json_file_path, json_data)

                # self.logger.debug('Saved "{}"'.format(json_file_path))
                self.logger.debug('Saved "<SCRAPER_CACHE_DIR>/{}"'.format(json_fname))

                # Cache written to disk is clean gain.
                dirty[cache_type] = False

        # --- Global caches ---
        # self.logger.debug('Scraper.flush_disk_cache() Saving scraper {} global disk cache...'.format(
        #         self.get_name()))
        # for cache_type in Scraper.GLOBAL_CACHE_LIST:
        #     if pdialog is not None:
        #         pdialog.updateProgress(step_count)
        #         step_count += 1

        #     # Skip unloaded caches
        #     if not self.global_disk_caches_loaded[cache_type]:
        #         self.logger.debug('Skipping global {} (Unloaded)'.format(cache_type))
        #         continue
        #     # Skip empty caches
        #     if not self.global_disk_caches[cache_type]:
        #         self.logger.debug('Skipping global {} (Empty)'.format(cache_type))
        #         continue
        #     # Skip clean caches.
        #     if not self.global_disk_caches_dirty[cache_type]:
        #         self.logger.debug('Skipping global {} (Clean)'.format(cache_type))
        #         continue

        #     # Get JSON data.
        #     json_data = json.dumps(
        #         self.global_disk_caches[cache_type], ensure_ascii = False, sort_keys = True,
        #         indent = Scraper.JSON_indent, separators = Scraper.JSON_separators)

        #     # Write to disk
        #     json_file_path, json_fname = self._get_global_file_name(cache_type)
        #     file = io.open(json_file_path, 'w', encoding = 'utf-8')
        #     file.write(unicode(json_data))
        #     file.close()
        #     # self.logger.debug('Saved global "{}"'.format(json_file_path))
        #     self.logger.debug('Saved global "<SCRAPER_CACHE_DIR>/{}"'.format(json_fname))

        #     # Cache written to disk is clean gain.
        #     self.global_disk_caches_dirty[cache_type] = False
        if pdialog is not None:
            pdialog.endProgress()

    # Search for candidates and return a list of dictionaries _new_candidate_dic().
    #
    # * This function is never cached. What is cached is the chosen candidate games.
    # * If no candidates found by the scraper return an empty list and status is True.
    # * If there is an error/exception (network error, bad data returned) return None,
    #   the cause is printed in the log, status is False and the status dictionary contains
    #   a user notification.
    # * The number of network error/exceptions is recorded internally by the scraper. If the
    #   number of errors is **bigger than a threshold**, **the scraper is deactivated** (no more
    #   errors reported in the future, just empty data is returned).
    # * If the scraper is overloaded (maximum number of API/web requests) it is considered and
    #   error and the scraper is internally deactivated immediately. The error message associated
    #   with the scraper overloading must be printed once like any other error.
    #
    # @param search_term: [str] String to be searched.
    # @param rom: [ROMObj] Scraper gets the known metadata set to use in searching candidates
    # @param platform: [str] AKL platform.
    # @param status_dic: [dict] kodi_new_status_dic() status dictionary.
    # @return: [list] or None.
    @abc.abstractmethod
    def get_candidates(self, search_term, rom: ROMObj, platform, status_dic):
        pass

    # Returns the metadata for a candidate (search result).
    #
    # * See comments in get_candidates()
    #
    # @param status_dic: [dict] kodi_new_status_dic() status dictionary.
    # @return: [dict] Dictionary self._new_gamedata_dic(). If no metadata found (very unlikely)
    #          then a dictionary with default values is returned. If there is an error/exception
    #          None is returned, the cause printed in the log and status_dic has a message to show.
    @abc.abstractmethod
    def get_metadata(self, status_dic):
        pass

    # Returns a list of assets for a candidate (search result).
    #
    # * See comments in get_candidates()
    #
    # @param status_dic: [dict] kodi_new_status_dic() status dictionary.
    # @return: [list] List of _new_assetdata_dic() dictionaries. If no assets found then an empty
    #          list is returned. If there is an error/exception None is returned, the cause printed
    #          in the log and status_dic has a message to show.
    @abc.abstractmethod
    def get_assets(self, asset_info_id: str, status_dic):
        pass

    # When returning the asset list with get_assets(), some sites return thumbnails images
    # because the real assets are on a single dedicated page. For this sites, resolve_asset_URL()
    # returns the true, full size URL of the asset.
    #
    # Other scrapers, for example MobyGames, return both the thumbnail and the true asset URLs
    # in get_assets(). In such case, the implementation of this method is trivial.
    #
    # @param selected_asset:
    # @param status_dic: [dict] kodi_new_status_dic() status dictionary.
    # @return: [tuple of strings] or None
    #          First item, string with the URL to download the asset.
    #          Second item, string with the URL for printing in logs. URL may have sensitive
    #          information in some scrapers.
    #          None is returned in case of error and status_dic updated.
    @abc.abstractmethod
    def resolve_asset_URL(self, selected_asset, status_dic):
        pass

    # Get the URL image extension. In some scrapers the type of asset cannot be obtained by
    # the asset URL and must be resolved to save the asset in the filesystem.
    #
    # @param selected_asset:
    # @param image_url:
    # @param status_dic: [dict] kodi_new_status_dic() status dictionary.
    # @return: [str] String with the image extension in lowercase 'png', 'jpg', etc.
    #          None is returned in case or error/exception and status_dic updated.
    @abc.abstractmethod
    def resolve_asset_URL_extension(self, selected_asset, image_url, status_dic):
        pass

    # Downloads an image from the given url to the local path.
    # Can overwrite this method in scraper implementation to support extra actions, like
    # request throttling.
    def download_image(self, image_url, image_local_path):
        # Do not expose remote asset URLs in the Kodi log.
        net.download_img(image_url, image_local_path, url_log='[asset URL hidden]')
        return image_local_path

    def download_image_staged(self, image_url, image_local_path):
        """Download to a new staging file without publishing artwork.

        The caller owns staging cleanup, media validation,
        cancellation and final publication.
        """
        return net.download_img_strict(
            image_url,
            image_local_path,
            url_log='[asset URL hidden]'
        )

    # Not used now. candidate['id'] is used as hash value for the whole candidate dictionary.
    # candidate['id'] must be unique for each game.
    # def _dictionary_hash(self, my_dict):
    #     return hash(frozenset(sorted(my_dict.items())))

    # Nested dictionaries are not allowed. All the dictionaries here must be "hashable".
    # If your dictionary is not nested, you could make a frozenset with the dict's items
    # and use hash():
    #
    # hash(frozenset(sorted(my_dict.items())))
    #
    # This is much less computationally intensive than generating the JSON string
    # or representation of the dictionary.
    # See https://stackoverflow.com/questions/5884066/hashing-a-dictionary
    def _new_candidate_dic(self):
        return {
            'id': '',
            'display_name': '',
            'platform': '',
            'scraper_platform': '',
            'order': 0,
        }

    def _new_gamedata_dic(self):
        return {
            'title': '',
            'year': '',
            'genre': '',
            'developer': '',
            'nplayers': '',
            'nplayers_online': '',
            'esrb': '',
            'pegi': '',
            'plot': '',
            'tags': [],
            'extra': {}
        }

    # url_thumb is always returned by get_assets().
    # url is returned by resolve_asset_URL().
    # Note that some scrapers (MobyGames) return both url_thumb and url in get_assets(). Always
    # call resolve_asset_URL() for compabilitity with all scrapers.
    def _new_assetdata_dic(self):
        return {
            'asset_ID': None,
            'display_name': '',
            'url_thumb': '',
            'url': '',
            'downloadable': True
        }

    # This functions is called when an error that is not an exception and needs to increase
    # the scraper error limit happens.
    # All messages generated in the scrapers are KODI_MESSAGE_DIALOG.
    def _handle_error(self, status_dic, user_msg):
        # Print error message to the log.
        self.logger.error('Scraper._handle_error() user_msg "{}"'.format(user_msg))

        # Fill in the status dictionary so the error message will be propagated up in the
        # stack and the error message printed in the GUI.
        status_dic['status'] = False
        status_dic['dialog'] = kodi.KODI_MESSAGE_DIALOG
        status_dic['msg'] = user_msg

        # Record the number of error/exceptions produced in the scraper and disable the scraper
        # if the number of errors is higher than a threshold.
        self.exception_counter += 1
        if self.exception_counter > Scraper.EXCEPTION_COUNTER_THRESHOLD:
            err_m = 'Maximum number of errors exceeded. Disabling scraper.'
            self.logger.error(err_m)
            self.scraper_disabled = True
            # Replace error message witht the one that the scraper is disabled.
            status_dic['msg'] = err_m

    # This function is called when an exception in the scraper code happens.
    # All messages from the scrapers are KODI_MESSAGE_DIALOG.
    def _handle_exception(self, ex, status_dic, user_msg):
        self.logger.exception(f'(Exception) Message "{user_msg}"')
        self._handle_error(status_dic, user_msg)

    # --- Private disk cache functions -----------------------------------------------------------
    def _get_scraper_file_name(self, cache_type, platform):
        scraper_filename = self.get_filename()
        json_fname = scraper_filename + '__' + platform + '__' + cache_type + '.json'
        json_full_path = self.scraper_cache_dir.pjoin(json_fname).getPath()

        return json_full_path, json_fname

    def _activate_disk_cache_platform(self, platform):
        if (
            platform in self._platform_disk_caches
            and self._active_cache_platform == platform
        ):
            return

        if platform not in self._platform_disk_caches:
            self._platform_disk_caches[platform] = (
                {name: {} for name in Scraper.CACHE_LIST},
                {name: False for name in Scraper.CACHE_LIST},
                {name: False for name in Scraper.CACHE_LIST},
            )

        (
            self.disk_caches,
            self.disk_caches_loaded,
            self.disk_caches_dirty,
        ) = self._platform_disk_caches[platform]

        self._active_cache_platform = platform

    def _lazy_load_disk_cache(self, cache_type):
        self._activate_disk_cache_platform(self.platform)
        if not self.disk_caches_loaded[cache_type]:
            self._load_disk_cache(cache_type, self.platform)

    def _preserve_corrupt_disk_cache(self, json_file_path, raw_data):
        """Preserve damaged cache bytes without replacing the original."""
        import tempfile

        directory = os.path.dirname(json_file_path)
        filename = os.path.basename(json_file_path)
        backup_path = None

        try:
            with tempfile.NamedTemporaryFile(
                mode='wb',
                prefix=filename + '.corrupt-',
                suffix='.bak',
                dir=directory,
                delete=False
            ) as backup_file:
                backup_path = backup_file.name

                written = backup_file.write(raw_data)

                if written != len(raw_data):
                    raise OSError(
                        'Incomplete corrupt cache backup'
                    )

                backup_file.flush()
                os.fsync(backup_file.fileno())

            with open(backup_path, 'rb') as verification_file:
                if verification_file.read() != raw_data:
                    raise OSError(
                        'Corrupt cache backup verification failed'
                    )

        except OSError:
            if backup_path is not None:
                try:
                    os.unlink(backup_path)
                except FileNotFoundError:
                    pass
                except OSError:
                    self.logger.warning(
                        'Unable to remove incomplete corrupt '
                        'cache backup',
                        exc_info=True
                    )

            raise

        self.logger.warning(
            'Original corrupt scraper cache preserved: %s',
            backup_path
        )

        return backup_path

    def _load_disk_cache(self, cache_type, platform):
        self._activate_disk_cache_platform(platform)

        # Do not reload an already initialized cache or
        # discard pending in-memory changes.
        if self.disk_caches_loaded[cache_type]:
            return

        json_file_path, json_fname = self._get_scraper_file_name(
            cache_type, platform
        )

        json_file_path = io.FileName(json_file_path).path_tr

        cache_identity = (platform, cache_type)
        cache_data = {}

        self.logger.debug(
            'Loading scraper cache: %s', json_fname
        )

        # Unsupported filesystem paths must not be
        # mistaken for missing local cache files.
        if not os.path.isabs(json_file_path):
            self._disk_cache_write_blocked.add(cache_identity)
            self.logger.warning(
                'Scraper cache path is not a translated '
                'filesystem path: %s', json_fname
            )
        else:
            try:
                with open(json_file_path, 'rb') as cache_file:
                    raw_data = cache_file.read()

            except FileNotFoundError:
                self.logger.debug(
                    'Scraper cache file not found: %s',
                    json_fname
                )

            except OSError:
                self._disk_cache_write_blocked.add(
                    cache_identity
                )
                self.logger.warning(
                    'Unable to read scraper cache; using '
                    'in-memory cache without disk publication: %s',
                    json_fname,
                    exc_info=True
                )

            else:
                try:
                    decoded = raw_data.decode('utf-8-sig')
                    parsed = json.loads(decoded)

                    if not isinstance(parsed, dict):
                        raise ValueError(
                            'Scraper cache root must be a dictionary'
                        )

                    cache_data = parsed

                except (ValueError, RecursionError):
                    self.logger.warning(
                        'Invalid scraper cache; rebuilding '
                        'in memory: %s',
                        json_fname,
                        exc_info=True
                    )

                    # Publication is allowed only after the
                    # original damaged bytes are preserved.
                    self._disk_cache_write_blocked.add(
                        cache_identity
                    )

                    try:
                        self._preserve_corrupt_disk_cache(
                            json_file_path, raw_data
                        )
                    except OSError:
                        self.logger.warning(
                            'Unable to preserve corrupt scraper '
                            'cache; disk publication disabled: %s',
                            json_fname,
                            exc_info=True
                        )
                    else:
                        self._disk_cache_write_blocked.discard(
                            cache_identity
                        )

                else:
                    self.logger.debug(
                        'Loaded scraper cache: %s', json_fname
                    )

        self.disk_caches[cache_type] = cache_data
        self.disk_caches_loaded[cache_type] = True
        self.disk_caches_dirty[cache_type] = False

    # Returns True if item is in the cache, False otherwise.
    # Lazy loads cache files from disk.
    def _check_disk_cache(self, cache_type: str, cache_key: str):
        self._lazy_load_disk_cache(cache_type)

        return True if cache_key in self.disk_caches[cache_type] else False

    # _check_disk_cache() must be called before this.
    def _retrieve_from_disk_cache(self, cache_type: str, cache_key: str):
        self._lazy_load_disk_cache(cache_type)
        return self.disk_caches[cache_type][cache_key]

    # _check_disk_cache() must be called before this.
    def _delete_from_disk_cache(self, cache_type: str, cache_key: str):
        self._lazy_load_disk_cache(cache_type)
        del self.disk_caches[cache_type][cache_key]
        self.disk_caches_dirty[cache_type] = True

    # Lazy loading should be done here because the internal cache for ScreenScraper
    # could be updated withouth being loaded first with _check_disk_cache().
    def _update_disk_cache(self, cache_type: str, cache_key: str, data):
        self._lazy_load_disk_cache(cache_type)
        self.disk_caches[cache_type][cache_key] = data
        self.disk_caches_dirty[cache_type] = True

    # --- Private global disk caches -------------------------------------------------------------
    def _get_global_file_name(self, cache_type: str):
        json_fname = cache_type + '.json'
        json_full_path = self.scraper_cache_dir.pjoin(json_fname).getPath()

        return json_full_path, json_fname

    def _lazy_load_global_disk_cache(self, cache_type):
        if not self.global_disk_caches_loaded[cache_type]:
            self._load_global_cache(cache_type)

    def _load_global_cache(self, cache_type):
        # --- Get filename ---
        json_file_path, json_fname = self._get_global_file_name(cache_type)
        self.logger.debug('Scraper._load_global_cache() Loading cache "{}"'.format(cache_type))

        # --- Load cache if file exists ---
        if os.path.isfile(json_file_path):
            file = open(json_file_path, encoding='utf-8')
            file_contents = file.read()
            file.close()
            self.global_disk_caches[cache_type] = json.loads(file_contents)
            # self.logger.debug('Loaded "{}"'.format(json_file_path))
            self.logger.debug('Loaded "<SCRAPER_CACHE_DIR>/{}"'.format(json_fname))
        else:
            self.logger.debug('Cache file not found. Resetting cache.')
            self.global_disk_caches[cache_type] = {}
        self.global_disk_caches_loaded[cache_type] = True
        self.global_disk_caches_dirty[cache_type] = False

    def _check_global_cache(self, cache_type):
        self._lazy_load_global_disk_cache(cache_type)

        return self.global_disk_caches[cache_type]

    # _check_global_cache() must be called before this.
    def _retrieve_global_cache(self, cache_type):
        return self.global_disk_caches[cache_type]

    # _check_global_cache() must be called before this.
    def _reset_global_cache(self, cache_type):
        self.global_disk_caches[cache_type] = {}
        self.global_disk_caches_dirty[cache_type] = True

    def _update_global_cache(self, cache_type, data):
        self._lazy_load_global_disk_cache(cache_type)
        self.global_disk_caches[cache_type] = data
        self.global_disk_caches_dirty[cache_type] = True

    # Generic waiting method to avoid too many requests
    # and website abuse.
    def _wait_for_API_request(self, wait_time_in_miliseconds=1000):
        if wait_time_in_miliseconds == 0:
            return

        # Make sure we dont go over the TooManyRequests limit of 1 second.
        now = datetime.now()
        if (now - self.last_http_call).total_seconds() * 1000 < wait_time_in_miliseconds:
            self.logger.debug('Scraper._wait_for_API_request() Sleeping {}ms to avoid overloading...'.format(wait_time_in_miliseconds))
            time.sleep(wait_time_in_miliseconds / 1000)


# ------------------------------------------------------------------------------------------------
# NULL scraper, does nothing.
# ------------------------------------------------------------------------------------------------
class Null_Scraper(Scraper):
    def __init__(self):
        super(Null_Scraper, self).__init__(None)

    def get_name(self):
        return 'Null'

    def get_filename(self):
        return 'Null'

    def supports_disk_cache(self):
        return False

    def supports_search_string(self):
        return True

    def supports_metadata_ID(self, metadata_ID):
        return False

    def supports_metadata(self):
        return False

    def supports_asset_ID(self, asset_ID):
        return False

    def supports_assets(self):
        return False

    def check_before_scraping(self, status_dic):
        return status_dic

    # Null scraper never finds candidates.
    def get_candidates(self, search_term, rom, platform, status_dic):
        return []

    # Null scraper never returns valid scraped metadata.
    def get_metadata(self, status_dic) -> dict:
        return self._new_gamedata_dic()

    def get_assets(self, asset_info_id, status_dic):
        return []

    def resolve_asset_URL(self, selected_asset, status_dic):
        return ('', '')

    def resolve_asset_URL_extension(self, selected_asset, image_url, status_dic):
        return ''

    def download_image(self, image_url, image_local_path):
        return None

    def download_image_staged(self, image_url, image_local_path):
        """The Null scraper never downloads artwork."""
        return None
