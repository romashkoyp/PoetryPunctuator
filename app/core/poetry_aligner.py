'''Poetry slot parser, stanza flattener, word-lock aligner, and mode merger.'''

from __future__ import annotations

from dataclasses import dataclass
import difflib
import re
from typing import Sequence

from app.core.typography import apply_line_capitalization, normalize_typography

# Canonical punctuation marks emitted by models / evaluation
CANONICAL_MARKS = frozenset({'', '.', ',', '!', '?', ':', ';', '—', '...', '?!'})
# Strong authorial marks preserved in 'gentle' (Бережный режим) mode
STRONG_AUTHOR_MARKS = frozenset({'!', '?', '...', '?!', '—'})

_LEADING_PUNCT_CHARS = '«»„“"\'([{'
_TRAILING_PUNCT_CHARS = '.,!?:;…—–»„“"\')]}\u2026'
_DASH_CHARS = {'—', '–', '-'}

# Matches a word containing letters/digits, Unicode combining marks (e.g. Russian stress U+0301),
# and optional intra-word hyphens/apostrophes
_WORD_CHAR = r'[^\W_\u0300-\u036f][\u0300-\u036f]*'
_WORD_CORE_RE = re.compile(
    rf"(?:{_WORD_CHAR})+(?:[-'’](?:{_WORD_CHAR})+)*",
    re.UNICODE,
)
_TOKEN_WITH_PUNCT_RE = re.compile(
    r'([^\s]+)',
    re.UNICODE,
)


@dataclass
class WordSlot:
    '''Represents one immutable word slot with surrounding punctuation and layout.'''

    word: str
    leading_punct: str
    trailing_punct: str
    separator_after: str
    stanza_idx: int
    line_idx: int
    is_line_start: bool
    is_line_end: bool
    is_stanza_end: bool
    leading_dash: str = ''
    trailing_dash: bool = False


def canonicalize_mark(raw: str) -> str:
    '''Normalize a raw trailing punctuation string into one canonical mark class.'''
    if not raw:
        return ''
    s = raw.strip()
    # Remove enclosing quotes/brackets when classifying boundary mark
    s = s.strip('«»„“"\'()[]{}')
    if not s:
        return ''
    s = s.replace('…', '...').replace('–', '—')
    if '?!' in s or '!?' in s:
        return '?!'
    if '...' in s or '..' in s:
        return '...'
    if '—' in s:
        # Preserve dash if it is the mark or paired with comma/period
        return '—'
    for ch in ('!', '?', ';', ':', ',', '.'):
        if ch in s:
            return ch
    return ''


def _split_leading_trailing(token: str) -> tuple[str, str, str]:
    '''Split a whitespace-free token into (leading_punct, word_core, trailing_punct).'''
    match = _WORD_CORE_RE.search(token)
    if not match:
        return ('', '', token)
    start, end = match.span()
    leading = token[:start]
    word = token[start:end]
    trailing = token[end:]
    return (leading, word, trailing)


def _is_standalone_dash(token: str) -> bool:
    return token in {'-', '--', '–', '—'}


