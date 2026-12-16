## 1.4.6

- Added shared bulk scraper execution and result submission support.
- Added tracked scanner and system scraper operation support.
- Added transactional artwork staging for standard and bulk scraping.
- Added structural media validation and safer artwork download handling.
- Added SMB artwork staging for supported standard scraping operations.
- Added local NFO and artwork discovery for bulk scraping.
- Improved scraper disk cache reliability and platform isolation.
- Improved handling of corrupt scraper caches.
- Added Select All and Select None support to selection dialogs.
- Improved progress dialog cancellation handling.
- Added Nintendo Switch 2 platform definitions and supported file extensions.
- Corrected NFO developer and publisher fallback handling.
- Improved validation of ROM inventory responses.
- Added shared PlayStation 3 ROM path recognition for canonical EBOOT.BIN launch paths, supplemental content and unrelated BIN files.
- Updated shared infrastructure for AKL Revival 1.7.12.

## 1.4.5

- Updated AKL Revival release branding and metadata.

## 1.4.4

- Updated the icon and fanart assets to AKL Revival artwork.

## 1.4.3

- Updated the shared module branding for AKL Revival.

## 1.4.2

- Improved ROM checksum handling through Kodi VFS, including SMB/network paths and binary ROM files.
- Increased checksum read chunk sizes for better performance.
- Updated default PlayStation 3 ROM extensions to ISO and BIN.
- Added managed Windows launch identifier support for AKL Revival.
- Fixed launcher wizard cancellation handling so it checks the wizard result instead of existing launcher settings.

## 1.4.1

- Added Console as a supported system artwork type.
- Added support for the scraper update-settings command.

## 1.4.0

- Added Windows shortcut (.lnk) as a default ROM extension for the Windows platform.
- Improved scraper log privacy by preventing remote asset URLs and local asset paths from being written to debug logs.
- Enabled SSL certificate verification for scraper image downloads.

## 1.3.1

- Added support for suppressing the empty-ROM warning during Setup Wizard scans.
- Improved empty-ROM scan handling for the Advanced Kodi Launcher Setup Wizard.
- Added ZIP as a default ROM extension for supported Nintendo and Sega cartridge-based platforms.
- Added Wii U WUA support.
- Added default platform mappings for Sega 32X, Genesis, and Sega CD.

## Current
- Fix Application launcher not launching the app (fixed by: mallexxx)
- Cleanup log; case insensitive APPPATH, APPBASE
- Addon command utilities
- Windows LNK file execution fix
- Added extras fields to scraped data
- Use asset filenames that are allowed by system
- Generalized addon commands and parsing

## In previous releases
- Don't download assets of extension type *url*
- Updated media/artwork
- Fixed ok dialog issue with timer
- Added PEGI rating support
- Less logging by requests module, making logs more secure
- Added file dialogs support
- Fix for storing single ROM launcher settings