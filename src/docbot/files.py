import re
import subprocess
from pathlib import Path


def safe_name(value: str) -> str:
    value = re.split(r"[/\\]", value)[-1]
    value = re.sub(r'[\x00-\x1f\x7f<>:"|?*]', "_", value).strip(" .")
    return (value[:180] or "document")


def local_path(value: str, root: Path) -> Path:
    path = Path(value).resolve()
    if not path.is_relative_to(root.resolve()) or not path.is_file():
        raise ValueError("Telegram returned an invalid local file path")
    return path


def run(*args: str, timeout: int = 100) -> None:
    try:
        subprocess.run(args, check=True, capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        raise ValueError("This document took too long. Try a smaller file.") from exc
    except subprocess.CalledProcessError as exc:
        # Converter stderr may contain document contents or passwords; don't expose it.
        raise ValueError("The converter could not read this document.") from exc


def verify(path: Path) -> None:
    if not path.is_file() or path.stat().st_size == 0:
        raise ValueError("The converter produced an empty result")
    if path.suffix == ".pdf":
        import pymupdf

        with pymupdf.open(path) as doc:
            if doc.page_count == 0:
                raise ValueError("The PDF has no pages")