def parse_poetry_slots(text: str) -> list[WordSlot]:
    '''Parse poetry text into word slots while keeping exact words and line breaks.'''
    if not text:
        return []

    normalized = text.replace('\r\n', '\n').replace('\r', '\n')
    lines = normalized.split('\n')
    slots: list[WordSlot] = []

    stanza_idx = 0
    in_stanza = False
    pending_sep_before_next_stanza = ''

    for line_idx, line in enumerate(lines):
        if not line.strip():
            if slots:
                slots[-1].separator_after += '\n'
                slots[-1].is_stanza_end = True
            else:
                pending_sep_before_next_stanza += '\n'
            if in_stanza:
                stanza_idx += 1
                in_stanza = False
            continue

        in_stanza = True
        raw_tokens = line.split()
        line_slots: list[WordSlot] = []
        pending_leading_dash = ''
        pending_leading_punct = ''

        for tok in raw_tokens:
            if _is_standalone_dash(tok):
                if line_slots:
                    # Attach inline/line-end dash to previous word
                    line_slots[-1].trailing_dash = True
                else:
                    # Dialogue/verse dash at line start
                    pending_leading_dash = '— '
                continue

            leading, word, trailing = _split_leading_trailing(tok)
            if not word:
                # Pure punctuation token (rare, e.g. '...')
                if line_slots:
                    line_slots[-1].trailing_punct += tok
                else:
                    pending_leading_punct += tok
                continue

            slot = WordSlot(
                word=word,
                leading_punct=pending_leading_punct + leading,
                trailing_punct=trailing,
                separator_after=' ',
                stanza_idx=stanza_idx,
                line_idx=line_idx,
                is_line_start=(len(line_slots) == 0),
                is_line_end=False,
                is_stanza_end=False,
                leading_dash=pending_leading_dash,
                trailing_dash=False,
            )
            pending_leading_dash = ''
            pending_leading_punct = ''
            line_slots.append(slot)

        if line_slots:
            line_slots[-1].is_line_end = True
            line_slots[-1].separator_after = '\n' if line_idx < len(lines) - 1 else ''
            slots.extend(line_slots)

    if slots:
        slots[-1].is_stanza_end = True
        slots[-1].separator_after = slots[-1].separator_after.rstrip('\n') if not text.endswith('\n') else slots[-1].separator_after
        # Preserve exact trailing newlines from original input
        trailing_nl_count = len(normalized) - len(normalized.rstrip('\n'))
        if trailing_nl_count > 0:
            slots[-1].separator_after = '\n' * trailing_nl_count
        else:
            slots[-1].separator_after = ''

    return slots


def group_slots_by_stanza(slots: Sequence[WordSlot]) -> list[list[int]]:
    '''Return lists of slot indices grouped by stanza_idx.'''
    if not slots:
        return []
    groups: list[list[int]] = []
    current_stanza = slots[0].stanza_idx
    current: list[int] = []
    for idx, slot in enumerate(slots):
        if slot.stanza_idx != current_stanza:
            groups.append(current)
            current = []
            current_stanza = slot.stanza_idx
        current.append(idx)
    if current:
        groups.append(current)
    return groups


def group_slots_by_line(slots: Sequence[WordSlot]) -> list[list[int]]:
    '''Return lists of slot indices grouped by line_idx.'''
    if not slots:
        return []
    groups: list[list[int]] = []
    current_line = slots[0].line_idx
    current: list[int] = []
    for idx, slot in enumerate(slots):
        if slot.line_idx != current_line:
            groups.append(current)
            current = []
            current_line = slot.line_idx
        current.append(idx)
    if current:
        groups.append(current)
    return groups


def build_sliding_windows(
    length: int,
    window_size: int = 180,
    stride: int = 120,
) -> list[tuple[int, int, int, int]]:
    '''Build (win_start, win_end, keep_start, keep_end) slices for long sequences.'''
    if length <= window_size:
        return [(0, length, 0, length)]
    windows: list[tuple[int, int, int, int]] = []
    margin = (window_size - stride) // 2
    start = 0
    while start < length:
        end = min(start + window_size, length)
        keep_start = 0 if start == 0 else start + margin
        keep_end = length if end == length else end - margin
        windows.append((start, end, keep_start, keep_end))
        if end == length:
            break
        start += stride
    return windows


def _extract_closing_wrappers(trailing: str) -> str:
    '''Keep closing quotes/brackets (e.g. », ), ") attached to a word.'''
    return ''.join(ch for ch in trailing if ch in '»„“"\')]}')


def _format_slot_output(slot: WordSlot, mark: str, keep_wrappers: bool = True) -> str:
    wrappers = _extract_closing_wrappers(slot.trailing_punct) if keep_wrappers else ''
    lead = slot.leading_dash + slot.leading_punct

    if mark == '—':
        # Em-dash: attach closing wrapper before dash if present, then spaced dash
        return f'{lead}{slot.word}{wrappers} —{slot.separator_after}'
    if mark in {'.', ',', '!', '?', ':', ';', '...', '?!'}:
        # Keep closing quote/paren after terminal mark in Russian typography
        if wrappers and mark in {'.', '!', '?', '...', '?!', ','}:
            return f'{lead}{slot.word}{mark}{wrappers}{slot.separator_after}'
        return f'{lead}{slot.word}{mark}{wrappers}{slot.separator_after}'
    return f'{lead}{slot.word}{wrappers}{slot.separator_after}'


