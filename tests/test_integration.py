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


@pytest.mark.parametrize("target", ["odt", "epub", "rtf", "html", "txt"])
def test_pandoc_document_outputs(tmp_path, target):
    if not shutil.which("pandoc"):
        pytest.skip("Pandoc not installed")
    source = tmp_path / "notes.md"
    source.write_text("# Integration document\n\nHello.")
    output = convert([source], target, {}, tmp_path, Settings())
    assert output.stat().st_size > 0


def test_office_pdf_and_rtf_interchange(tmp_path):
    if not all(shutil.which(binary) for binary in ["pandoc", "libreoffice"]):
        pytest.skip("Office and Pandoc not installed")
    source = tmp_path / "notes.md"
    source.write_text("# Office document\n\nHello world.")
    config = Settings()
    docx = convert([source], "docx", {}, tmp_path, config)
    pdf = convert([docx], "pdf", {}, tmp_path, config)
    assert pdf.stat().st_size > 0
    rtf = convert([docx], "rtf", {}, tmp_path, config)
    output = convert([rtf], "txt", {}, tmp_path, config)
    assert "Hello world" in output.read_text()


def test_spreadsheet_ods_json_and_pdf(tmp_path):
    if not shutil.which("libreoffice"):
        pytest.skip("LibreOffice not installed")
    import json

    from openpyxl import Workbook

    source = tmp_path / "workbook.xlsx"
    book = Workbook()
    book.active.append(["name", "value"])
    book.active.append(["first", 1])
    book.create_sheet("Second").append(["second", 2])
    book.save(source)
    config = Settings()
    ods = convert([source], "ods", {}, tmp_path, config)
    data = convert([ods], "json", {}, tmp_path, config)
    assert len(json.loads(data.read_text())) == 2
    pdf = convert([source], "pdf", {}, tmp_path, config)
    assert pdf.stat().st_size > 0


def test_ghostscript_and_ocr(tmp_path):
    if not all(shutil.which(binary) for binary in ["gs", "ocrmypdf"]):
        pytest.skip("Ghostscript/OCRmyPDF not installed")
    image = tmp_path / "scan.png"
    Image.new("RGB", (500, 500), "white").save(image)
    pdf = convert([image], "pdf", {}, tmp_path, Settings())
    for action in ["compress", "ocr", "pdfa"]:
        result = convert([pdf], action, {}, tmp_path, Settings())
        assert result.stat().st_size > 0


@pytest.mark.parametrize("kind", ["md", "docx", "pptx"])
def test_free_profile_local_pdf_rendering(tmp_path, kind):
    if not shutil.which("libreoffice"):
        pytest.skip("LibreOffice not installed")
    config = Settings().model_copy(update={"pdf_render_engine": "libreoffice"})
    source = tmp_path / "free-host.md"
    source.write_text("# Free hosting\n\nSmall document conversion.")
    if kind == "docx":
        source = convert([source], "docx", {}, tmp_path, config)
    elif kind == "pptx":
        from pptx import Presentation

        source = tmp_path / "slides.pptx"
        slides = Presentation()
        slide = slides.slides.add_slide(slides.slide_layouts[0])
        slide.shapes.title.text = "Free hosting"
        slides.save(source)
    output = convert([source], "pdf", {}, tmp_path, config)
    assert output.stat().st_size > 0
