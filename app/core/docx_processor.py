'''Formatting-preserving .docx and .txt batch punctuation processor.'''

from __future__ import annotations

from dataclasses import dataclass, field
import difflib
import io
from pathlib import Path
from typing import Protocol

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Pt

from app.core.engine import CorrectionResult, build_diff_spans
from app.core.poem_segmenter import ParagraphInfo, classify_paragraphs, group_poem_segments


class EngineProtocol(Protocol):
    def correct_text(
        self,
        text: str,
        mode: str = 'full',
        capitalize_lines: bool = False,
    ) -> CorrectionResult: ...


@dataclass
class FileProcessResult:
    input_path: str
    output_path: str
    poem_count: int
    skipped_blocks: int
    added_count: int
    replaced_count: int
    removed_count: int
    elapsed_ms: float
    status: str = 'ok'
    error: str = ''
    original_text: str = ''
    corrected_text: str = ''
    spans: list[dict[str, str]] = field(default_factory=list)


def resolve_output_path(input_path: Path, output_dir: Path | None = None) -> Path:
    '''Return non-overwriting <stem>_punctuated[_N]<suffix> path.'''
    target_dir = output_dir if output_dir is not None else input_path.parent
    target_dir.mkdir(parents=True, exist_ok=True)
    candidate = target_dir / f'{input_path.stem}_punctuated{input_path.suffix}'
    if not candidate.exists():
        return candidate
    idx = 2
    while True:
        candidate = target_dir / f'{input_path.stem}_punctuated_{idx}{input_path.suffix}'
        if not candidate.exists():
            return candidate
        idx += 1


def _alignment_name(paragraph) -> str:
    align = paragraph.alignment
    if align == WD_ALIGN_PARAGRAPH.CENTER:
        return 'center'
    if align == WD_ALIGN_PARAGRAPH.RIGHT:
        return 'right'
    if align == WD_ALIGN_PARAGRAPH.JUSTIFY:
        return 'justify'
    if align == WD_ALIGN_PARAGRAPH.LEFT:
        return 'left'
    return ''


def _paragraph_is_bold(paragraph) -> bool:
    non_empty_runs = [r for r in paragraph.runs if r.text and r.text.strip()]
    if not non_empty_runs:
        return False
    return all(bool(r.bold) for r in non_empty_runs)


def _patch_paragraph_runs(paragraph, new_text: str) -> None:
    '''Apply minimal character-level edits to paragraph runs in place, preserving formatting.'''
    runs = list(paragraph.runs)
    if not runs:
        if new_text:
            paragraph.add_run(new_text)
        return

    old_texts = [r.text for r in runs]
    old_full = ''.join(old_texts)
    if old_full == new_text:
        return

    # Map every character offset in old_full to (run_idx, local_offset)
    char_map: list[tuple[int, int]] = []
    for r_idx, rt in enumerate(old_texts):
        for local_i in range(len(rt)):
            char_map.append((r_idx, local_i))

    # Build mutable char lists per run so replacements/insertions keep exact styling
    run_chars: list[list[str]] = [list(rt) for rt in old_texts]
    # Track extra text inserted AFTER each character offset (or before offset 0)
    insert_before_zero: list[str] = []
    insert_after: dict[int, list[str]] = {}

    matcher = difflib.SequenceMatcher(a=old_full, b=new_text, autojunk=False)
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == 'equal':
            continue
        replacement = new_text[j1:j2]
        if tag == 'insert':
            if i1 == 0:
                insert_before_zero.append(replacement)
            else:
                insert_after.setdefault(i1 - 1, []).append(replacement)
        elif tag == 'delete':
            for idx in range(i1, i2):
                r_idx, local_i = char_map[idx]
                run_chars[r_idx][local_i] = ''
        elif tag == 'replace':
            # Place replacement at the start of the first replaced char's run
            r0, l0 = char_map[i1]
            run_chars[r0][l0] = replacement
            for idx in range(i1 + 1, i2):
                r_idx, local_i = char_map[idx]
                run_chars[r_idx][local_i] = ''

    # Apply insertions directly to owning runs
    if insert_before_zero:
        prefix = ''.join(insert_before_zero)
        first_run_idx = 0
        run_chars[first_run_idx] = [prefix] + run_chars[first_run_idx]

    for char_idx, pieces in insert_after.items():
        r_idx, local_i = char_map[char_idx]
        run_chars[r_idx][local_i] = run_chars[r_idx][local_i] + ''.join(pieces)

    for run, chars in zip(runs, run_chars):
        updated = ''.join(chars)
        if run.text != updated:
            run.text = updated


