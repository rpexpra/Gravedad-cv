from __future__ import annotations

import io
from pathlib import Path
from typing import Tuple

from docx import Document
from pypdf import PdfReader

SUPPORTED_EXTENSIONS = {".pdf", ".docx", ".txt"}


def extract_text_from_upload(filename: str, content: bytes) -> Tuple[str, str]:
    """Extrae texto limpio de archivos PDF, Word (.docx) o TXT."""
    ext = Path(filename or "").suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        raise ValueError(
            "Formato no compatible. Sube un archivo en PDF (.pdf), Word (.docx) o texto (.txt)."
        )

    if ext == ".pdf":
        text = _extract_pdf(content)
    elif ext == ".docx":
        text = _extract_docx(content)
    else:
        text = _extract_txt(content)

    clean = _normalize_text(text)
    if not clean:
        raise ValueError(
            "No se pudo extraer texto del archivo. Si es un PDF escaneado como imagen, "
            "súbelo en formato Word (.docx) o PDF con texto seleccionable."
        )
    return clean, ext


def _extract_pdf(content: bytes) -> str:
    reader = PdfReader(io.BytesIO(content))
    pages = []
    for page in reader.pages:
        try:
            page_text = page.extract_text() or ""
        except Exception:
            page_text = ""
        if page_text.strip():
            pages.append(page_text)
    return "\n\n".join(pages)


def _extract_docx(content: bytes) -> str:
    doc = Document(io.BytesIO(content))
    blocks = []

    for para in doc.paragraphs:
        txt = para.text.strip()
        if txt:
            blocks.append(txt)

    # Muchos CVs en Word usan tablas para organizar columnas o encabezados
    seen_cells = set()
    for table in doc.tables:
        for row in table.rows:
            row_texts = []
            for cell in row.cells:
                cell_key = id(cell._tc)
                if cell_key in seen_cells:
                    continue
                seen_cells.add(cell_key)
                cell_text = " ".join(
                    p.text.strip() for p in cell.paragraphs if p.text.strip()
                )
                if cell_text:
                    row_texts.append(cell_text)
            if row_texts:
                blocks.append(" | ".join(row_texts))

    return "\n".join(blocks)


def _extract_txt(content: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-8", "latin-1", "cp1252"):
        try:
            return content.decode(encoding)
        except UnicodeDecodeError:
            continue
    return content.decode("utf-8", errors="ignore")


def _normalize_text(text: str) -> str:
    lines = []
    for raw_line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        line = " ".join(raw_line.split())
        lines.append(line)
    # Colapsar más de 2 saltos seguidos
    result_lines = []
    empty_count = 0
    for line in lines:
        if not line:
            empty_count += 1
            if empty_count <= 1:
                result_lines.append("")
        else:
            empty_count = 0
            result_lines.append(line)
    return "\n".join(result_lines).strip()
