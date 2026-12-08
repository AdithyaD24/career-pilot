"""The user's resume, kept as plain text for "Tailor resume".

Only text is stored: a file (PDF, Word or text) is read once into text, which the user
checks and saves. Files are untrusted, so reading them is bounded: size, pages and the
amount of decompressed data.
"""

import html
import io
import logging
import re
import zipfile

from pypdf import PdfReader
from pypdf.errors import PyPdfError
from sqlalchemy.orm import Session

from app.core.errors import BadRequestError
from app.db.base import utcnow
from app.models import User
from app.schemas.user import RESUME_MAX_CHARS

logger = logging.getLogger(__name__)

MAX_FILE_BYTES = 2 * 1024 * 1024
MAX_PDF_PAGES = 10
MAX_DOCX_XML_BYTES = 5 * 1024 * 1024

UNREADABLE = "Couldn't read text from that file. Copy the text from your resume and paste it instead."


def get_text(user: User) -> str:
    return user.resume_text or ""


def save_text(db: Session, user: User, text: str) -> User:
    """Save the resume; an empty text removes it."""
    text = _tidy(text)
    user.resume_text = text or None
    user.resume_updated_at = utcnow() if text else None
    db.commit()
    db.refresh(user)
    return user


def _tidy(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\x00", "")
    text = re.sub(r"[ \t\f\v]+", " ", text)
    text = re.sub(r" ?\n ?", "\n", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _pdf_text(data: bytes) -> str:
    reader = PdfReader(io.BytesIO(data))
    if reader.is_encrypted:
        raise BadRequestError(
            "That PDF is password-protected. Save a copy without a password, or paste the text."
        )
    return "\n".join(page.extract_text() or "" for page in reader.pages[:MAX_PDF_PAGES])


def _docx_text(data: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(data)) as archive, archive.open("word/document.xml") as document:
        xml = document.read(MAX_DOCX_XML_BYTES + 1)  # read at most this much: a zip can expand hugely
    if len(xml) > MAX_DOCX_XML_BYTES:
        raise BadRequestError("That document is too large. Paste the text of your resume instead.")
    markup = xml.decode("utf-8", errors="replace")
    markup = re.sub(r"</w:p>|<w:br\s*/>|<w:cr\s*/>", "\n", markup)
    markup = re.sub(r"<w:tab\s*/>", " ", markup)
    return html.unescape(re.sub(r"<[^>]+>", "", markup))


def extract_text(filename: str, data: bytes) -> str:
    """Read the text of a resume file (PDF, DOCX, TXT or MD). Nothing is saved."""
    if len(data) > MAX_FILE_BYTES:
        raise BadRequestError("The file is larger than 2 MB. Paste the text of your resume instead.")
    name = filename.lower()
    try:
        if name.endswith(".pdf") or data.startswith(b"%PDF"):
            text = _pdf_text(data)
        elif name.endswith(".docx"):
            text = _docx_text(data)
        elif name.endswith((".txt", ".md")):
            text = data.decode("utf-8-sig", errors="replace")
        else:
            raise BadRequestError("Use a PDF, Word (.docx) or text file.")
    except BadRequestError:
        raise
    except (PyPdfError, zipfile.BadZipFile, KeyError, ValueError, OSError, RecursionError) as exc:
        logger.info("Resume file could not be read: %s", exc)
        raise BadRequestError(UNREADABLE) from None
    text = _tidy(text)
    if len(text) < 30:
        # Usually a scanned resume (an image): there is no text to read.
        raise BadRequestError(UNREADABLE)
    return text[:RESUME_MAX_CHARS]
