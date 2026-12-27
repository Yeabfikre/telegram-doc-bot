# Telegram Document Converter Bot - Knowledge Base

## 1. Product Goal and Scope

Build a fast, high-fidelity Telegram bot that works as a bot-native version of iLovePDF plus an interchangeable document and image converter. Users should be able to forward files directly from Telegram channels, groups, or private chats and receive converted files quickly with minimal taps and clean chat output.

Core product requirements:
- Zero-command workflow: forward or send any supported file and tap one inline button.
- High conversion quality: route each format pair to a dedicated open-source engine rather than a single generic converter.
- High speed: async bot process, Redis-backed worker queue, warm Gotenberg container, and local disk access for large files.
- Large file support: handle forwarded files up to 2 GB via a self-hosted Telegram Local Bot API Server.
- Clean UX: compact inline keyboards, single editable progress message, automatic album grouping, and automatic cleanup of temporary messages and disk files.

## 2. System Architecture and Tech Stack

| Layer | Technology | Role |
| :--- | :--- | :--- |
| Bot framework | Python 3.12, `aiogram` 3.x | Async Telegram updates, MIME detection, inline UI, media-group debouncing |
| Telegram transport | `aiogram/telegram-bot-api` (Docker, `--local`) | Lifts 20 MB download / 50 MB upload limits to 2 GB; writes files to shared volume |
| Queue and state | Redis 7, Celery 5 | Async job queue, user sessions, batch merge lists, 30-minute file metadata TTL |
| Office and HTML to PDF | Gotenberg 8 (Docker) | Warm LibreOffice and Chromium HTTP service for fast, accurate PDF rendering |
| Core PDF engine | PyMuPDF (`fitz`), `qpdf`, Ghostscript | Merge, split, compress, rotate, reorder, watermark, password lock/unlock, PDF to images, PDF/A |
| Office extraction | `pdf2docx`, `pdfplumber`, `openpyxl`, `python-pptx` | Digital PDF to editable DOCX, XLSX/CSV, and PPTX |
| OCR engine | OCRmyPDF (Tesseract) | Detects scanned PDFs without a text layer and adds searchable OCR text |
| Markup and ebooks | Pandoc | Interchangeable DOCX, ODT, RTF, HTML, Markdown, EPUB, and TXT conversions |
| Image engine | Pillow, `pillow-heif`, `img2pdf` | Fast image-to-image conversion and lossless image-to-PDF assembly |

### Request Lifecycle
1. User forwards or sends a file (or album) from any channel, group, or chat.
2. Bot inspects the update, detects the real MIME type and extension, stores lightweight file metadata in Redis under a short 8-character job key (30-minute TTL), and replies to the user's message with a context-aware inline keyboard.
3. User taps a target format or PDF action.
4. Bot edits that inline message to show progress, sends Telegram's `upload_document` chat action, and enqueues a Celery task.
5. Celery worker reads the file from the shared Local Bot API volume (or downloads via HTTP if running in standard Bot API fallback mode), runs the matched converter inside an isolated temp folder `/tmp/bot_jobs/<job_id>/`, and sends the converted document back to the user via the Bot API.
6. Bot deletes the temporary progress message and the worker deletes `/tmp/bot_jobs/<job_id>/` in a `finally` block.

## 3. Supported Conversion Matrix

### To PDF
| Source Formats | Target | Engine | Notes |
| :--- | :--- | :--- | :--- |
| DOC, DOCX, ODT, RTF | PDF | Gotenberg (LibreOffice) | Preserves fonts, tables, margins, and headers |
| XLS, XLSX, ODS, CSV | PDF | Gotenberg (LibreOffice) | Fit-to-page option to avoid awkward column splits |
| PPT, PPTX, ODP | PDF | Gotenberg (LibreOffice) | Preserves slide dimensions and layout |
| JPG, PNG, WEBP, HEIC, TIFF, BMP | PDF | `img2pdf` + Pillow | Lossless JPEG embedding; supports multi-image merge |
| HTML file, URL | PDF | Gotenberg (Chromium) | Modern CSS/flexbox/grid rendering |
| MD, TXT, EPUB | PDF | Pandoc -> Gotenberg (Chromium) | Clean typography stylesheet |

