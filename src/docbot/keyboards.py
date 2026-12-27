from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from docbot.formats import IMAGES, actions, extension

LABELS = {
    "pdf": "PDF",
    "docx": "Word",
    "xlsx": "Excel",
    "pptx": "Slides (visual)",
    "compress": "Compress",
    "split": "Split pages",
    "extract": "Select / reorder pages",
    "rotate": "Rotate 90°",
    "numbers": "Page numbers",
    "watermark": "Watermark",
    "protect": "Set password",
    "unlock": "Unlock with password",
    "ocr": "Searchable OCR",
    "pdfa": "Archive PDF/A-2",
    "images": "Extract images",
}


def keyboard(key: str, names: list[str], page: int = 0) -> InlineKeyboardMarkup:
    if len(names) > 1:
        choices = (
            ["pdf", "merge", "jpg", "png", "webp"]
            if all(extension(name) in IMAGES for name in names)
            else ["pdf", "merge"]
        )
    else:
        choices = actions(names[0])
    visible = choices[page * 8 : (page + 1) * 8]
    buttons = [
        InlineKeyboardButton(
            text=(
                "Merge to PDF"
                if action == "merge"
                else "Separate PDFs"
                if action == "pdf" and len(names) > 1
                else LABELS.get(action, action.upper())
            ),
            callback_data=f"cv:{key}:{action}",
        )
        for action in visible
    ]
    rows = [buttons[index : index + 2] for index in range(0, len(buttons), 2)]
    navigation = []
    if page:
        navigation.append(InlineKeyboardButton(text="‹ Back", callback_data=f"pg:{key}:{page - 1}"))
    if len(choices) > (page + 1) * 8:
        navigation.append(
            InlineKeyboardButton(text="More tools ›", callback_data=f"pg:{key}:{page + 1}")
        )
    if navigation:
        rows.append(navigation)
    if len(names) == 1 and ("pdf" in actions(names[0]) or extension(names[0]) == "pdf"):
        rows.append([InlineKeyboardButton(text="Add to merge", callback_data=f"add:{key}:0")])
    rows.append([InlineKeyboardButton(text="Dismiss", callback_data=f"dismiss:{key}:0")])
    return InlineKeyboardMarkup(inline_keyboard=rows)
