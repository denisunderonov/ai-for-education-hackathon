
"""Extract text from supported learning documents for LearnLoop AI.

Supported formats: PDF, DOCX, PPTX, TXT and Markdown (MD).
The parser does not execute document content or interpret it as instructions.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

SUPPORTED_EXTENSIONS = {".pdf", ".docx", ".pptx", ".txt", ".md", ".markdown"}
MAX_FILE_SIZE_BYTES = 20 * 1024 * 1024  # 20 MB MVP limit


class DocumentParserError(Exception):
    """Raised when a document cannot be safely or meaningfully extracted."""


def _read_text_file(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError as exc:
        raise DocumentParserError(
            f"Cannot decode {path.name} as UTF-8. Save the file using UTF-8 encoding."
        ) from exc
    except OSError as exc:
        raise DocumentParserError(f"Cannot read {path.name}: {exc}") from exc


def _extract_markdown_sections(text: str) -> list[dict[str, str]]:
    """Split Markdown into H1 sections without splitting fenced code blocks."""
    lines = text.splitlines(keepends=True)
    sections: list[dict[str, str]] = []

    current_lines: list[str] = []
    current_type = "preamble"
    section_number = 0

    fence_char: str | None = None
    fence_length = 0

    def save_section() -> None:
        nonlocal current_lines, current_type, section_number

        section_text = "".join(current_lines).strip()

        if not section_text:
            current_lines = []
            return

        if current_type == "preamble":
            section_id = "preamble"
        elif current_type == "heading":
            section_number += 1
            section_id = f"section_{section_number}"
        else:
            section_id = "document_1"

        sections.append({
            "section_id": section_id,
            "section_type": current_type,
            "text": section_text,
        })

        current_lines = []

    for line in lines:
        stripped = line.lstrip()

        # Track fenced code blocks: ``` or ~~~.
        if fence_char is not None:
            current_lines.append(line)

            closing_fence = fence_char * fence_length

            if (
                stripped.startswith(closing_fence)
                and not stripped.startswith(
                    fence_char * (fence_length + 1)
                )
                and not stripped[len(closing_fence):].strip()
            ):
                fence_char = None
                fence_length = 0

            continue

        if stripped.startswith("```") or stripped.startswith("~~~"):
            marker = stripped[0]
            marker_length = len(stripped) - len(stripped.lstrip(marker))

            if marker_length >= 3:
                fence_char = marker
                fence_length = marker_length
                current_lines.append(line)
                continue

        # Only H1 headings outside code blocks start a new section.
        if line.startswith("# ") or line.startswith("#\t"):
            save_section()
            current_type = "heading"

        current_lines.append(line)

    save_section()

    # If no H1 headings were found, preserve the original document section.
    if sections and not any(
        section["section_type"] == "heading"
        for section in sections
    ):
        sections[0]["section_id"] = "document_1"
        sections[0]["section_type"] = "document"

    return sections


def _extract_pdf(path: Path) -> list[dict[str, str]]:
    try:
        from pypdf import PdfReader
    except ImportError as exc:  # pragma: no cover - environment-specific
        raise DocumentParserError(
            "PDF support is unavailable. Install pypdf."
        ) from exc

    try:
        reader = PdfReader(str(path), strict=False)

        if reader.is_encrypted:
            try:
                result = reader.decrypt("")
            except Exception:
                result = 0

            if not result:
                raise DocumentParserError(
                    "The PDF is encrypted and requires a password."
                )

        sections = []

        for index, page in enumerate(reader.pages, start=1):
            try:
                text = page.extract_text() or ""
            except Exception as exc:
                raise DocumentParserError(
                    f"Cannot extract text from PDF page {index}: {exc}"
                ) from exc

            if text.strip():
                sections.append({
                    "section_id": f"page_{index}",
                    "section_type": "page",
                    "text": text.strip(),
                })

        return sections

    except DocumentParserError:
        raise
    except Exception as exc:
        raise DocumentParserError(
            f"Cannot parse PDF file {path.name}: {exc}"
        ) from exc


def _extract_docx(path: Path) -> list[dict[str, str]]:
    try:
        from docx import Document
        from docx.table import Table
        from docx.text.paragraph import Paragraph
    except ImportError as exc:  # pragma: no cover
        raise DocumentParserError(
            "DOCX support is unavailable. Install python-docx."
        ) from exc

    try:
        document = Document(str(path))
        parts: list[str] = []

        for block in document.iter_inner_content():
            if isinstance(block, Paragraph):
                if block.text.strip():
                    parts.append(block.text)
            elif isinstance(block, Table):
                for row in block.rows:
                    cells = [cell.text.strip() for cell in row.cells]
                    if any(cells):
                        parts.append(" | ".join(cells))

        text = "\n".join(parts).strip()

        return (
            [{
                "section_id": "document_1",
                "section_type": "document",
                "text": text,
            }]
            if text else []
        )

    except Exception as exc:
        raise DocumentParserError(
            f"Cannot parse DOCX file {path.name}: {exc}"
        ) from exc


def _extract_pptx(path: Path) -> list[dict[str, str]]:
    try:
        from pptx import Presentation
    except ImportError as exc:  # pragma: no cover
        raise DocumentParserError(
            "PPTX support is unavailable. Install python-pptx."
        ) from exc

    try:
        presentation = Presentation(str(path))
        sections = []

        for slide_number, slide in enumerate(
            presentation.slides, start=1
        ):
            parts: list[str] = []

            for shape in slide.shapes:
                if (
                    getattr(shape, "has_text_frame", False)
                    and shape.text.strip()
                ):
                    parts.append(shape.text.strip())

                if getattr(shape, "has_table", False):
                    for row in shape.table.rows:
                        cells = [
                            cell.text.strip() for cell in row.cells
                        ]

                        if any(cells):
                            parts.append(" | ".join(cells))

            text = "\n".join(parts).strip()

            if text:
                sections.append({
                    "section_id": f"slide_{slide_number}",
                    "section_type": "slide",
                    "text": text,
                })

        return sections

    except Exception as exc:
        raise DocumentParserError(
            f"Cannot parse PPTX file {path.name}: {exc}"
        ) from exc


def extract_document(
    input_path: str | Path,
    output_path: str | Path | None = None
) -> dict[str, Any]:
    """Extract a supported document and optionally write extracted.json.

    Returns a versioned object containing source metadata, section-level text,
    and a combined text field for downstream AI analysis.
    """
    path = Path(input_path).expanduser()

    if not path.exists():
        raise DocumentParserError(
            f"Input file does not exist: {path}"
        )

    if not path.is_file():
        raise DocumentParserError(
            f"Input path is not a file: {path}"
        )

    suffix = path.suffix.lower()

    if suffix not in SUPPORTED_EXTENSIONS:
        supported = ", ".join(
            sorted(ext.lstrip(".") for ext in SUPPORTED_EXTENSIONS)
        )

        raise DocumentParserError(
            f"Unsupported file format '{suffix or '[no extension]'}'. "
            f"Supported: {supported}."
        )

    try:
        size = path.stat().st_size
    except OSError as exc:
        raise DocumentParserError(
            f"Cannot access input file: {exc}"
        ) from exc

    if size > MAX_FILE_SIZE_BYTES:
        raise DocumentParserError(
            f"File exceeds the "
            f"{MAX_FILE_SIZE_BYTES // (1024 * 1024)} MB size limit."
        )

    # TXT and Markdown processing.
    if suffix in {".txt", ".md", ".markdown"}:
        text = _read_text_file(path).strip()

        if suffix in {".md", ".markdown"}:
            sections = _extract_markdown_sections(text)
        else:
            sections = (
                [{
                    "section_id": "document_1",
                    "section_type": "document",
                    "text": text,
                }]
                if text else []
            )

    elif suffix == ".pdf":
        sections = _extract_pdf(path)

    elif suffix == ".docx":
        sections = _extract_docx(path)

    else:  # .pptx
        sections = _extract_pptx(path)

    combined_text = "\n\n".join(
        section["text"] for section in sections
    ).strip()

    if not combined_text:
        raise DocumentParserError(
            "No extractable text found. The document may be empty, "
            "image-only, or scanned. OCR is not included in the MVP parser."
        )

    result: dict[str, Any] = {
        "schema_version": "1.1",
        "source_document": path.name,
        "source_format": suffix.lstrip("."),
        "text": combined_text,
        "sections": sections,
        "metadata": {
            "character_count": len(combined_text),
            "section_count": len(sections),
        },
    }

    if output_path is not None:
        destination = Path(output_path).expanduser()

        try:
            destination.parent.mkdir(
                parents=True,
                exist_ok=True
            )

            destination.write_text(
                json.dumps(result, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )

        except OSError as exc:
            raise DocumentParserError(
                f"Cannot write extracted output to {destination}: {exc}"
            ) from exc

    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Extract text from a LearnLoop-supported document."
    )

    parser.add_argument(
        "--input",
        required=True,
        help="Path to PDF, DOCX, PPTX, TXT or MD file"
    )

    parser.add_argument(
        "--output",
        default="output/extracted.json",
        help="Output JSON path"
    )

    args = parser.parse_args(argv)

    try:
        result = extract_document(args.input, args.output)

    except DocumentParserError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        print("STATUS: FAILED")
        return 1

    print("LEARNLOOP DOCUMENT EXTRACTION")
    print(
        f"SOURCE: {result['source_document']} "
        f"({result['source_format']})"
    )
    print(f"SECTIONS: {result['metadata']['section_count']}")
    print(f"CHARACTERS: {result['metadata']['character_count']}")
    print(f"OUTPUT: {args.output}")
    print("STATUS: SUCCESS")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
