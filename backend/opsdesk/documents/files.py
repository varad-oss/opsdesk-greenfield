"""Bounded, content-addressed document storage. Client filenames are display metadata only."""

import hashlib
import io
import os
import re
import shutil
import subprocess  # nosec B404
import tempfile
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from threading import Lock

import pypdfium2 as pdfium
from PIL import Image
from pypdf import PdfReader

from opsdesk.core.config import get_settings
from opsdesk.core.errors import ProblemError
from opsdesk.documents.schemas import Mime

MAX_BYTES = 10 * 1024 * 1024
MAX_PAGES = 12
MAX_PIXELS = 16_000_000
PDF_LOCK = Lock()  # PDFium is not thread-safe.


@dataclass
class Pages:
    text: list[str]
    scanned: bool = False
    created: date | None = None
    has_producer: bool = False


def display_name(filename: str | None) -> str:
    name = re.split(r"[/\\]", filename or "")[-1]
    return "".join(c for c in name if c.isprintable()).strip(". ")[:128] or "document"


def _reader(raw: bytes) -> PdfReader:
    reader = PdfReader(io.BytesIO(raw))
    if reader.is_encrypted or not 1 <= len(reader.pages) <= MAX_PAGES:
        raise ProblemError("unsupported_document", detail="Use an unlocked PDF of 1 to 12 pages.")
    return reader


def inspect_file(raw: bytes, declared: str | None) -> Mime:
    if not 0 < len(raw) <= MAX_BYTES:
        raise ProblemError("unsupported_document")
    mime: Mime
    try:
        if raw.startswith(b"%PDF-"):
            mime = "application/pdf"
            _reader(raw)
        else:
            with Image.open(io.BytesIO(raw), formats=["PNG", "JPEG"]) as image:
                if image.width * image.height > MAX_PIXELS or getattr(image, "n_frames", 1) != 1:
                    raise ProblemError("unsupported_document")
                mime = "image/png" if image.format == "PNG" else "image/jpeg"
                image.verify()
            with Image.open(io.BytesIO(raw)) as image:
                image.load()
    except ProblemError:
        raise
    except Exception as exc:
        raise ProblemError("unsupported_document") from exc
    if declared not in (mime, None, "", "application/octet-stream"):
        raise ProblemError("unsupported_document", detail="The supplied file type does not match its content.")
    return mime


def _path(agency: str, digest: str) -> Path:
    if not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise ProblemError("unsupported_document")
    root = get_settings().file_store_dir.resolve()
    folder = root / hashlib.sha256(agency.encode()).hexdigest()
    path = folder / digest
    if folder.is_symlink() or path.is_symlink() or not path.resolve().is_relative_to(root):
        raise ProblemError("unsupported_document")
    return path


def store(agency: str, digest: str, raw: bytes) -> None:
    path = _path(agency, digest)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temp:
        try:
            temp.write(raw)
            temp.close()
            os.replace(temp.name, path)
        finally:
            temp.close()
            Path(temp.name).unlink(missing_ok=True)


def read(agency: str, digest: str) -> bytes:
    try:
        with _path(agency, digest).open("rb") as stream:
            raw = stream.read(MAX_BYTES + 1)
    except OSError as exc:
        raise ProblemError("upstream_unavailable", detail="Document storage is unavailable.") from exc
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ProblemError("upstream_unavailable", detail="Stored document failed its integrity check.")
    return raw


def _ocr(image: Image.Image) -> str:
    program = shutil.which("tesseract")
    if not program:
        raise ProblemError("upstream_unavailable", detail="Scan reader unavailable. Upload a PDF with selectable text.")
    stream = io.BytesIO()
    image.convert("RGB").save(stream, format="PNG")
    # Only re-encoded pixels cross the process boundary. Neither a filename nor document text is an argument.
    output = subprocess.run(  # noqa: S603  # nosec B603
        [program, "stdin", "stdout", "-l", "eng"], input=stream.getvalue(), capture_output=True, timeout=10, check=True
    )
    text = output.stdout.decode("utf-8").strip()
    if not text:
        raise ProblemError("unsupported_document", detail="No readable text. Upload a clearer copy.")
    return text


def _scan_pdf(raw: bytes, index: int) -> str:
    with PDF_LOCK, pdfium.PdfDocument(raw) as doc:
        page = doc[index]
        width, height = page.get_size()
        scale = min(2.0, 3000 / max(width, height))
        bitmap = page.render(scale=scale)
        try:
            pixels = bitmap.to_pil().copy()
        finally:
            bitmap.close()
            page.close()
    return _ocr(pixels)


def pages(raw: bytes, mime: Mime) -> Pages:
    try:
        if mime != "application/pdf":
            with Image.open(io.BytesIO(raw)) as image:
                return Pages([_ocr(image)], scanned=True)
        reader = _reader(raw)
        result = Pages([])
        metadata = reader.metadata
        if metadata:
            result.has_producer = bool(metadata.producer)
            try:
                created = metadata.creation_date
                result.created = created.date() if created else None
            except (ValueError, TypeError, OverflowError):
                pass
        for index, page in enumerate(reader.pages):
            text = (page.extract_text() or "").strip()
            if not text:
                text = _scan_pdf(raw, index)
                result.scanned = True
            if len(text) > 32000:
                raise ProblemError("unsupported_document", detail="Page text exceeds the analysis limit.")
            result.text.append(text)
        return result
    except ProblemError:
        raise
    except (subprocess.SubprocessError, OSError) as exc:
        raise ProblemError("upstream_unavailable", detail="Scan reader could not read this file.") from exc
    except Exception as exc:
        raise ProblemError("unsupported_document", detail="This file could not be read.") from exc
