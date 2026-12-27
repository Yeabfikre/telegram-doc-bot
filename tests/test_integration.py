import os
import shutil

import pytest
from PIL import Image

from docbot.config import Settings
from docbot.converters import convert

pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_INTEGRATION") != "1", reason="Set RUN_INTEGRATION=1 with engines running"
)


def test_gotenberg_html_pdf(tmp_path):
    source = tmp_path / "index.html"
    source.write_text("<html><body><h1>Integration document</h1></body></html>")
    output = convert([source], "pdf", {}, tmp_path, Settings())
    assert output.stat().st_size > 0


def test_pandoc_markdown_docx(tmp_path):
    if not shutil.which("pandoc"):
        pytest.skip("Pandoc not installed")
    source = tmp_path / "notes.md"
    source.write_text("# Integration document\n\nHello.")
    output = convert([source], "docx", {}, tmp_path, Settings())
    assert output.stat().st_size > 0


def test_ghostscript_and_ocr(tmp_path):
    if not all(shutil.which(binary) for binary in ["gs", "ocrmypdf"]):
        pytest.skip("Ghostscript/OCRmyPDF not installed")
    image = tmp_path / "scan.png"
    Image.new("RGB", (500, 500), "white").save(image)
    pdf = convert([image], "pdf", {}, tmp_path, Settings())
    for action in ["compress", "ocr", "pdfa"]:
        result = convert([pdf], action, {}, tmp_path, Settings())
        assert result.stat().st_size > 0