def process_docx_file(
    input_path: Path,
    engine: EngineProtocol,
    output_dir: Path | None = None,
    mode: str = 'full',
    capitalize_lines: bool = False,
    include_diff: bool = False,
) -> FileProcessResult:
    '''Correct punctuation inside a .docx file while preserving run-level formatting.'''
    doc = Document(str(input_path))
    paragraphs = list(doc.paragraphs)
    original_text = '\n'.join(p.text for p in paragraphs) if include_diff else ''
    infos = [
        ParagraphInfo(
            text=p.text,
            style_name=p.style.name if p.style is not None else '',
            is_bold=_paragraph_is_bold(p),
            alignment=_alignment_name(p),
        )
        for p in paragraphs
    ]
    labels = classify_paragraphs(infos)
    segments = group_poem_segments(labels)
    skipped = sum(1 for lbl in labels if lbl in ('title_or_heading', 'metadata'))

    total_added = 0
    total_replaced = 0
    total_removed = 0
    total_ms = 0.0

    for seg in segments:
        seg_text = '\n'.join(paragraphs[i].text for i in seg)
        res = engine.correct_text(seg_text, mode=mode, capitalize_lines=capitalize_lines)
        total_added += res.added_count
        total_replaced += res.replaced_count
        total_removed += res.removed_count
        total_ms += res.elapsed_ms

        corrected_lines = res.text.replace('\r\n', '\n').replace('\r', '\n').split('\n')
        if len(corrected_lines) != len(seg):
            # Hard line-count safety: leave segment untouched if mismatch occurs
            continue
        for p_idx, new_line in zip(seg, corrected_lines):
            if labels[p_idx] == 'verse_line':
                _patch_paragraph_runs(paragraphs[p_idx], new_line)

    output_path = resolve_output_path(input_path, output_dir)
    doc.save(str(output_path))

    corrected_text = ''
    spans: list[dict[str, str]] = []
    if include_diff:
        corrected_text = '\n'.join(p.text for p in paragraphs)
        spans, total_added, total_replaced, total_removed = build_diff_spans(
            original_text,
            corrected_text,
        )

    return FileProcessResult(
        input_path=str(input_path),
        output_path=str(output_path),
        poem_count=len(segments),
        skipped_blocks=skipped,
        added_count=total_added,
        replaced_count=total_replaced,
        removed_count=total_removed,
        elapsed_ms=round(total_ms, 1),
        original_text=original_text,
        corrected_text=corrected_text,
        spans=spans,
    )


def _decode_text_bytes(raw: bytes) -> str:
    for enc in ('utf-8-sig', 'utf-8', 'cp1251'):
        try:
            text = raw.decode(enc)
            return text.replace('\r\n', '\n').replace('\r', '\n')
        except UnicodeDecodeError:
            continue
    return raw.decode('utf-8', errors='replace').replace('\r\n', '\n').replace('\r', '\n')


def _read_text_auto(path: Path) -> str:
    return _decode_text_bytes(path.read_bytes())


def extract_file_text(path: Path) -> str:
    '''Extract plain text preview from a local .docx or .txt file.'''
    suffix = path.suffix.lower()
    if suffix == '.docx':
        doc = Document(str(path))
        return '\n'.join(p.text for p in doc.paragraphs)
    if suffix == '.txt':
        return _read_text_auto(path)
    raise ValueError(f'Неподдерживаемый формат: {suffix} (нужны .docx или .txt)')


def extract_upload_text(filename: str, raw_bytes: bytes) -> str:
    '''Extract plain text preview from uploaded .docx or .txt bytes.'''
    suffix = Path(filename).suffix.lower()
    if suffix == '.docx':
        doc = Document(io.BytesIO(raw_bytes))
        return '\n'.join(p.text for p in doc.paragraphs)
    if suffix == '.txt':
        return _decode_text_bytes(raw_bytes)
    raise ValueError(f'Неподдерживаемый формат: {suffix} (нужны .docx или .txt)')


def process_txt_file(
    input_path: Path,
    engine: EngineProtocol,
    output_dir: Path | None = None,
    mode: str = 'full',
    capitalize_lines: bool = False,
    include_diff: bool = False,
) -> FileProcessResult:
    '''Correct punctuation inside a plain-text poetry file while skipping titles/dates.'''
    content = _read_text_auto(input_path)
    lines = content.split('\n')
    infos = [ParagraphInfo(text=line) for line in lines]
    labels = classify_paragraphs(infos)
    segments = group_poem_segments(labels)
    skipped = sum(1 for lbl in labels if lbl in ('title_or_heading', 'metadata'))

    total_added = 0
    total_replaced = 0
    total_removed = 0
    total_ms = 0.0
    out_lines = list(lines)

    for seg in segments:
        seg_text = '\n'.join(lines[i] for i in seg)
        res = engine.correct_text(seg_text, mode=mode, capitalize_lines=capitalize_lines)
        total_added += res.added_count
        total_replaced += res.replaced_count
        total_removed += res.removed_count
        total_ms += res.elapsed_ms

        corrected_lines = res.text.replace('\r\n', '\n').replace('\r', '\n').split('\n')
        if len(corrected_lines) == len(seg):
            for idx, new_line in zip(seg, corrected_lines):
                if labels[idx] == 'verse_line':
                    out_lines[idx] = new_line

    corrected_full = '\n'.join(out_lines)
    output_path = resolve_output_path(input_path, output_dir)
    output_path.write_text(corrected_full, encoding='utf-8')

    original_text = ''
    corrected_text = ''
    spans: list[dict[str, str]] = []
    if include_diff:
        original_text = content
        corrected_text = corrected_full
        spans, total_added, total_replaced, total_removed = build_diff_spans(
            original_text,
            corrected_text,
        )

    return FileProcessResult(
        input_path=str(input_path),
        output_path=str(output_path),
        poem_count=len(segments),
        skipped_blocks=skipped,
        added_count=total_added,
        replaced_count=total_replaced,
        removed_count=total_removed,
        elapsed_ms=round(total_ms, 1),
        original_text=original_text,
        corrected_text=corrected_text,
        spans=spans,
    )


def export_text_to_docx(text: str, output_path: Path) -> Path:
    '''Export corrected poetry text into a clean formatted .docx document.'''
    doc = Document()
    style = doc.styles['Normal']
    style.font.name = 'Georgia'
    style.font.size = Pt(12)

    normalized = text.replace('\r\n', '\n').replace('\r', '\n')
    for line in normalized.split('\n'):
        p = doc.add_paragraph()
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(2 if line.strip() else 8)
        if line:
            run = p.add_run(line)
            run.font.name = 'Georgia'
            run.font.size = Pt(12)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(output_path))
    return output_path