### From PDF
| Source | Target Formats | Engine | Notes |
| :--- | :--- | :--- | :--- |
| PDF | DOCX | `pdf2docx` (optional OCRmyPDF first) | Warn user or offer OCR if no selectable text layer is found |
| PDF | XLSX, CSV | `pdfplumber` + `openpyxl` | Extracts structured tables; one sheet per page or merged table |
| PDF | PPTX | PyMuPDF + `python-pptx` | Renders pages or extracts text/images into slides |
| PDF | JPG, PNG | PyMuPDF (`fitz`) | Configurable DPI (default 200 DPI); zip if > 10 pages |
| PDF | Embedded images | PyMuPDF (`fitz`) | Extracts raw embedded images without re-rendering |
| PDF | MD, TXT | `pymupdf4llm` / PyMuPDF | Clean Markdown headings and tables for notes or LLMs |
| PDF | PDF/A (1b, 2b) | Ghostscript / OCRmyPDF | ISO-compliant archival PDF |

### Interchangeable Non-PDF Conversions
| Source Formats | Target Formats | Engine | Notes |
| :--- | :--- | :--- | :--- |
| DOCX, ODT, RTF, MD, HTML, EPUB, TXT | DOCX, ODT, RTF, MD, HTML, EPUB, TXT | Pandoc | Direct conversion in any direction |
| XLSX, XLS, ODS, CSV, TSV | XLSX, ODS, CSV, TSV, JSON | `openpyxl` + Python `csv` / `json` | Preserves UTF-8 encoding |
| JPG, PNG, WEBP, HEIC, TIFF, BMP, SVG | JPG, PNG, WEBP, TIFF, BMP | Pillow + `pillow-heif` | Strip EXIF option; quality preset (default 90) |

### Core PDF Utilities
| Utility | Engine | Behavior |
| :--- | :--- | :--- |
| Merge PDF | PyMuPDF / `qpdf` | Combines multiple forwarded PDFs or mixed files (auto-converting non-PDFs first) in order |
| Split PDF | PyMuPDF / `qpdf` | Accepts page ranges (`1-3, 5, 8-10`) or splits into single-page PDFs (zipped if > 10 pages) |
| Compress PDF | Ghostscript | 3 presets: `Light` (`/printer`), `Balanced` (`/ebook`), `Extreme` (`/screen`); report % size saved |
| Rotate PDF | PyMuPDF | Rotate all or selected pages by 90, 180, or 270 degrees |
| Delete / Reorder Pages | PyMuPDF | Accepts page list or opens optional Mini App |
| Watermark / Page Numbers | PyMuPDF | Text watermark (diagonal, semi-transparent) or footer page numbers |
| Protect / Unlock PDF | `qpdf` | Add user password or remove password (prompts user for password, then deletes password message) |
| OCR PDF | OCRmyPDF | Adds invisible searchable text layer to scanned PDFs |

## 4. Telegram UX and Interaction Design

### Zero-Command Single-File Flow
- User forwards or uploads a file with no command required.
- Bot detects the format and replies directly to that message with a concise caption (`report.docx · 1.4 MB`) and a compact inline keyboard (2 to 3 buttons per row).
- Example menus:
  - `.docx`: `[To PDF]` `[To MD]` `[To TXT]` `[To HTML]` `[To ODT]` `[Add to Merge]`
  - `.pdf`: `[To Word]` `[To JPG]` `[Compress]` `[Split]` `[OCR]` `[More tools]`
  - `.jpg` / `.png` / `.heic`: `[To PDF]` `[To PNG/JPG]` `[To WEBP]` `[Compress]`
  - `.xlsx`: `[To PDF]` `[To CSV]` `[To JSON]`
