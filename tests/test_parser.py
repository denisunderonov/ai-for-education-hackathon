import json
from pathlib import Path

import pytest
from docx import Document
from pptx import Presentation
from pptx.util import Inches
from reportlab.pdfgen import canvas

from learnloop.core.parser import DocumentParserError, extract_document


def make_pdf(path: Path, text: str = "PDF learning material") -> None:
    pdf = canvas.Canvas(str(path))
    pdf.drawString(72, 740, text)
    pdf.save()


def make_docx(path: Path) -> None:
    doc = Document()
    doc.add_heading("Основы баз данных", level=1)
    doc.add_paragraph("Первичный ключ однозначно идентифицирует запись.")
    table = doc.add_table(rows=1, cols=2)
    table.cell(0, 0).text = "Поле"
    table.cell(0, 1).text = "Описание"
    doc.save(path)


def make_pptx(path: Path) -> None:
    presentation = Presentation()
    slide = presentation.slides.add_slide(presentation.slide_layouts[6])
    box = slide.shapes.add_textbox(Inches(1), Inches(1), Inches(6), Inches(1))
    box.text = "Слайд о реляционной модели"
    presentation.save(path)


def test_extracts_pdf(tmp_path):
    source = tmp_path / "material.pdf"
    make_pdf(source)
    result = extract_document(source)
    assert result["source_format"] == "pdf"
    assert "PDF learning material" in result["text"]
    assert result["sections"][0]["section_type"] == "page"


def test_extracts_docx_and_table(tmp_path):
    source = tmp_path / "material.docx"
    make_docx(source)
    result = extract_document(source)
    assert "Основы баз данных" in result["text"]
    assert "Первичный ключ" in result["text"]
    assert "Поле | Описание" in result["text"]


def test_docx_preserves_interleaved_paragraphs_and_tables(tmp_path):
    source = tmp_path / "ordered.docx"
    doc = Document()
    doc.add_paragraph("Введение")
    first = doc.add_table(rows=1, cols=2)
    first.cell(0, 0).text = "A"
    first.cell(0, 1).text = "B"
    doc.add_paragraph("Между таблицами")
    second = doc.add_table(rows=1, cols=2)
    second.cell(0, 0).text = "C"
    second.cell(0, 1).text = "D"
    doc.add_paragraph("Заключение")
    doc.save(source)

    result = extract_document(source)

    assert result["text"] == "Введение\nA | B\nМежду таблицами\nC | D\nЗаключение"
    assert result["sections"][0]["text"] == result["text"]


def test_extracts_pptx(tmp_path):
    source = tmp_path / "material.pptx"
    make_pptx(source)
    result = extract_document(source)
    assert "Слайд о реляционной модели" in result["text"]
    assert result["sections"][0]["section_id"] == "slide_1"


def test_extracts_txt(tmp_path):
    source = tmp_path / "material.txt"
    source.write_text("Текстовый учебный материал", encoding="utf-8")
    result = extract_document(source)
    assert result["source_format"] == "txt"
    assert result["text"] == "Текстовый учебный материал"


def test_extracts_markdown_preserving_structure(tmp_path):
    source = tmp_path / "material.md"
    markdown = "# Заголовок\n\n- Первый пункт\n- Второй пункт\n\n```python\nprint('hello')\n```"
    source.write_text(markdown, encoding="utf-8")
    result = extract_document(source)
    assert result["source_format"] == "md"
    assert result["text"] == markdown
    assert "```python" in result["text"]


def test_markdown_alias_extension_is_supported(tmp_path):
    source = tmp_path / "material.markdown"
    source.write_text("# Markdown", encoding="utf-8")
    assert extract_document(source)["text"] == "# Markdown"


def test_writes_valid_utf8_json_output(tmp_path):
    source = tmp_path / "material.md"
    output = tmp_path / "nested" / "extracted.json"
    source.write_text("# Обучение", encoding="utf-8")
    result = extract_document(source, output)
    saved = json.loads(output.read_text(encoding="utf-8"))
    assert saved == result
    assert saved["schema_version"] == "1.1"
    assert saved["metadata"]["character_count"] == len("# Обучение")


def test_missing_file_returns_clear_error(tmp_path):
    with pytest.raises(DocumentParserError, match="does not exist"):
        extract_document(tmp_path / "missing.txt")


def test_unsupported_format_returns_clear_error(tmp_path):
    source = tmp_path / "material.rtf"
    source.write_text("text", encoding="utf-8")
    with pytest.raises(DocumentParserError, match="Unsupported file format"):
        extract_document(source)


def test_empty_document_is_rejected(tmp_path):
    source = tmp_path / "empty.md"
    source.write_text("   ", encoding="utf-8")
    with pytest.raises(DocumentParserError, match="No extractable text"):
        extract_document(source)


def test_invalid_utf8_is_rejected(tmp_path):
    source = tmp_path / "bad.txt"
    source.write_bytes(b"\xff\xfe\xfa")
    with pytest.raises(DocumentParserError, match="UTF-8"):
        extract_document(source)


def test_output_contains_multiple_pdf_pages(tmp_path):
    source = tmp_path / "two_pages.pdf"
    pdf = canvas.Canvas(str(source))
    pdf.drawString(72, 740, "First page")
    pdf.showPage()
    pdf.drawString(72, 740, "Second page")
    pdf.save()
    result = extract_document(source)
    assert len(result["sections"]) == 2
    assert "Second page" in result["text"]



def test_markdown_is_split_by_h1_headings(tmp_path):
    source = tmp_path / "structured.md"
    markdown = (
        "Введение в материал.\n\n"
        "# Первая тема\n\n"
        "Текст первой темы.\n\n"
        "## Подтема\n\n"
        "Текст подтемы.\n\n"
        "# Вторая тема\n\n"
        "Текст второй темы."
    )
    source.write_text(markdown, encoding="utf-8")

    result = extract_document(source)

    assert result["text"] == markdown
    assert len(result["sections"]) == 3

    assert result["sections"][0]["section_id"] == "preamble"
    assert result["sections"][0]["section_type"] == "preamble"

    assert result["sections"][1]["section_id"] == "section_1"
    assert result["sections"][1]["section_type"] == "heading"
    assert "# Первая тема" in result["sections"][1]["text"]
    assert "## Подтема" in result["sections"][1]["text"]

    assert result["sections"][2]["section_id"] == "section_2"
    assert result["sections"][2]["section_type"] == "heading"
    assert "# Вторая тема" in result["sections"][2]["text"]


def test_markdown_preserves_preamble(tmp_path):
    source = tmp_path / "preamble.md"
    markdown = "Введение.\n\n# Первая тема\n\nОсновной текст."
    source.write_text(markdown, encoding="utf-8")

    result = extract_document(source)

    assert len(result["sections"]) == 2
    assert result["sections"][0]["section_type"] == "preamble"
    assert "Введение." in result["sections"][0]["text"]
    assert result["sections"][1]["section_type"] == "heading"


def test_markdown_without_h1_remains_document_section(tmp_path):
    source = tmp_path / "simple.md"
    markdown = "## Подзаголовок\n\nОбычный текст."
    source.write_text(markdown, encoding="utf-8")

    result = extract_document(source)

    assert len(result["sections"]) == 1
    assert result["sections"][0]["section_id"] == "document_1"
    assert result["sections"][0]["section_type"] == "document"
