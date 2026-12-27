'''Generate manual test files based on the cached Yesenin 1910-1915 Wikisource corpus.'''

from __future__ import annotations

import json
from pathlib import Path
import sys

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Pt

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from benchmark.metrics import perturb_draft, strip_all_punctuation

DATASET_PATH = ROOT / 'benchmark' / 'data' / 'yesenin_1910_1915.json'
OUT_DIR = ROOT / 'manual_tests'
BATCH_DIR = OUT_DIR / 'batch'


def _find_poem(poems: list[dict], substring: str, fallback_idx: int) -> dict:
    for p in poems:
        if substring.lower() in p['title'].lower():
            return p
    return poems[fallback_idx % len(poems)]


def _clean_title(title: str) -> str:
    return title.replace(' (Есенин)', '').strip()


def _lowercase_line_starts(text: str) -> str:
    lines: list[str] = []
    for line in text.split('\n'):
        if line:
            lines.append(line[0].lower() + line[1:])
        else:
            lines.append(line)
    return '\n'.join(lines)


def _add_styled_verse(doc: Document, text: str, font_name: str = 'Georgia', size_pt: int = 12, emphasize_every: int = 0) -> None:
    for line_idx, line in enumerate(text.split('\n')):
        p = doc.add_paragraph()
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(2 if line.strip() else 8)
        if not line:
            continue
        if emphasize_every and line_idx % emphasize_every == 1:
            words = line.split(' ')
            if len(words) >= 2:
                r1 = p.add_run(words[0] + ' ')
                r1.font.name = font_name
                r1.font.size = Pt(size_pt)
                r2 = p.add_run(words[1])
                r2.font.name = font_name
                r2.font.size = Pt(size_pt)
                r2.italic = (line_idx % 2 == 1)
                r2.bold = (line_idx % 4 == 1)
                if len(words) > 2:
                    r3 = p.add_run(' ' + ' '.join(words[2:]))
                    r3.font.name = font_name
                    r3.font.size = Pt(size_pt)
                continue
        r = p.add_run(line)
        r.font.name = font_name
        r.font.size = Pt(size_pt)


def _save_single_docx(path: Path, title: str, body: str, date_label: str = '') -> None:
    doc = Document()
    tp = doc.add_paragraph()
    tp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    tr = tp.add_run(title)
    tr.bold = True
    tr.font.name = 'Times New Roman'
    tr.font.size = Pt(16)
    doc.add_paragraph('')
    _add_styled_verse(doc, body, font_name='Georgia', size_pt=12)
    if date_label:
        doc.add_paragraph('')
        dp = doc.add_paragraph()
        dp.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        dr = dp.add_run(date_label)
        dr.italic = True
        dr.font.name = 'Georgia'
        dr.font.size = Pt(10)
    doc.save(str(path))


