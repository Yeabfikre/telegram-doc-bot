from pathlib import Path

IMAGES = {"jpg", "png", "webp", "heic", "heif", "tiff", "bmp"}
OFFICE = {"doc", "docx", "odt", "rtf", "xls", "xlsx", "ods", "csv", "ppt", "pptx", "odp"}
MARKUP = {"docx", "odt", "rtf", "md", "html", "epub", "txt"}
SHEETS = {"xls", "xlsx", "ods", "csv", "tsv"}
PANDOC_READ = {"txt": "markdown", "md": "markdown"}
PANDOC_WRITE = {"txt": "plain", "md": "gfm"}
PDF_ACTIONS = [
    "docx",
    "jpg",
    "png",
    "txt",
    "md",
    "xlsx",
    "csv",
    "pptx",
    "images",
    "compress",
    "split",
    "extract",
    "rotate",
    "numbers",
    "watermark",
    "protect",
    "unlock",
    "ocr",
    "pdfa",
]


def extension(name: str) -> str:
    ext = Path(name).suffix.lower().lstrip(".")
    return {"jpeg": "jpg", "tif": "tiff", "htm": "html", "markdown": "md"}.get(ext, ext)


def actions(name: str) -> list[str]:
    ext = extension(name)
    if ext == "pdf":
        return PDF_ACTIONS.copy()
    if ext in IMAGES:
        return ["pdf", *sorted(IMAGES - {"heic", "heif", ext})]
    if ext in SHEETS:
        return ["pdf", *sorted({"xlsx", "ods", "csv", "tsv", "json"} - {ext})]
    if ext in MARKUP:
        return ["pdf", *sorted(MARKUP - {ext})]
    if ext in OFFICE:
        return ["pdf"]
    return []