- Tapping `[More tools]` on a PDF edits the keyboard in place to show `[To Excel]`, `[To PPTX]`, `[To MD]`, `[Rotate]`, `[Protect]`, `[Unlock]`, `[Watermark]`, `[Back]`.

### Forwarded Albums (Media Groups)
- When a user forwards multiple images at once from a channel, Telegram emits separate messages sharing a `media_group_id`.
- Buffer messages by `media_group_id` in Redis for 1.2 seconds.
- After the debounce window expires, send a single reply: `Received 6 images. What would you like to do?` with `[Merge into 1 PDF]` `[Convert all to JPG]` `[Convert all to PNG]` `[Convert all to WEBP]` `[Cancel]`.

### Multi-File Merge Queue
- Users can tap `[Add to Merge]` on any forwarded file or run `/merge`.
- While in merge mode, every forwarded file (PDF, image, or Office document) is appended to the user's Redis merge list.
- The bot maintains one editable status message listing the queued files in order with `[Merge N files to PDF]`, `[Remove last]`, `[Clear]`.
- Non-PDF files in the queue are automatically converted to PDF before merging.

### Callback Data Rules
- Telegram enforces a strict 64-byte UTF-8 limit on `callback_data`.
- Format all callback payloads compactly: `<action>:<short_id>:<param>` (for example, `cv:9a3f1c2b:pdf` or `cm:9a3f1c2b:ebook`).
- Never embed filenames, paths, or long Telegram `file_id` strings in `callback_data`. Store them in Redis keyed by `short_id`.

### Clean Chat Hygiene
- Never spam multiple messages per conversion.
- Edit the inline menu message to show status (`Queued...` -> `Converting...` -> `Uploading...`).
- Send the converted file replying to the user's original forwarded message, with a clean filename (`<original_stem>.<target_ext>`) and a one-line caption showing original size, output size, and elapsed seconds.
- Delete the status message once the output file is delivered.
- For password prompts (`/protect` or `/unlock`), delete the user's password message immediately after reading it so the password does not remain in chat history.

## 5. Performance, Security, and Reliability Rules

- **Local Bot API Server (`--local` mode)**: Mount the Bot API data volume into both `telegram-bot-api` and `worker` containers. When `getFile` returns a local path inside the mounted volume, read directly from disk instead of downloading over HTTP.
- **Fallback mode**: Support standard Telegram Bot API seamlessly when `USE_LOCAL_BOT_API=false` (with a clear user message if a forwarded file exceeds 20 MB in standard mode).
- **Non-blocking async bot**: Never run LibreOffice, Ghostscript, Pandoc, PyMuPDF, or OCR inside the `aiogram` process. All conversions run in Celery workers.
- **MIME verification**: Validate files with `python-magic` (libmagic) plus extension fallback. Reject unsupported or corrupted files with a clear, friendly message.
- **Filename sanitization**: Strip directory separators, null bytes, and control characters from incoming filenames before touching disk.
- **Guaranteed temp cleanup**: Create `/tmp/bot_jobs/<job_id>/` per task and delete it in `finally`. Also schedule a Celery Beat cleanup job every 15 minutes to delete any orphaned directories older than 30 minutes.
- **Timeouts and limits**:
  - Soft task timeout: 120 seconds (300 seconds for OCR).
  - Hard task timeout: 150 seconds (330 seconds for OCR).
  - Per-user concurrency cap: max 2 active jobs at once (tracked in Redis).
  - Rate limit: max 15 requests per minute per user.
- **No silent truncation or corrupted outputs**: Verify every output file exists, is non-empty (`> 0` bytes), and passes a quick sanity check (for PDFs, verify it opens cleanly in PyMuPDF) before uploading to Telegram.

## 6. Repository Structure

