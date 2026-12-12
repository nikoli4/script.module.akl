import logging
import stat

from pathlib import Path

from akl.utils import kodi
from akl.scrapers import ScraperSettings, ScrapeStrategy
from akl.utils import io


logger = logging.getLogger(__name__)


class SystemScrapeCancelled(Exception):
    pass


def discard_pending_system_artwork(pending_artwork):
    # Only call when submission has not started or
    # successful storage has been confirmed.

    removed = 0
    remaining = []

    for item in pending_artwork:

        try:
            temporary = Path(item["temporary_path"])
            final = Path(item["final_path"])

            if (
                not temporary.is_absolute()
                or not final.is_absolute()
                or temporary.parent.resolve()
                    != final.parent.resolve()
                or not temporary.name.startswith(".akl-artwork-")
                or temporary.name.startswith(".akl-artwork-backup-")
                or temporary.suffix != ".tmp"
                or temporary == final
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

            logger.warning(
                "SYSTEM_SCRAPE: Temporary cleanup failed: %s",
                type(exc).__name__,
            )

    pending_artwork[:] = remaining

    logger.info(
        "SYSTEM_SCRAPE: Cleanup removed=%d remaining=%d.",
        removed,
        len(remaining),
    )

    return removed


def run_system_scraper_with_outcome(args, provider_factory):

    pending_artwork = []

    pdialog = None
    progress_started = False
    submission_started = False

    outcome = "failed"

    try:
        operation_id = args.get_system_operation_id()
        scraper_id = args.get_akl_addon_id()
        collection_id = args.get_entity_id()

        if not all(
            isinstance(value, str) and value.strip()
            for value in (
                operation_id,
                scraper_id,
                collection_id,
            )
        ):
            raise ValueError(
                "Missing system scrape operation identity."
            )

        settings = ScraperSettings.from_settings_dict(
            args.get_settings()
        )

        pdialog = kodi.ProgressDialog()

        provider = provider_factory()

        strategy = ScrapeStrategy(
            args.get_webserver_host(),
            args.get_webserver_port(),
            settings,
            provider,
            pdialog,
        )

        asset_paths = {
            asset_id: io.FileName(
                asset_path,
                isdir=True,
            )
            for asset_id, asset_path
            in args.get_asset_paths().items()
        }

        pdialog.startProgress(
            "Retrieving system information ...",
            100,
        )

        progress_started = True

        def check_cancelled():

            if pdialog.isCanceled():
                raise SystemScrapeCancelled()

        def update_system_progress(
            asset_index,
            asset_count,
            asset_id,
        ):

            check_cancelled()

            if asset_count <= 0:
                return

            if asset_index == 0:

                pdialog.updateProgress(
                    10,
                    "System information received. Preparing artwork ...",
                )

            else:

                progress = min(
                    89,
                    10 + int(
                        (asset_index - 1) * 80 / asset_count
                    ),
                )

                pdialog.updateProgress(
                    progress,
                    "Downloading {} ({}/{}) ...".format(
                        asset_id,
                        asset_index,
                        asset_count,
                    ),
                )

            check_cancelled()

        check_cancelled()

        system_obj = provider.process_system(
            args.get_platform(),
            args.get_system_name(),
            asset_paths,
            scraper_settings=settings,
            progress_callback=update_system_progress,
            pending_artwork=pending_artwork,
        )

        check_cancelled()

        if system_obj is None:

            logger.warning(
                "SYSTEM_SCRAPE: Provider returned no system data."
            )

            outcome = "failed"

        else:

            data = system_obj.get_data_dic()

            if (
                not isinstance(data, dict)
                or data.get("pending_artwork")
                    is not pending_artwork
            ):
                raise ValueError(
                    "System result lost its staged artwork inventory."
                )

            pdialog.updateProgress(
                90,
                "Saving system information ...",
            )

            check_cancelled()

            # From this point forward, preserve staged
            # files unless successful storage is confirmed.
            submission_started = True

            outcome = "submission_unconfirmed"

            stored = strategy.store_scraped_system(
                scraper_id,
                collection_id,
                system_obj,
                system_operation_id=operation_id,
            )

            if stored is True:
                outcome = "submitted"

    except SystemScrapeCancelled:

        outcome = (
            "submission_unconfirmed"
            if submission_started
            else "cancelled"
        )

        logger.info(
            "SYSTEM_SCRAPE: Cancellation outcome=%s.",
            outcome,
        )

    except Exception:

        outcome = (
            "submission_unconfirmed"
            if submission_started
            else "failed"
        )

        logger.exception(
            "SYSTEM_SCRAPE: Provider execution failed."
        )

    finally:

        if not submission_started or outcome == "submitted":

            try:
                discard_pending_system_artwork(
                    pending_artwork
                )

            except Exception:
                logger.exception(
                    "SYSTEM_SCRAPE: Artwork cleanup failed."
                )

        else:

            logger.warning(
                "SYSTEM_SCRAPE: Preserving staged artwork "
                "after unconfirmed submission."
            )

        if pdialog is not None and progress_started:

            try:
                pdialog.endProgress()

            except Exception:
                logger.exception(
                    "SYSTEM_SCRAPE: Progress cleanup failed."
                )

        try:

            operation_id = args.get_system_operation_id()
            scraper_id = args.get_akl_addon_id()
            collection_id = args.get_entity_id()

            if all(
                isinstance(value, str) and value.strip()
                for value in (
                    operation_id,
                    scraper_id,
                    collection_id,
                )
            ):

                kodi.event(
                    sender="plugin.program.akl",
                    command="SYSTEM_SCRAPE_PROVIDER_OUTCOME",
                    data={
                        "operation_id": operation_id,
                        "scraper_id": scraper_id,
                        "collection_id": collection_id,
                        "outcome": outcome,
                    },
                )

                logger.info(
                    "SYSTEM_SCRAPE: Provider outcome reported: "
                    "operation=%s outcome=%s.",
                    operation_id,
                    outcome,
                )

            else:

                logger.error(
                    "SYSTEM_SCRAPE: Cannot report outcome "
                    "without valid identities."
                )

        except Exception:

            logger.exception(
                "SYSTEM_SCRAPE: Outcome notification failed."
            )

    return outcome
