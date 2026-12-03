"""Text extraction and page rasterization: Tesseract OCR, pypdf, and PyMuPDF."""
import io
import os
import subprocess
import tempfile
from pathlib import Path

from app.config import settings

_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp"}
_MAX_SCANNED_OCR_PAGES = 5


class OCRError(Exception):
    """Raised when text extraction or document rendering fails."""


def extract_image_text(image_path: str) -> str:
    """Run Tesseract OCR on an image file, return the extracted text."""
    try:
        proc = subprocess.run(
            [settings.tesseract_path, str(image_path), "stdout"],
            capture_output=True,
            text=True,
            timeout=120,
        )
    except FileNotFoundError as e:
        raise OCRError(f"Tesseract not found at {settings.tesseract_path}") from e
    except subprocess.TimeoutExpired as e:
        raise OCRError("Tesseract timed out after 120s") from e
    if proc.returncode != 0:
        raise OCRError(f"Tesseract failed: {proc.stderr[:500]}")
    return proc.stdout


def page_count(file_path: str) -> int:
    """Return total page count for a PDF or 1 for a supported image."""
    ext = Path(file_path).suffix.lower()
    if ext == ".pdf":
        import pymupdf

        try:
            with pymupdf.open(file_path) as doc:
                return len(doc)
        except Exception as e:
            raise OCRError(f"Failed to open PDF: {e}") from e
    if ext in _IMAGE_EXTS:
        return 1
    raise OCRError(f"Unsupported file type: {ext}")


def render_document_page_png(
    file_path: str, page_index: int = 0, dpi: int = 160
) -> tuple[bytes, int]:
    """Render page `page_index` of a PDF or image to PNG bytes, returning (png, total_pages)."""
    if page_index < 0:
        raise ValueError("page must be >= 0")

    ext = Path(file_path).suffix.lower()
    if ext == ".pdf":
        import pymupdf

        try:
            with pymupdf.open(file_path) as doc:
                total = len(doc)
                if page_index >= total:
                    raise ValueError(f"page {page_index} out of range (0..{max(total - 1, 0)})")
                pix = doc[page_index].get_pixmap(dpi=dpi, alpha=False)
                return pix.tobytes("png"), total
        except ValueError:
            raise
        except Exception as e:
            raise OCRError(f"Failed to render PDF page: {e}") from e

    if ext in _IMAGE_EXTS:
        if page_index != 0:
            raise ValueError(f"page {page_index} out of range (0..0)")
        from PIL import Image

        try:
            with Image.open(file_path) as im:
                rgb = im.convert("RGB")
                rgb.thumbnail((2048, 2048))
                buf = io.BytesIO()
                rgb.save(buf, format="PNG")
                return buf.getvalue(), 1
        except Exception as e:
            raise OCRError(f"Failed to render image: {e}") from e

    raise OCRError(f"Unsupported file type: {ext}")


def _extract_pdf(file_path: str) -> tuple[str, bool]:
    from pypdf import PdfReader

    reader = PdfReader(file_path)
    pages = [page.extract_text() or "" for page in reader.pages]
    text = "\n".join(pages).strip()
    if text:
        return text, False

    if not reader.pages:
        raise OCRError("PDF has no pages.")

    import pymupdf

    ocr_pages: list[str] = []
    try:
        with pymupdf.open(file_path) as doc:
            limit = min(len(doc), _MAX_SCANNED_OCR_PAGES)
            for idx in range(limit):
                pix = doc[idx].get_pixmap(dpi=200, alpha=False)
                fd, tmp_png = tempfile.mkstemp(suffix=".png")
                try:
                    with os.fdopen(fd, "wb") as fh:
                        fh.write(pix.tobytes("png"))
                    page_text = extract_image_text(tmp_png).strip()
                    if page_text:
                        ocr_pages.append(page_text)
                finally:
                    try:
                        os.unlink(tmp_png)
                    except OSError:
                        pass
    except OCRError:
        raise
    except Exception as e:
        raise OCRError(f"Failed to rasterize scanned PDF: {e}") from e

    combined = "\n".join(ocr_pages).strip()
    if not combined:
        raise OCRError("PDF contains no embedded text and OCR yielded no readable text.")
    return combined, True


def extract_document(file_path: str) -> tuple[str, bool]:
    """Extract text from an uploaded document (PDF or image), returning (text, is_scanned_pdf)."""
    ext = Path(file_path).suffix.lower()
    if ext == ".pdf":
        return _extract_pdf(file_path)
    if ext in _IMAGE_EXTS:
        return extract_image_text(file_path), False
    raise OCRError(f"Unsupported file type: {ext}")


def extract_document_text(file_path: str) -> str:
    """Extract text from an uploaded document (PDF or image)."""
    text, _ = extract_document(file_path)
    return text
