# -*- coding: utf-8 -*-
"""Shared authorized bulk ROM scraper execution."""

import logging

from akl import constants
from akl.utils import kodi
from akl.scrapers import ScraperSettings, ScrapeStrategy

logger = logging.getLogger(__name__)


def run_bulk_scraper_with_outcome(args, provider_factory):
    """Report execution outcome to the owning AKL service."""
    outcome = "failed"

    try:
        outcome = run_bulk_scraper(args, provider_factory)

    except Exception:
        logger.exception("Bulk scraper execution failed unexpectedly.")

    finally:
        if outcome not in (
            "submitted",
            "cancelled",
            "failed",
            "submission_unconfirmed",
        ):
            outcome = "failed"

        try:
            session_id = args.get_bulk_session_id()
            scraper_id = args.get_akl_addon_id()

            if (
                isinstance(session_id, str)
                and session_id.strip()
                and isinstance(scraper_id, str)
                and scraper_id.strip()
            ):
                # AKL's monitor accepts its own logical sender.
                # Session and provider identities are checked by AKL.
                kodi.event(
                    sender="plugin.program.akl",
                    command="BULK_SCRAPE_PROVIDER_OUTCOME",
                    data={
                        "session_id": session_id,
                        "scraper_id": scraper_id,
                        "outcome": outcome,
                    }
                )

                logger.info(
                    "Bulk provider outcome reported: session=%s outcome=%s",
                    session_id,
                    outcome
                )

            else:
                logger.error(
                    "Cannot report bulk outcome without valid identities."
                )

        except Exception:
            logger.exception("Bulk provider outcome notification failed.")

    return outcome


def run_bulk_scraper(args, provider_factory):
    """Execute one authorized bulk metadata and/or artwork scrape.

    Return an execution outcome for diagnostics.
    Session finalization remains owned by the AKL service.
    """
    session_id = args.get_bulk_session_id()
    scraper_id = args.get_akl_addon_id()
    settings_data = args.get_settings()

    if not isinstance(session_id, str) or not session_id.strip():
        logger.error("Bulk scraping requires a valid session ID.")
        return "failed"

    if not isinstance(scraper_id, str) or not scraper_id.strip():
        logger.error("Bulk scraping requires a valid scraper ID.")
        return "failed"

    if not isinstance(settings_data, dict):
        logger.error("Bulk scraping requires valid scraper settings.")
        return "failed"

    strategy = None
    submission_ready = False

    try:
        scrape_settings = ScraperSettings.from_settings_dict(
            settings_data
        )

        supported_policies = (constants.SCRAPE_ACTION_NONE, constants.SCRAPE_POLICY_LOCAL_ONLY, constants.SCRAPE_POLICY_LOCAL_AND_SCRAPE, constants.SCRAPE_POLICY_SCRAPE_ONLY)
        metadata_policies = supported_policies + (
            constants.SCRAPE_POLICY_TITLE_ONLY,
        )

        metadata_enabled = (
            scrape_settings.scrape_metadata_policy in (constants.SCRAPE_POLICY_TITLE_ONLY, constants.SCRAPE_POLICY_LOCAL_ONLY, constants.SCRAPE_POLICY_LOCAL_AND_SCRAPE, constants.SCRAPE_POLICY_SCRAPE_ONLY)
            and bool(scrape_settings.metadata_IDs_to_scrape)
        )

        artwork_enabled = (
            scrape_settings.scrape_assets_policy in (constants.SCRAPE_POLICY_LOCAL_ONLY, constants.SCRAPE_POLICY_LOCAL_AND_SCRAPE, constants.SCRAPE_POLICY_SCRAPE_ONLY)
            and bool(scrape_settings.asset_IDs_to_scrape)
        )

        if (
            scrape_settings.scrape_metadata_policy
            not in metadata_policies
            or scrape_settings.scrape_assets_policy
            not in supported_policies
            or not (metadata_enabled or artwork_enabled)
            or scrape_settings.search_term_mode
            not in (constants.SCRAPE_AUTOMATIC, constants.SCRAPE_MANUAL)
            or scrape_settings.game_selection_mode
            not in (constants.SCRAPE_AUTOMATIC, constants.SCRAPE_MANUAL)
            or (
                artwork_enabled
                and scrape_settings.asset_selection_mode
                not in (constants.SCRAPE_AUTOMATIC, constants.SCRAPE_MANUAL)
            )
        ):
            logger.error("Unsupported bulk scraper settings.")
            return "failed"

        if artwork_enabled:
            if any(
                item not in constants.ROM_ASSET_ID_LIST
                or item.lower() == "manual"
                for item in scrape_settings.asset_IDs_to_scrape
            ):
                logger.error(
                    "Bulk artwork supports images and MP4 trailers."
                )
                return "failed"

        remote_required = (
            ((artwork_enabled and scrape_settings.scrape_assets_policy in (constants.SCRAPE_POLICY_LOCAL_AND_SCRAPE, constants.SCRAPE_POLICY_SCRAPE_ONLY)) or (metadata_enabled and scrape_settings.scrape_metadata_policy in (constants.SCRAPE_POLICY_LOCAL_AND_SCRAPE, constants.SCRAPE_POLICY_SCRAPE_ONLY)))
        )

        provider = None

        if remote_required:
            if provider_factory is None:
                logger.error("Local Files cannot perform remote scraping.")
                return "failed"

            provider = provider_factory()
            status = kodi.new_status_dic("No error")

            provider.check_before_scraping(status)

            if not status["status"]:
                if status["dialog"] == kodi.KODI_MESSAGE_CANCEL:
                    return "cancelled"

                logger.error("Bulk scraper preflight failed.")
                return "failed"

            if getattr(provider, "scraper_disabled", False):
                logger.error("Bulk scraper provider is disabled.")
                return "failed"

        pdialog = kodi.ProgressDialog()

        strategy = ScrapeStrategy(
            args.get_webserver_host(),
            args.get_webserver_port(),
            scrape_settings,
            provider,
            pdialog
        )

        results = strategy.process_bulk_roms(session_id)

        if results is None or pdialog.isCanceled():
            logger.info("Bulk scraping cancelled. No results submitted.")
            return "cancelled"

        if remote_required and getattr(
            provider, "scraper_disabled", False
        ):
            logger.error("Bulk provider disabled. Discarding pending batch.")
            return "failed"

        submission_ready = True

    except Exception:
        logger.exception("Bulk scraping failed before submission.")
        return "failed"

    finally:
        if strategy is not None and not submission_ready:
            try:
                strategy.discard_pending_bulk_artwork()
            except Exception:
                logger.exception(
                    "Could not discard abandoned bulk artwork."
                )

    # Never automatically replay an uncertain submission.
    try:
        stored = strategy.store_bulk_scraped_roms(
            scraper_id,
            session_id,
            results
        )

        if stored is not True:
            logger.error("Bulk storage outcome requires verification.")
            return "submission_unconfirmed"

    except Exception:
        logger.exception("Bulk submission outcome requires verification.")
        return "submission_unconfirmed"

    logger.info("Bulk scraping submitted successfully.")
    return "submitted"
