import pymupdf
import pytest

from docbot.files import local_path, safe_name, verify
from docbot.formats import actions
from docbot.keyboards import keyboard


@pytest.mark.parametrize(
    "name",
    ["report.pdf", "doc.docx", "photo.heic", "data.xlsx", "book.epub", "slides.ppt", "notes.md"],
)
def test_menus_are_compact_and_offer_only_valid_targets(name):
    for page in range(3):
        markup = keyboard("1234abcd", [name], page)
        for row in markup.inline_keyboard:
            for button in row:
                assert len(button.callback_data.encode()) <= 64
                kind, _, action = button.callback_data.split(":")
                if kind == "cv":
                    assert action in actions(name)


@pytest.mark.parametrize("name", ["../../test.pdf", "C:\\Windows\\test.pdf", "test\x00.pdf"])
def test_filename_cannot_escape_workspace(name):
    result = safe_name(name)
    assert "/" not in result and "\\" not in result and "\x00" not in result


def test_local_path_confined_to_shared_volume(tmp_path):
    root = tmp_path / "volume"
    root.mkdir()
    inside = root / "file.pdf"
    inside.touch()
    outside = tmp_path / "outside.pdf"
    outside.touch()
    assert local_path(str(inside), root) == inside.resolve()
    with pytest.raises(ValueError):
        local_path(str(outside), root)


def test_empty_and_corrupt_pdf_rejected(tmp_path):
    path = tmp_path / "empty.pdf"
    path.touch()
    with pytest.raises(ValueError):
        verify(path)
    path.write_bytes(b"not a pdf")
    with pytest.raises(pymupdf.FileDataError):
        verify(path)


def test_forwarded_office_batch_offers_separate_pdfs_and_merge():
    menu = keyboard("1234abcd", ["chapter-one.pptx", "chapter-two.pptx"])
    buttons = [button for row in menu.inline_keyboard for button in row]
    assert any(
        button.text == "Separate PDFs" and button.callback_data.endswith(":pdf")
        for button in buttons
    )
    assert any(button.callback_data.endswith(":merge") for button in buttons)
