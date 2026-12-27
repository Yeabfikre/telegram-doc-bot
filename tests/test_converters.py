import csv
import json
import zipfile

import pymupdf
import pytest
from openpyxl import load_workbook
from PIL import Image
from pptx import Presentation

from docbot.config import Settings
from docbot.converters import convert, page_indices


@pytest.fixture
def config():
    return Settings(_env_file=None)


@pytest.fixture
def pdf(tmp_path):
    path = tmp_path / "input.pdf"
    with pymupdf.open() as doc:
        for text in ["Hello document", "Second page"]:
            page = doc.new_page()
            page.insert_text((72, 72), text)
        doc.save(path)
    return path


def test_pdf_text_preserves_pages(pdf, tmp_path, config):
    result = convert([pdf], "txt", {}, tmp_path, config)
    assert "Hello document" in result.read_text()
    assert "Second page" in result.read_text()


def test_split_and_image_export(pdf, tmp_path, config):
    split = convert([pdf], "split", {}, tmp_path, config)
    with zipfile.ZipFile(split) as archive:
        assert len(archive.namelist()) == 2
        for name in archive.namelist():
            with pymupdf.open(stream=archive.read(name), filetype="pdf") as doc:
                assert len(doc) == 1
    images = convert([pdf], "png", {}, tmp_path, config)
    with zipfile.ZipFile(images) as archive:
        assert len(archive.namelist()) == 2


def test_pdf_password_roundtrip(pdf, tmp_path, config):
    protected = convert([pdf], "protect", {"password": "test-password"}, tmp_path, config)
    with pymupdf.open(protected) as doc:
        assert doc.needs_pass
    with pytest.raises(ValueError, match="correct password"):
        convert([protected], "unlock", {"password": "incorrect"}, tmp_path, config)
    unlocked = convert([protected], "unlock", {"password": "test-password"}, tmp_path, config)
    with pymupdf.open(unlocked) as doc:
        assert not doc.needs_pass
        assert len(doc) == 2


def test_rotate_and_reorder(pdf, tmp_path, config):
    rotated = convert([pdf], "rotate", {}, tmp_path, config)
    with pymupdf.open(rotated) as doc:
        assert all(page.rotation == 90 for page in doc)
    reordered = convert([pdf], "extract", {"pages": "2,1,2"}, tmp_path, config)
    with pymupdf.open(reordered) as doc:
        assert len(doc) == 3
        assert "Second page" in doc[0].get_text()


def test_merge_mixed_pdf_image(pdf, tmp_path, config):
    image = tmp_path / "picture.png"
    Image.new("RGB", (64, 64), "red").save(image)
    merged = convert([pdf, image], "merge", {}, tmp_path, config)
    with pymupdf.open(merged) as doc:
        assert len(doc) == 3


def test_image_alpha_flattens_to_white(tmp_path, config):
    source = tmp_path / "transparent.png"
    Image.new("RGBA", (20, 20), (0, 0, 0, 0)).save(source)
    output = convert([source], "jpg", {}, tmp_path, config)
    with Image.open(output) as image:
        assert image.getpixel((10, 10)) == (255, 255, 255)


def test_csv_xlsx_json_preserves_unicode_and_disables_formulas(tmp_path, config):
    source = tmp_path / "data.csv"
    with source.open("w", encoding="utf-8", newline="") as stream:
        csv.writer(stream).writerows([["name", "value"], ["አማርኛ", "=1+1"]])
    workbook = convert([source], "xlsx", {}, tmp_path, config)
    book = load_workbook(workbook)
    assert book.active["B2"].data_type == "s"
    assert book.active["A2"].value == "አማርኛ"
    book.close()
    output = convert([workbook], "json", {}, tmp_path, config)
    assert json.loads(output.read_text(encoding="utf-8"))["Sheet1"][1][0] == "አማርኛ"


def test_multisheet_export_returns_every_sheet(tmp_path, config):
    from openpyxl import Workbook

    source = tmp_path / "sheets.xlsx"
    book = Workbook()
    book.active.append(["first"])
    book.create_sheet("Second").append(["second"])
    book.save(source)
    output = convert([source], "csv", {}, tmp_path, config)
    with zipfile.ZipFile(output) as archive:
        assert len(archive.namelist()) == 2
        assert b"second" in archive.read(archive.namelist()[1])


def test_visual_slides(pdf, tmp_path, config):
    result = convert([pdf], "pptx", {}, tmp_path, config)
    slides = Presentation(result)
    assert len(slides.slides) == 2
    assert len(slides.slides[0].shapes) == 1


@pytest.mark.parametrize("value", ["0", "3", "2-1", "1-3", "1-2-3", "abc"])
def test_page_ranges_reject_invalid(value):
    with pytest.raises(ValueError):
        page_indices(value, 2)


def test_ocr_recommended_for_scans(tmp_path, config):
    path = tmp_path / "scan.pdf"
    with pymupdf.open() as doc:
        doc.new_page()
        doc.save(path)
    with pytest.raises(ValueError, match="OCR"):
        convert([path], "txt", {}, tmp_path, config)


def test_free_profile_rejects_disabled_tools_and_large_page_counts(pdf, tmp_path, config):
    free = config.model_copy(update={"disabled_actions": "ocr,pdfa", "max_pdf_pages": 1})
    with pytest.raises(ValueError, match="unavailable"):
        convert([pdf], "ocr", {}, tmp_path, free)
    with pytest.raises(ValueError, match="1 PDF pages"):
        convert([pdf], "txt", {}, tmp_path, free)


def test_free_profile_merge_limit_is_enforced(pdf, tmp_path, config):
    free = config.model_copy(update={"max_merge_files": 1})
    with pytest.raises(ValueError, match="at most 1 files"):
        convert([pdf, pdf], "merge", {}, tmp_path, free)


def test_existing_pdf_batch_can_return_separate_pdfs(pdf, tmp_path, config):
    output = convert([pdf, pdf], "pdf", {}, tmp_path, config)
    assert pdf.exists()
    with zipfile.ZipFile(output) as archive:
        assert len(archive.namelist()) == 2
        for name in archive.namelist():
            with pymupdf.open(stream=archive.read(name), filetype="pdf") as document:
                assert len(document) == 2
