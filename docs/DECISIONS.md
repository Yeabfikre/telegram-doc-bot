# Architecture decisions

- Python 3.12, aiogram 3, Redis metadata and Celery workers. CPU and subprocess work
  never runs in the bot event loop.
- Dedicated engines: Gotenberg/LibreOffice for Office PDF rendering, Pandoc for
  document interchange, PyMuPDF for PDF work, Pillow/img2pdf for images.
- Private chats only in v0.1. Forwarded files are ordinary attachments; source
  channel membership is not required. Telegram protected-content restrictions apply.
- Default to standard Bot API for easy setup. Optional local API profile enables
  large files with a shared read-only download volume.
- Application containers use UID/GID 101 to match the aiogram local API image's
  cache owner. This lets non-root workers read files in its private directories.
- Short-lived metadata, random callback identifiers, owner checks, atomic Redis
  admission, and isolated temporary workspaces. No file contents in logs.
- PDF-to-PPTX is explicitly visual (one image per slide). Table extraction is for
  actual tables. Scanned PDF text extraction needs OCR. No fidelity guarantees.
- URL rendering and SVG are deferred until resource fetches can be isolated safely.
- Password removal requires the supplied password and uses ordinary library
  authentication; no password recovery or guessing.
