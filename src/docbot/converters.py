import csv
import html
import json
import shutil
import zipfile
from pathlib import Path

import httpx
import img2pdf
import pymupdf
from PIL import Image, ImageOps
from pillow_heif import register_heif_opener
from pypandoc import get_pandoc_path

from docbot.config import Settings
from docbot.files import run, verify
from docbot.formats import IMAGES, OFFICE, PANDOC_READ, PANDOC_WRITE, SHEETS, extension

register_heif_opener()
Image.MAX_IMAGE_PIXELS = 60_000_000
MAX_PAGES = 500


def bundle(paths: list[Path], destination: Path) -> Path:
    if not paths:
        raise ValueError("No matching content found in this document")
    if len(paths) == 1:
        return paths[0]
    with zipfile.ZipFile(destination, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in paths:
            archive.write(path, path.name)
    return destination


def pandoc(source: Path, target: Path) -> Path:
    if extension(source.name) == "rtf":
        intermediate = target.parent / "rtf-import"
        intermediate.mkdir(exist_ok=True)
        profile = (intermediate / "profile").resolve().as_uri()
        run(
            "libreoffice",
            f"-env:UserInstallation={profile}",
            "--headless",
            "--convert-to",
            "docx",
            "--outdir",
            str(intermediate),
            str(source),
        )
        source = intermediate / f"{source.stem}.docx"
    source_format = PANDOC_READ.get(extension(source.name), extension(source.name))
    target_format = PANDOC_WRITE.get(extension(target.name), extension(target.name))
    # The bundled upstream build embeds data files. Debian's system build cannot
    # render DOCX/EPUB in sandbox mode even with an explicit reference document.
    binary = get_pandoc_path()
    run(
        binary,
        "--sandbox",
        "-f",
        source_format,
        "-t",
        target_format,
        str(source),
        "-o",
        str(target),
    )
    return target


def to_pdf(source: Path, target: Path, config: Settings) -> Path:
    ext = extension(source.name)
    if ext == "tsv":
        normalized = target.with_suffix(".xlsx")
        sheet_convert(source, normalized)
        source = normalized
        ext = "xlsx"
    if ext == "pdf":
        return source
    if ext in IMAGES:
        # Preserve original JPEG streams; normalize orientation for other image formats.
        if ext == "jpg":
            target.write_bytes(img2pdf.convert(str(source), rotation=img2pdf.Rotation.ifvalid))
        else:
            normalized = target.with_suffix(".normalized.png")
            with Image.open(source) as image:
                oriented = ImageOps.exif_transpose(image)
                background = Image.new("RGB", oriented.size, "white")
                if "A" in oriented.getbands():
                    background.paste(oriented, mask=oriented.getchannel("A"))
                else:
                    background.paste(oriented.convert("RGB"))
                background.save(normalized)
            target.write_bytes(img2pdf.convert(str(normalized)))
        return target
    if config.pdf_render_engine == "libreoffice":
        # The free profile avoids a separate, always-running Chromium/Gotenberg service.
        # Markup is imported semantically through DOCX; browser CSS is not preserved.
        if ext not in OFFICE:
            intermediate = target.with_suffix(".render.docx")
            pandoc(source, intermediate)
            source = intermediate
        output_dir = target.parent / "pdf-render"
        output_dir.mkdir(exist_ok=True)
        profile = (target.parent / "pdf-profile").resolve().as_uri()
        run(
            "libreoffice",
            f"-env:UserInstallation={profile}",
            "--headless",
            "--convert-to",
            "pdf",
            "--outdir",
            str(output_dir),
            str(source),
            timeout=90,
        )
        rendered_pdf = output_dir / f"{source.stem}.pdf"
        verify(rendered_pdf)
        rendered_pdf.replace(target)
        return target
    if ext not in OFFICE and ext != "html":
        rendered = target.with_suffix(".html")
        if ext == "txt":
            rendered.write_text(
                "<meta charset='utf-8'><pre>"
                + html.escape(source.read_text(encoding="utf-8"))
                + "</pre>",
                encoding="utf-8",
            )
        else:
            pandoc(source, rendered)
        source = rendered
    chromium = source.suffix.lower() in {".html", ".htm"}
    route = "chromium/convert/html" if chromium else "libreoffice/convert"
    with source.open("rb") as stream, httpx.Client(timeout=110) as client:
        response = client.post(
            f"{config.gotenberg_url}/forms/{route}",
            files={"files": ("index.html" if chromium else source.name, stream)},
        )
        response.raise_for_status()
        target.write_bytes(response.content)
    verify(target)
    return target


def image_convert(source: Path, target: Path) -> Path:
    with Image.open(source) as original:
        image = ImageOps.exif_transpose(original)
        if target.suffix in {".jpg", ".bmp"}:
            background = Image.new("RGB", image.size, "white")
            if "A" in image.getbands():
                background.paste(image, mask=image.getchannel("A"))
            else:
                background.paste(image.convert("RGB"))
            image = background
        image.save(target, quality=95, exif=b"")
    return target


def sheet_convert(source: Path, target: Path) -> Path:
    from openpyxl import Workbook, load_workbook

    ext = extension(source.name)
    if ext in {"xls", "ods"} or target.suffix == ".ods":
        out_dir = target.parent / "libreoffice"
        out_dir.mkdir(exist_ok=True)
        profile = (target.parent / "lo-profile").resolve().as_uri()
        source_for_export = source
        output_format = "xlsx" if ext in {"xls", "ods"} else "ods"
        if ext in {"csv", "tsv"}:
            source_for_export = target.parent / "sheet-import.xlsx"
            sheet_convert(source, source_for_export)
        run(
            "libreoffice",
            f"-env:UserInstallation={profile}",
            "--headless",
            "--convert-to",
            output_format,
            "--outdir",
            str(out_dir),
            str(source_for_export),
        )
        result = out_dir / (source_for_export.stem + f".{output_format}")
        if target.suffix == f".{output_format}":
            result.replace(target)
            return target
        return sheet_convert(result, target)
    sheets = []
    if ext == "xlsx":
        book = load_workbook(source, read_only=True, data_only=True)
        try:
            for sheet in book:
                sheets.append((sheet.title, list(sheet.values)))
        finally:
            book.close()
    else:
        with source.open(encoding="utf-8-sig", newline="") as stream:
            rows = list(csv.reader(stream, delimiter="\t" if ext == "tsv" else ","))
        sheets = [("Sheet1", rows)]
    if target.suffix == ".xlsx":
        book = Workbook()
        book.remove(book.active)
        for title, rows in sheets:
            sheet = book.create_sheet(title)
            for row in rows:
                sheet.append(list(row))
                # Treat uploaded text as data, never as executable Excel formulas.
                for cell in sheet[sheet.max_row]:
                    if isinstance(cell.value, str):
                        cell.data_type = "s"
        book.save(target)
    elif target.suffix == ".json":
        target.write_text(
            json.dumps(dict(sheets), ensure_ascii=False, default=str), encoding="utf-8"
        )
    else:
        paths = []
        for index, (_, rows) in enumerate(sheets, 1):
            path = target if len(sheets) == 1 else target.with_stem(f"{target.stem}-{index}")
            with path.open("w", encoding="utf-8-sig", newline="") as stream:
                writer = csv.writer(stream, delimiter="\t" if target.suffix == ".tsv" else ",")
                writer.writerows(rows)
            paths.append(path)
        return bundle(paths, target.with_suffix(".zip"))
    return target


def page_indices(value: str, total: int, maximum: int = MAX_PAGES) -> list[int]:
    pages = []
    for part in value.split(","):
        bounds = part.strip().split("-")
        if len(bounds) == 1:
            start = end = int(bounds[0])
        elif len(bounds) == 2:
            start, end = map(int, bounds)
        else:
            raise ValueError("Use page ranges such as 1-3,5")
        if not 1 <= start <= end <= total:
            raise ValueError(f"Page numbers must be between 1 and {total}")
        pages.extend(range(start - 1, end))
        if len(pages) > maximum:
            raise ValueError(f"Select at most {maximum} pages")
    return pages


def pdf_convert(
    source: Path, target: Path, action: str, options: dict, maximum: int = MAX_PAGES
) -> Path:
    with pymupdf.open(source) as doc:
        if doc.needs_pass and not doc.authenticate(options.get("password", "")):
            raise ValueError("This PDF needs its correct password. Use Unlock first.")
        if len(doc) > maximum:
            raise ValueError(f"This deployment supports up to {maximum} PDF pages per job")
        if action in {"txt", "md"}:
            text = "\n\n".join(page.get_text(sort=True) for page in doc)
            if not text.strip():
                raise ValueError("No text layer found. Run OCR first, then convert the result.")
            target.write_text(text, encoding="utf-8")
        elif action in {"jpg", "png", "split", "images"}:
            paths = []
            for index, page in enumerate(doc, 1):
                if action == "images":
                    for image_index, image in enumerate(page.get_images(), 1):
                        data = doc.extract_image(image[0])
                        path = target.with_name(f"image-{index}-{image_index}.{data['ext']}")
                        path.write_bytes(data["image"])
                        paths.append(path)
                    continue
                path = target.with_name(f"page-{index}.{action if action != 'split' else 'pdf'}")
                if action == "split":
                    with pymupdf.open() as part:
                        part.insert_pdf(doc, from_page=index - 1, to_page=index - 1)
                        part.save(path)
                else:
                    if page.rect.width * page.rect.height * (200 / 72) ** 2 > 60_000_000:
                        raise ValueError("A page is too large to render safely")
                    page.get_pixmap(dpi=200, alpha=False).save(path)
                paths.append(path)
            return bundle(paths, target.with_suffix(".zip"))
        elif action in {"rotate", "numbers", "watermark", "protect", "unlock", "extract"}:
            if action == "extract":
                doc.select(page_indices(options["pages"], len(doc), maximum))
            for index, page in enumerate(doc, 1):
                if action == "rotate":
                    page.set_rotation((page.rotation + 90) % 360)
                elif action == "numbers":
                    page.insert_text((page.rect.width / 2, page.rect.height - 24), str(index))
                elif action == "watermark":
                    page.insert_text(
                        (36, 50),
                        options["text"][:120],
                        fontsize=20,
                        fill_opacity=0.3,
                        color=(0.35, 0.35, 0.35),
                    )
            kwargs = {"garbage": 4, "deflate": True}
            if action == "protect":
                kwargs.update(
                    encryption=pymupdf.PDF_ENCRYPT_AES_256,
                    user_pw=options["password"],
                    owner_pw=options["password"],
                )
            doc.save(target, **kwargs)
        elif action == "pptx":
            from pptx import Presentation
            from pptx.util import Inches

            slides = Presentation()
            first = doc[0].rect
            slides.slide_width = Inches(first.width / 72)
            slides.slide_height = Inches(first.height / 72)
            for index, page in enumerate(doc):
                image = target.with_name(f"slide-{index}.png")
                page.get_pixmap(dpi=144).save(image)
                slide = slides.slides.add_slide(slides.slide_layouts[6])
                ratio = min(
                    slides.slide_width / page.rect.width, slides.slide_height / page.rect.height
                )
                width, height = int(page.rect.width * ratio), int(page.rect.height * ratio)
                slide.shapes.add_picture(
                    str(image),
                    (slides.slide_width - width) // 2,
                    (slides.slide_height - height) // 2,
                    width,
                    height,
                )
            slides.save(target)
        elif action in {"xlsx", "csv"}:
            import pdfplumber
            from openpyxl import Workbook

            book = Workbook()
            book.remove(book.active)
            paths = []
            with pdfplumber.open(source) as pdf:
                for page_index, page in enumerate(pdf.pages, 1):
                    for table_index, table in enumerate(page.extract_tables(), 1):
                        sheet = book.create_sheet(f"P{page_index} T{table_index}")
                        for row in table:
                            sheet.append(row)
                            for cell in sheet[sheet.max_row]:
                                if isinstance(cell.value, str):
                                    cell.data_type = "s"
                        if action == "csv":
                            path = target.with_name(f"table-{page_index}-{table_index}.csv")
                            with path.open("w", encoding="utf-8-sig", newline="") as stream:
                                csv.writer(stream).writerows(table)
                            paths.append(path)
            if not book.sheetnames:
                raise ValueError("No structured tables found. Try OCR for a scanned document.")
            if action == "csv":
                return bundle(paths, target.with_suffix(".zip"))
            book.save(target)
        elif action == "docx":
            from pdf2docx import Converter

            if not any(page.get_text().strip() for page in doc):
                raise ValueError("No text layer found. Run OCR first, then convert to Word.")
            converter = Converter(str(source))
            try:
                converter.convert(str(target))
            finally:
                converter.close()
        elif action == "compress":
            preset = options.get("preset", "ebook")
            if preset not in {"printer", "ebook", "screen"}:
                raise ValueError("Invalid compression preset")
            run(
                "gs",
                "-sDEVICE=pdfwrite",
                "-dCompatibilityLevel=1.7",
                f"-dPDFSETTINGS=/{preset}",
                "-dNOPAUSE",
                "-dBATCH",
                "-dSAFER",
                f"-sOutputFile={target}",
                str(source),
            )
            if target.stat().st_size >= source.stat().st_size:
                target.write_bytes(source.read_bytes())
        elif action in {"ocr", "pdfa"}:
            run(
                "ocrmypdf",
                "--skip-text",
                "--output-type",
                "pdfa-2" if action == "pdfa" else "pdf",
                "--jobs",
                "1",
                str(source),
                str(target),
                timeout=290,
            )
        else:
            raise ValueError("Unsupported PDF tool")
    return target


def convert(
    sources: list[Path], action: str, options: dict, directory: Path, config: Settings
) -> Path:
    if len(sources) > config.max_merge_files:
        raise ValueError(f"Use at most {config.max_merge_files} files per job")
    if action in {value.strip() for value in config.disabled_actions.split(",")}:
        raise ValueError("This tool is unavailable on the current hosting plan")
    if action == "merge":
        target = directory / "merged.pdf"
        with pymupdf.open() as merged:
            for index, source in enumerate(sources):
                path = to_pdf(source, directory / f"part-{index}.pdf", config)
                with pymupdf.open(path) as part:
                    if part.needs_pass:
                        raise ValueError("Unlock protected PDFs before merging")
                    if len(merged) + len(part) > config.max_pdf_pages:
                        raise ValueError(f"Merge supports up to {config.max_pdf_pages} pages")
                    merged.insert_pdf(part)
            merged.save(target)
    elif len(sources) > 1:
        outputs = []
        for index, source in enumerate(sources):
            sub = directory / f"batch-{index}"
            sub.mkdir()
            output = convert([source], action, options, sub, config)
            unique = directory / f"{index + 1}-{output.name}"
            output.replace(unique)
            outputs.append(unique)
        target = bundle(outputs, directory / "converted.zip")
    else:
        source = sources[0]
        ext = extension(source.name)
        suffix = (
            action
            if action
            in {
                "docx",
                "jpg",
                "png",
                "webp",
                "tiff",
                "bmp",
                "txt",
                "md",
                "html",
                "epub",
                "odt",
                "rtf",
                "xlsx",
                "ods",
                "csv",
                "tsv",
                "json",
                "pptx",
            }
            else "pdf"
        )
        target = directory / f"{source.stem}-converted.{suffix}"
        if action == "pdf":
            converted = to_pdf(source, target, config)
            if converted != target:
                shutil.copyfile(converted, target)
        elif ext == "pdf":
            target = pdf_convert(source, target, action, options, config.max_pdf_pages)
        elif ext in IMAGES:
            image_convert(source, target)
        elif ext in SHEETS:
            target = sheet_convert(source, target)
        else:
            pandoc(source, target)
    verify(target)
    if target.suffix == ".pdf":
        with pymupdf.open(target) as result:
            if len(result) > config.max_pdf_pages:
                raise ValueError(
                    f"The result exceeds this deployment's {config.max_pdf_pages}-page limit"
                )
    return target
