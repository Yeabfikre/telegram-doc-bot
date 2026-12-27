# Telegram Document Converter

Bot: **Best_File_Converterbot**. To keep it available while your PC is off with
zero hosting spend, use the [free managed hosting profile](docs/FREE_HOSTING.md).
It has sleep, memory, file-size and tool limits. The Docker instructions below
describe the full profile, which requires a host to remain running.

The bot is hosted at https://t.me/Best_File_Converterbot. See the
[deployment record](docs/DEPLOYMENT.md) for its service URL and verification details.

Forward a file, choose an output, receive your converted document. Built with
aiogram, Celery, Redis and dedicated conversion engines. Private-chat bot with
inline format menus, photo albums, a merge queue and one editable progress message.

Document interchange uses the Pandoc binary bundled by `pypandoc-binary`. Its
embedded data files allow Word and EPUB exports with Pandoc's sandbox enabled.

## Conversion matrix

| Input | Output |
| --- | --- |
| DOC/DOCX, ODT, RTF, XLS/XLSX, ODS, CSV, PPT/PPTX, ODP | PDF |
| JPG, PNG, WEBP, HEIC/HEIF, TIFF, BMP | PDF, JPG, PNG, WEBP, TIFF, BMP |
| DOCX, ODT, RTF, Markdown, HTML, EPUB, TXT | PDF and interchange between these document formats |
| XLS/XLSX, ODS, CSV, TSV | PDF, XLSX, ODS, CSV, TSV, JSON |
| PDF | DOCX, JPG, PNG, TXT, plain Markdown, table XLSX/CSV, visual PPTX, embedded images |
| PDF tools | Merge, split every page, select/reorder pages, compress, rotate 90°, page numbers, text watermark, protect, unlock with supplied password, OCR, PDF/A-2 |

Multi-page image exports and multi-table CSV exports return ZIPs. Multi-sheet XLSX
exports preserve all sheets in separate CSV/TSV files inside a ZIP. Image interchange
uses the first frame; animated and multi-frame images are not preserved.

PDF-to-Word is best effort. Table export needs recognizable table borders/structure;
OCR adds searchable text but does not reconstruct a spreadsheet. PDF-to-PPTX produces
page images, not editable objects. Markdown exports currently contain plain text.
Fonts, macros, formulas, comments and layout do not round-trip perfectly. Install
appropriate licensed fonts in the image for your documents. No conversion speed or
fidelity benchmark has been established yet. URL and SVG conversion are deferred.

## Run with Docker

1. Open [@BotFather](https://t.me/BotFather) in Telegram, send `/newbot`, and choose
   a display name and available username ending in `bot`.
2. Copy `.env.example` to `.env` and set `BOT_TOKEN`. Keep the token out of Git/chat.
   Optionally set `ALLOWED_USER_IDS` to your numeric Telegram user ID.
3. Start Docker Desktop (Linux containers), then run:

   ```sh
   docker compose up --build -d
   docker compose logs -f bot worker
   ```

4. Open your bot and press Start. Forward a document from any accessible Telegram
   chat or channel and choose an output. Source channels may restrict forwarding.
   Send images as documents/files to preserve quality; Telegram photos are compressed.

The server must remain online to answer users. Docker reserves up to roughly 11 GB
across services; actual idle use is lower. Start on an 8 GB+ Linux host with swap,
monitor memory and disk, and adjust worker concurrency for your workload.

### Large files: optional local Bot API

Standard mode accepts downloads up to 20 MB and outputs up to 50 MB. Telegram’s
local Bot API supports uploads up to 2000 MB and removes the download size limit;
this app caps inputs at 2000 MB. Converters may need substantially more RAM/disk.

1. Obtain `TELEGRAM_API_ID` and `TELEGRAM_API_HASH` from https://my.telegram.org.
2. Stop the bot, call `logOut` on the standard Bot API **once** before migrating an
   existing cloud session, and set `USE_LOCAL_BOT_API=true` in `.env`.
3. Run `docker compose --profile local-api up --build -d`. Allow the API to initialize,
   then restart the bot if needed. Do not run cloud and local polling together.
4. Workers and local API share the `telegram-data` volume. Worker access is read-only.
   No API or Redis ports are published to the host.

Working copies are removed after a job. File metadata expires after 30 minutes;
crash leftovers are swept every 15 minutes once older than 30 minutes. The local
Telegram API maintains its own cache on `telegram-data`, independently of app cleanup.
Telegram also retains chat attachments. This is not a zero-retention service.

## Development

```sh
uv sync
uv run ruff check .
uv run ruff format --check .
uv run pytest -q
docker compose config --quiet
```

Workers run in Linux containers. Tests generate their own small PDFs, images and
spreadsheets. They do not need bot credentials. Tests for Gotenberg, LibreOffice,
Pandoc, Ghostscript and OCR are separately marked integration and require those
services/binaries; run them with `RUN_INTEGRATION=1 uv run pytest tests/test_integration.py`.
Live Telegram acceptance testing requires a bot token.

## Boundaries and operations

- v0.1 supports private chats. BotFather account creation remains an interactive
  Telegram user action; there is no Bot API endpoint to create a bot.
- Supported PDF jobs are capped at 500 pages; merge queues at 30 files.
- Two active jobs per user, 15 admissions per minute, bounded worker time and memory.
  Expired broker jobs release reservations by TTL; submit again after 15 minutes if
  a worker crashes. Delivery is at-most-once: interrupted jobs are not auto-replayed.
- Password removal uses the provided password. Password prompts are deleted where
  Telegram permits. Passwords exist transiently in Redis/Celery; run on a trusted host.
- Gotenberg blocks network resource fetches and JavaScript. HTML assets must be
  embedded. Converters run as a non-root user with container limits. For hostile
  public workloads, add stronger per-job isolation and host-level network filtering.
- Redis uses memory only: a Redis restart discards pending jobs and menus.
- Pin deployed container image digests after validating an upgrade. Review engine
  licenses (including PyMuPDF AGPL/commercial) before commercial distribution.

See [architecture decisions](docs/DECISIONS.md) and the original
[knowledge base](KNOWLEDGE_BASE.md) for the wider roadmap. Those are design targets;
the matrix above describes this implementation.
