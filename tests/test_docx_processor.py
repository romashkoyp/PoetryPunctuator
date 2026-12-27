'''Unit and round-trip tests for formatting-preserving .docx and .txt processing.'''

from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Pt

from app.core.docx_processor import (
    export_text_to_docx,
    process_docx_file,
    process_txt_file,
    resolve_output_path,
)
from app.core.engine import CorrectionResult, build_diff_spans


class FakePunctEngine:
    model_name = 'fake-test'
    display_name = 'Fake Test Engine'

    def correct_text(self, text: str, mode: str = 'full', capitalize_lines: bool = False) -> CorrectionResult:
        # Simple deterministic punctuation: add comma after 'снегом', period at end
        corrected = text.replace('снегом\n', 'снегом,\n')
        if corrected and corrected[-1] not in '.!?':
            corrected = corrected + '.'
        spans, added, replaced, removed = build_diff_spans(text, corrected)
        return CorrectionResult(
            text=corrected,
            spans=spans,
            added_count=added,
            replaced_count=replaced,
            removed_count=removed,
            elapsed_ms=1.2,
            words_ok=True,
            lines_ok=True,
        )


def test_docx_preserves_formatting_skips_title_and_date(tmp_path: Path):
    src = tmp_path / 'bereza.docx'
    doc = Document()

    title_p = doc.add_paragraph()
    title_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    tr = title_p.add_run('Берёза')
    tr.bold = True
    tr.font.name = 'Times New Roman'
    tr.font.size = Pt(16)

    doc.add_paragraph('')

    p1 = doc.add_paragraph()
    r1 = p1.add_run('Белая ')
    r1.font.name = 'Georgia'
    r1.font.size = Pt(12)
    r2 = p1.add_run('берёза')
    r2.italic = True
    r2.font.name = 'Georgia'
    r2.font.size = Pt(12)

    p2 = doc.add_paragraph()
    r3 = p2.add_run('Принакрылась снегом')
    r3.font.name = 'Georgia'
    r3.bold = True

    p3 = doc.add_paragraph()
    r4 = p3.add_run('Точно серебром')
    r4.font.name = 'Georgia'

    doc.add_paragraph('')
    date_p = doc.add_paragraph()
    date_p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    dr = date_p.add_run('1913 г.')
    dr.italic = True

    doc.save(str(src))

    engine = FakePunctEngine()
    res = process_docx_file(src, engine)
    out = Path(res.output_path)

    assert out.exists()
    assert out.name == 'bereza_punctuated.docx'
    assert res.poem_count == 1
    assert res.skipped_blocks == 2

    # Original file must remain untouched
    orig_check = Document(str(src))
    assert orig_check.paragraphs[3].text == 'Принакрылась снегом'
    assert orig_check.paragraphs[4].text == 'Точно серебром'

    # Output must keep formatting and update punctuation
    out_doc = Document(str(out))
    assert out_doc.paragraphs[0].text == 'Берёза'  # no trailing period added
    assert out_doc.paragraphs[0].runs[0].bold is True
    assert out_doc.paragraphs[2].runs[1].italic is True
    assert out_doc.paragraphs[3].text == 'Принакрылась снегом,'
    assert out_doc.paragraphs[3].runs[0].bold is True
    assert out_doc.paragraphs[3].runs[0].font.name == 'Georgia'
    assert out_doc.paragraphs[4].text == 'Точно серебром.'
    assert out_doc.paragraphs[6].text == '1913 г.'  # date untouched
    assert out_doc.paragraphs[6].runs[0].italic is True


def test_resolve_output_path_never_overwrites(tmp_path: Path):
    src = tmp_path / 'stihi.docx'
    src.write_bytes(b'dummy')
    p1 = resolve_output_path(src)
    assert p1.name == 'stihi_punctuated.docx'
    p1.write_bytes(b'first')
    p2 = resolve_output_path(src)
    assert p2.name == 'stihi_punctuated_2.docx'


def test_txt_processing_and_export_docx(tmp_path: Path):
    src = tmp_path / 'poem.txt'
    src.write_text('Берёза\n\nПринакрылась снегом\nТочно серебром\n', encoding='utf-8')
    res = process_txt_file(src, FakePunctEngine())
    out = Path(res.output_path)
    assert out.name == 'poem_punctuated.txt'
    content = out.read_text(encoding='utf-8')
    assert content.startswith('Берёза\n\n')
    assert 'снегом,\n' in content
    assert 'серебром.' in content

    exported = tmp_path / 'exported.docx'
    export_text_to_docx('Строка раз.\nСтрока два.', exported)
    assert exported.exists()
    doc = Document(str(exported))
    assert doc.paragraphs[0].text == 'Строка раз.'
    assert doc.paragraphs[1].text == 'Строка два.'


def test_build_diff_spans_added_replaced_removed_and_typography():
    orig = 'Белая берёза - точно \"серебро\"…\n***\nПривет! мир?'
    corr = 'Белая берёза — точно «серебро»...\n***\nПривет, мир'
    spans, added, replaced, removed = build_diff_spans(orig, corr)

    assert ''.join(sp['text'] for sp in spans if sp['type'] != 'removed') == corr
    assert replaced >= 1
    assert removed >= 1
    assert any(sp['type'] == 'removed' for sp in spans)
    assert any('***' in sp['text'] for sp in spans)

    # Pure addition
    s2, a2, r2, d2 = build_diff_spans('Принакрылась снегом', 'Принакрылась снегом,')
    assert ''.join(sp['text'] for sp in s2 if sp['type'] != 'removed') == 'Принакрылась снегом,'
    assert (a2, r2, d2) == (1, 0, 0)
    assert any(sp['type'] == 'added' and sp['text'] == ',' for sp in s2)


def test_process_file_include_diff_toggle(tmp_path: Path):
    src = tmp_path / 'multi.txt'
    content = 'Берёза\n\nПринакрылась снегом\nБелым\n***\nТочно серебром\n'
    src.write_text(content, encoding='utf-8')

    res_no_diff = process_txt_file(src, FakePunctEngine(), include_diff=False)
    assert res_no_diff.original_text == ''
    assert res_no_diff.corrected_text == ''
    assert res_no_diff.spans == []

    res_diff = process_txt_file(src, FakePunctEngine(), include_diff=True)
    assert res_diff.original_text == content
    assert '***' in res_diff.corrected_text
    assert 'снегом,' in res_diff.corrected_text
    assert 'серебром.' in res_diff.corrected_text
    assert res_diff.added_count >= 2
    assert any(sp['type'] == 'added' for sp in res_diff.spans)
    assert (
        ''.join(sp['text'] for sp in res_diff.spans if sp['type'] != 'removed')
        == res_diff.corrected_text
    )

    doc_src = tmp_path / 'single.docx'
    doc = Document()
    doc.add_paragraph('Принакрылась снегом')
    doc.add_paragraph('Точно серебром')
    doc.save(str(doc_src))

    docx_diff = process_docx_file(doc_src, FakePunctEngine(), include_diff=True)
    assert docx_diff.original_text == 'Принакрылась снегом\nТочно серебром'
    assert docx_diff.corrected_text == 'Принакрылась снегом,\nТочно серебром.'
    assert docx_diff.added_count >= 2
    assert (
        ''.join(sp['text'] for sp in docx_diff.spans if sp['type'] != 'removed')
        == docx_diff.corrected_text
    )