```text
telegram-doc-bot/
├── docker-compose.yml
├── Dockerfile
├── .env.example
├── pyproject.toml
├── README.md
├── KNOWLEDGE_BASE.md
├── src/
│   ├── config.py                # Pydantic settings (env validation)
│   ├── shared/
│   │   ├── redis_store.py       # Job metadata, merge queues, rate limits, media group buffer
│   │   ├── mime_detector.py     # Real MIME + extension detection and routing map
│   │   ├── file_utils.py        # Safe filenames, temp job dirs, local API path resolver
│   │   └── schemas.py           # Typed Pydantic models for jobs, files, and results
│   ├── converters/
│   │   ├── base.py              # BaseConverter interface + ConverterRegistry
│   │   ├── gotenberg.py         # Office/HTML/URL -> PDF via Gotenberg HTTP API
│   │   ├── pdf_tools.py         # PyMuPDF, qpdf, Ghostscript (merge, split, compress, etc.)
│   │   ├── pdf_export.py        # PDF -> DOCX, XLSX, CSV, PPTX, JPG/PNG, MD, TXT, PDF/A
│   │   ├── ocr.py               # Scanned PDF detection + OCRmyPDF wrapper
│   │   ├── pandoc.py            # Interchangeable markup/doc conversions
│   │   ├── spreadsheet.py       # XLSX/ODS/CSV/TSV/JSON conversions
│   │   └── image.py             # Pillow + pillow-heif + img2pdf conversions
│   ├── workers/
│   │   ├── celery_app.py        # Celery config, queues (fast, heavy_ocr), beat schedule
│   │   └── tasks.py             # Conversion tasks, Telegram upload, progress updates, cleanup
│   └── bot/
│       ├── main.py              # aiogram entrypoint (supports Local Bot API server)
│       ├── keyboards.py         # Dynamic inline keyboards with <= 64-byte callback data
│       ├── middlewares.py       # Rate limiting, logging, error boundary
│       └── handlers/
│           ├── start.py         # /start, /help, /formats
│           ├── files.py         # Document, photo, URL, and media-group debouncer
│           ├── callbacks.py     # Inline button routing (convert, compress, split, more)
│           └── merge.py         # Multi-file merge mode handlers
└── tests/
    ├── conftest.py              # Sample fixture generators (DOCX, PDF, XLSX, JPG, MD, HTML)
    ├── test_mime_detector.py
    ├── test_keyboards.py        # Asserts every callback_data <= 64 bytes
    ├── test_converters.py       # End-to-end tests for each converter module
    └── test_file_utils.py       # Path traversal sanitization and cleanup tests
```

## 7. Environment Variables (`.env.example`)

```env
BOT_TOKEN=your_telegram_bot_token
USE_LOCAL_BOT_API=true
LOCAL_BOT_API_URL=http://telegram-bot-api:8081
TELEGRAM_API_ID=your_api_id
TELEGRAM_API_HASH=your_api_hash
TELEGRAM_LOCAL_FILES_DIR=/var/lib/telegram-bot-api

REDIS_URL=redis://redis:6379/0
GOTENBERG_URL=http://gotenberg:3000

MAX_FILE_SIZE_MB=2000
MAX_CONCURRENT_JOBS_PER_USER=2
JOB_TEMP_DIR=/tmp/bot_jobs
FILE_METADATA_TTL_SECONDS=1800
LOG_LEVEL=INFO
```

## 8. Acceptance Criteria

1. Forwarding a DOCX, XLSX, PPTX, JPG, PNG, HEIC, HTML, or MD file from a Telegram channel triggers a single inline menu within 500 ms with only valid target formats.
2. Forwarding an album of multiple photos triggers one grouped menu (never N separate replies) and merges them into a single ordered PDF on one tap.
3. Forwarding a PDF offers conversion (Word, Excel, PowerPoint, JPG, PNG, Markdown, TXT, PDF/A) and utilities (Merge, Split, Compress, Rotate, Protect, Unlock, Watermark, OCR).
4. Every generated `callback_data` string is strictly `<= 64` bytes.
5. Conversions never block the `aiogram` event loop; all heavy processing runs in Celery workers with separate `fast` and `heavy_ocr` queues.
6. Temporary job directories are deleted after every job, whether it succeeds or fails.
7. `docker compose config`, `ruff check .`, and `pytest` all pass cleanly.