def _slot_effective_author_mark(slot: WordSlot) -> str:
    '''Return the canonical punctuation mark currently attached to a slot.'''
    if slot.trailing_dash:
        return '—'
    return canonicalize_mark(slot.trailing_punct)


def merge_punctuation(
    slots: Sequence[WordSlot],
    predicted_marks: Sequence[str],
    mode: str = 'full',
    capitalize_lines: bool = False,
    normalize_typo: bool = True,
    original_text: str = '',
) -> str:
    '''Merge predicted punctuation marks into immutable WordSlots according to mode.'''
    if not slots:
        return original_text
    if len(slots) != len(predicted_marks):
        raise ValueError(f'Expected {len(slots)} marks, got {len(predicted_marks)}')
    if mode not in ('full', 'gentle'):
        raise ValueError(f'Unknown mode: {mode}')

    # Preserve leading blank lines if the original text began with them
    leading_nl = ''
    if original_text:
        norm_orig = original_text.replace('\r\n', '\n').replace('\r', '\n')
        leading_nl = norm_orig[: len(norm_orig) - len(norm_orig.lstrip('\n'))]

    parts: list[str] = [leading_nl]
    for idx, (slot, pred_raw) in enumerate(zip(slots, predicted_marks)):
        pred = canonicalize_mark(pred_raw)
        author_mark = _slot_effective_author_mark(slot)

        if mode == 'gentle':
            # Keep author's strong marks (! ? ... ?! —) and closing wrappers intact
            if author_mark in STRONG_AUTHOR_MARKS:
                chosen = author_mark
            elif pred == '—' and author_mark == '':
                # In gentle mode, avoid aggressively inserting dashes where author had none
                chosen = ''
            else:
                chosen = pred
        else:
            chosen = pred

        # Avoid replacing an explicit trailing line-start dash in full mode if author wrote dialogue
        parts.append(_format_slot_output(slot, chosen, keep_wrappers=True))

    text = ''.join(parts)
    if normalize_typo:
        text = normalize_typography(text)
    if capitalize_lines:
        text = apply_line_capitalization(text)
    return text


def align_seq2seq_marks(
    slots: Sequence[WordSlot],
    generated_text: str,
) -> list[str]:
    '''Extract punctuation-only marks from a seq2seq model output using word alignment.'''
    gen_slots = parse_poetry_slots(generated_text)
    orig_words = [s.word.lower() for s in slots]
    gen_words = [s.word.lower() for s in gen_slots]

    marks = [''] * len(slots)
    matcher = difflib.SequenceMatcher(a=orig_words, b=gen_words, autojunk=False)
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == 'equal':
            for offset in range(i2 - i1):
                marks[i1 + offset] = _slot_effective_author_mark(gen_slots[j1 + offset])
    return marks


def extract_words_for_check(text: str, case_sensitive: bool = True) -> list[str]:
    '''Extract bare word tokens (preserving intra-word hyphens) for invariant checks.'''
    words = _WORD_CORE_RE.findall(text)
    if not case_sensitive:
        return [w.lower() for w in words]
    return words


def _line_break_signature(text: str) -> list[bool]:
    '''Return per-line non-empty boolean signature to verify exact line structure.'''
    normalized = text.replace('\r\n', '\n').replace('\r', '\n')
    return [bool(line.strip()) for line in normalized.split('\n')]


def verify_invariants(
    original: str,
    corrected: str,
    capitalize_lines: bool = False,
) -> tuple[bool, bool]:
    '''Return (words_identical, line_breaks_identical).'''
    orig_words = extract_words_for_check(original, case_sensitive=not capitalize_lines)
    corr_words = extract_words_for_check(corrected, case_sensitive=not capitalize_lines)
    words_ok = orig_words == corr_words
    lines_ok = _line_break_signature(original) == _line_break_signature(corrected)
    return (words_ok, lines_ok)
