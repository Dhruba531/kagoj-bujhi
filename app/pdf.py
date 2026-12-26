"""Pictures of a PDF's pages, so the screen can show the paper itself."""

import base64
import io
from threading import Lock

import pypdfium2 as pdfium
from pypdfium2.raw import FORMTYPE_NONE

from .paper import PaperError

_lock = Lock()  # PDFium can't work in two threads at once


def _open(data: bytes) -> pdfium.PdfDocument:
    try:
        return pdfium.PdfDocument(data)
    except pdfium.PdfiumError as e:
        raise PaperError("locked" if "password" in str(e).lower() else "bad_file") from None


def page_count(data: bytes) -> int:
    with _lock, _open(data) as pdf:
        return len(pdf)


def flat(data: bytes) -> bytes:
    """A filled-in form as plain pages. Sarvam Vision doesn't see what someone typed into the boxes of a
    form, so it read a filled form as an empty one. Any other PDF is left as it is."""
    with _lock, _open(data) as pdf:
        if pdf.get_formtype() == FORMTYPE_NONE:
            return data
        try:
            pdf.init_forms()
            for page in pdf:
                page.flatten()
            out = io.BytesIO()
            pdf.save(out)
        except pdfium.PdfiumError:
            return data  # the pictures don't show the typed words either, so nothing private is left uncovered
    return out.getvalue()


def page_images(data: bytes) -> list[str | None]:
    """Each page as a JPEG data URL, or None for a damaged page: its text may still be readable."""
    images = []
    with _lock, _open(data) as pdf:
        long_side = 1500 if len(pdf) <= 4 else 1100  # keep long papers light on mobile data
        for n in range(len(pdf)):
            try:
                page = pdf[n]
                picture = page.render(scale=long_side / max(1, *page.get_size())).to_pil().convert("RGB")
            except (pdfium.PdfiumError, ValueError):
                images.append(None)
                continue
            out = io.BytesIO()
            picture.save(out, "JPEG", quality=78)
            images.append("data:image/jpeg;base64," + base64.b64encode(out.getvalue()).decode())
    return images