def main() -> None:
    if not DATASET_PATH.exists():
        raise FileNotFoundError(f'Dataset not found: {DATASET_PATH}')
    poems: list[dict] = json.loads(DATASET_PATH.read_text(encoding='utf-8'))
    if len(poems) < 8:
        raise RuntimeError(f'Expected at least 8 poems, found {len(poems)}')

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    BATCH_DIR.mkdir(parents=True, exist_ok=True)

    bereza = _find_poem(poems, 'Берёза', 0)
    poet_zima = _find_poem(poems, 'Поёт зима', 1)
    dal_pesnya = _find_poem(poems, 'Далёкая весёлая песня', 2)
    bratu = _find_poem(poems, 'Брату Человеку', 3)
    ves_vecher = _find_poem(poems, 'Весенний вечер', 4)

    # Pick 2 poems with the richest strong authorial marks (! ? — ...)
    def _strong_score(p: dict) -> int:
        pc = p.get('punct_counts', {})
        return pc.get('!', 0) + pc.get('?', 0) + pc.get('—', 0) + pc.get('...', 0)

    ranked_strong = sorted(poems, key=_strong_score, reverse=True)
    strong_1 = _find_poem(poems, 'Что прошло', ranked_strong.index(ranked_strong[0]))
    strong_2 = next((p for p in ranked_strong if p['title'] != strong_1['title']), ranked_strong[1])

    # Batch poems (distinct from bereza where possible)
    batch_candidates = [p for p in poems if p['title'] not in {bereza['title'], poet_zima['title'], dal_pesnya['title']}]
    batch_1 = _find_poem(poems, 'Вот уж вечер', poems.index(batch_candidates[0]))
    batch_2 = _find_poem(poems, 'Звёзды', poems.index(batch_candidates[1]))
    batch_3 = _find_poem(poems, 'Зима', poems.index(batch_candidates[2]))

    # 1. Clipboard test (.txt, strip_all)
    clip_text = (
        f'{strip_all_punctuation(bereza["text"])}\n\n'
        f'***\n\n'
        f'{strip_all_punctuation(poet_zima["text"])}\n'
    )
    (OUT_DIR / '01_clipboard_strip_all.txt').write_text(clip_text, encoding='utf-8')

    # 2. Single formatted .docx (bold/italic runs, title, date)
    doc2 = Document()
    tp = doc2.add_paragraph()
    tp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    tr = tp.add_run(_clean_title(bereza['title']))
    tr.bold = True
    tr.font.name = 'Times New Roman'
    tr.font.size = Pt(16)
    doc2.add_paragraph('')
    _add_styled_verse(doc2, strip_all_punctuation(bereza['text']), font_name='Georgia', size_pt=12, emphasize_every=2)
    doc2.add_paragraph('')
    dp = doc2.add_paragraph()
    dp.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    dr = dp.add_run('1913 г.')
    dr.italic = True
    dr.font.name = 'Georgia'
    dr.font.size = Pt(10)
    doc2.save(str(OUT_DIR / '02_single_poem_formatted.docx'))

    # 3. Draft gentle-mode .docx (missing/wrong commas & periods, strong marks preserved)
    doc3 = Document()
    for idx, p in enumerate((strong_1, strong_2)):
        if idx > 0:
            doc3.add_paragraph('')
            div = doc3.add_paragraph()
            div.alignment = WD_ALIGN_PARAGRAPH.CENTER
            div.add_run('* * *')
            doc3.add_paragraph('')
        h = doc3.add_paragraph()
        h.alignment = WD_ALIGN_PARAGRAPH.CENTER
        hr = h.add_run(_clean_title(p['title']))
        hr.bold = True
        hr.font.name = 'Times New Roman'
        hr.font.size = Pt(14)
        doc3.add_paragraph('')
        _add_styled_verse(doc3, perturb_draft(p['text'], seed=42 + idx), font_name='Georgia', size_pt=12)
    doc3.save(str(OUT_DIR / '03_draft_gentle_mode.docx'))

    # 4. Multi-poem collection .docx (Heading 1, * * *, stress mark, Roman numeral + dedication + lowercase starts, ALL CAPS + date)
    doc4 = Document()
    doc4.add_heading(_clean_title(ves_vecher['title']), level=1)
    doc4.add_paragraph('')
    _add_styled_verse(doc4, strip_all_punctuation(ves_vecher['text']), font_name='Georgia', size_pt=12)
    doc4.add_paragraph('')
    d1 = doc4.add_paragraph()
    d1.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    d1.add_run('1913 г.').italic = True

    doc4.add_paragraph('')
    sep1 = doc4.add_paragraph()
    sep1.alignment = WD_ALIGN_PARAGRAPH.CENTER
    sep1.add_run('* * *')
    doc4.add_paragraph('')
    _add_styled_verse(doc4, strip_all_punctuation(dal_pesnya['text']), font_name='Georgia', size_pt=12)

    doc4.add_paragraph('')
    sec = doc4.add_paragraph()
    sec.alignment = WD_ALIGN_PARAGRAPH.CENTER
    sec.add_run('II').bold = True
    doc4.add_paragraph('')
    ded = doc4.add_paragraph()
    ded.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    ded.add_run('Посвящается другу').italic = True
    doc4.add_paragraph('')
    _add_styled_verse(doc4, _lowercase_line_starts(strip_all_punctuation(bereza['text'])), font_name='Georgia', size_pt=12)

    doc4.add_paragraph('')
    caps = doc4.add_paragraph()
    caps.alignment = WD_ALIGN_PARAGRAPH.CENTER
    caps.add_run(_clean_title(bratu['title']).upper()).bold = True
    doc4.add_paragraph('')
    _add_styled_verse(doc4, strip_all_punctuation(bratu['text']), font_name='Georgia', size_pt=12)
    doc4.add_paragraph('')
    d4 = doc4.add_paragraph()
    d4.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    d4.add_run('Май 1915').italic = True
    doc4.save(str(OUT_DIR / '04_multi_poem_collection.docx'))

    # 5. Batch files
    _save_single_docx(BATCH_DIR / '01_poem.docx', _clean_title(batch_1['title']), strip_all_punctuation(batch_1['text']), '1910 г.')
    _save_single_docx(BATCH_DIR / '02_poem.docx', _clean_title(batch_2['title']), strip_all_punctuation(batch_2['text']), '1911 г.')
    (BATCH_DIR / '03_poem.txt').write_text(
        f'{_clean_title(batch_3["title"])}\n\n{strip_all_punctuation(batch_3["text"])}\n',
        encoding='utf-8',
    )

    # 6. Gold reference
    ref_sections = [
        ('01_clipboard_strip_all.txt', [bereza, poet_zima]),
        ('02_single_poem_formatted.docx', [bereza]),
        ('03_draft_gentle_mode.docx', [strong_1, strong_2]),
        ('04_multi_poem_collection.docx', [ves_vecher, dal_pesnya, bereza, bratu]),
        ('batch/01_poem.docx', [batch_1]),
        ('batch/02_poem.docx', [batch_2]),
        ('batch/03_poem.txt', [batch_3]),
    ]
    ref_lines = ['# Эталонные тексты С. А. Есенина (Викитека, 1910—1915)', '']
    for fname, group in ref_sections:
        ref_lines.append(f'==================== {fname} ====================')
        for p in group:
            ref_lines.append(f'--- {p["title"]} ---')
            ref_lines.append(p['text'])
            ref_lines.append('')
    (OUT_DIR / 'gold_reference.txt').write_text('\n'.join(ref_lines), encoding='utf-8')

    print(f'Generated manual test suite in {OUT_DIR}:')
    for f in sorted(OUT_DIR.rglob('*')):
        if f.is_file():
            print(f'  {f.relative_to(OUT_DIR)} ({f.stat().st_size:,} bytes)')


if __name__ == '__main__':
    main()
