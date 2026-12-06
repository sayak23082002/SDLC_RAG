"""Universal multi-format file parser that normalizes binary/office documents into structured Markdown.

Supported formats:
  - .md, .txt (UTF-8 / Latin-1 text)
  - .pdf (Page-indexed Markdown sections via pypdf)
  - .docx (Heading-style-aware Markdown + tables via python-docx)
  - .pptx (Slide-titled Markdown + speaker notes + tables via python-pptx)
  - .xlsx, .xls (Sheet-titled Markdown pipe tables via pandas/openpyxl)
  - .csv (Markdown pipe table via csv)
"""
from __future__ import annotations

import csv
import io
from pathlib import Path

SUPPORTED_EXTENSIONS = {".md", ".txt", ".pdf", ".docx", ".pptx", ".xlsx", ".xls", ".csv"}


def _rows_to_markdown_table(rows: list[list[str]]) -> str:
    """Convert a 2D list of strings into a clean Markdown pipe table so chunking.py keeps it structured."""
    cleaned = [[str(cell or "").replace("\n", " ").replace("|", "\\|").strip() for cell in row] for row in rows]
    cleaned = [row for row in cleaned if any(row)]
    if not cleaned:
        return ""
    width = max(len(r) for r in cleaned)
    padded = [r + [""] * (width - len(r)) for r in cleaned]
    header = "| " + " | ".join(padded[0]) + " |"
    separator = "| " + " | ".join(["---"] * width) + " |"
    body = ["| " + " | ".join(r) + " |" for r in padded[1:]]
    return "\n".join([header, separator] + body)


def convert_file_to_markdown(filename: str, raw_bytes: bytes, title: str | None = None) -> str:
    """Convert any supported uploaded file's bytes into heading-structured Markdown text."""
    ext = Path(filename).suffix.lower()
    doc_title = title or Path(filename).stem
    if ext not in SUPPORTED_EXTENSIONS:
        raise ValueError(f"Unsupported file extension {ext!r}. Allowed: {sorted(SUPPORTED_EXTENSIONS)}")

    # 1. Native Markdown (.md)
    if ext == ".md":
        return raw_bytes.decode("utf-8-sig", errors="replace")

    # 2. Plain Text (.txt)
    if ext == ".txt":
        body = raw_bytes.decode("utf-8-sig", errors="replace")
        return f"# {doc_title}\n\n{body}"

    # 3. PDF Documents (.pdf) -> Page-level H2 sections for provenance
    if ext == ".pdf":
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(raw_bytes))
        sections = [f"# {doc_title}"]
        for idx, page in enumerate(reader.pages, start=1):
            page_text = (page.extract_text() or "").strip()
            if page_text:
                sections.append(f"## Page {idx}\n\n{page_text}")
        return "\n\n".join(sections)

    # 4. Microsoft Word (.docx) -> Preserves Heading 1..6 styles and Word tables
    if ext == ".docx":
        import docx

        doc = docx.Document(io.BytesIO(raw_bytes))
        sections = [f"# {doc_title}"]
        for para in doc.paragraphs:
            text = para.text.strip()
            if not text:
                continue
            style_name = (para.style.name if para.style else "").lower()
            if style_name.startswith("heading"):
                parts = style_name.split()
                level = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 2
                level = max(1, min(6, level))
                sections.append(f"{'#' * level} {text}")
            else:
                sections.append(text)

        for t_idx, table in enumerate(doc.tables, start=1):
            rows = [[cell.text.strip() for cell in row.cells] for row in table.rows]
            md_table = _rows_to_markdown_table(rows)
            if md_table:
                sections.append(f"### Table {t_idx}\n\n{md_table}")
        return "\n\n".join(sections)

    # 5. Microsoft PowerPoint (.pptx) -> Slide-level H2 sections + tables + notes
    if ext == ".pptx":
        from pptx import Presentation

        prs = Presentation(io.BytesIO(raw_bytes))
        sections = [f"# {doc_title}"]
        for s_idx, slide in enumerate(prs.slides, start=1):
            slide_title = (
                slide.shapes.title.text.strip()
                if getattr(slide.shapes, "title", None) and slide.shapes.title.text
                else f"Slide {s_idx}"
            )
            slide_lines = [f"## Slide {s_idx}: {slide_title}"]
            for shape in slide.shapes:
                if getattr(shape, "has_text_frame", False) and shape != getattr(slide.shapes, "title", None):
                    txt = shape.text_frame.text.strip()
                    if txt:
                        slide_lines.append(txt)
                if getattr(shape, "has_table", False):
                    rows = [[c.text.strip() for c in r.cells] for r in shape.table.rows]
                    md_table = _rows_to_markdown_table(rows)
                    if md_table:
                        slide_lines.append(md_table)
            if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
                notes = slide.notes_slide.notes_text_frame.text.strip()
                if notes:
                    slide_lines.append(f"### Speaker Notes\n{notes}")
            sections.append("\n\n".join(slide_lines))
        return "\n\n".join(sections)

    # 6. CSV Files (.csv) -> Markdown Pipe Table
    if ext == ".csv":
        decoded = raw_bytes.decode("utf-8-sig", errors="replace")
        rows = list(csv.reader(io.StringIO(decoded)))
        md_table = _rows_to_markdown_table(rows)
        return f"# {doc_title}\n\n## Data Table\n\n{md_table}"

    # 7. Microsoft Excel (.xlsx, .xls) -> Sheet-level H2 sections with Markdown tables
    if ext in {".xlsx", ".xls"}:
        import pandas as pd

        excel = pd.ExcelFile(io.BytesIO(raw_bytes))
        sections = [f"# {doc_title}"]
        for sheet_name in excel.sheet_names:
            df = excel.parse(sheet_name).fillna("")
            if df.empty:
                continue
            rows = [list(map(str, df.columns))] + df.astype(str).values.tolist()
            md_table = _rows_to_markdown_table(rows)
            if md_table:
                sections.append(f"## Sheet: {sheet_name}\n\n{md_table}")
        return "\n\n".join(sections)

    raise ValueError(f"Unhandled file extension: {ext}")