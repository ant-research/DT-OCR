"""Normalize EXIF and render one PDF page at a time into a private workspace."""

import math
from pathlib import Path
from threading import RLock

from PIL import Image, ImageOps, UnidentifiedImageError

SUFFIXES = {".png", ".jpg", ".jpeg", ".bmp", ".webp", ".tif", ".tiff", ".pdf"}
# PDFium operations, including resource release, must not execute concurrently.
_PDF_LOCK = RLock()


def check_size(width, height, config):
    if width < 1 or height < 1 or width * height > config.max_pixels:
        raise ValueError(f"Page dimensions {width}x{height} exceed the configured pixel limit")


def _render_pdf(source, folder, config):
    import pypdfium2 as pdfium

    scale = config.dpi / 72
    try:
        with _PDF_LOCK:
            document = pdfium.PdfDocument(source)
        try:
            with _PDF_LOCK:
                count = len(document)
            if count < 1 or count > config.max_pages:
                raise ValueError(f"Expected 1 to {config.max_pages} pages, got {count}")
            for index in range(count):
                path = folder / f"page_{index + 1:04d}.png"
                with _PDF_LOCK:
                    page = document[index]
                    try:
                        w, h = page.get_size()
                        check_size(math.ceil(w * scale), math.ceil(h * scale), config)
                        bitmap = page.render(scale=scale)
                        try:
                            bitmap.to_pil().save(path)
                        finally:
                            bitmap.close()
                    finally:
                        page.close()
                yield path
        finally:
            with _PDF_LOCK:
                document.close()
    except pdfium.PdfiumError as exc:
        raise ValueError("Unreadable or encrypted PDF") from exc


def render(source: Path, folder: Path, config):
    if source.suffix.lower() not in SUFFIXES:
        raise ValueError(f"Unsupported file extension: {source.suffix}")
    if source.suffix.lower() == ".pdf":
        yield from _render_pdf(source, folder, config)
        return
    try:
        with Image.open(source, formats=("JPEG", "PNG", "WEBP", "BMP", "TIFF")) as image:
            count = getattr(image, "n_frames", 1)
            if count > config.max_pages:
                raise ValueError("Image has too many frames")
            for i in range(count):
                image.seek(i)
                check_size(*image.size, config)
                frame = ImageOps.exif_transpose(image)
                if "A" in frame.getbands() or "transparency" in frame.info:
                    rgba = frame.convert("RGBA")
                    frame = Image.new("RGB", rgba.size, "white")
                    frame.paste(rgba, mask=rgba.getchannel("A"))
                path = folder / f"page_{i + 1:04d}.png"
                frame.convert("RGB").save(path)
                yield path
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError) as exc:
        raise ValueError("Invalid, unreadable or oversized image") from exc
