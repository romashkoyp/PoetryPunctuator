'''Multi-poem document segmenter: separates verse lines from titles, dates, and dividers.'''

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Sequence

_DIVIDER_RE = re.compile(r'^(?:\*\s*){3,}$|^[-–—=_]{3,}$|^•+$|^[IVXLCDM]+\.?$')
_YEAR_DATE_RE = re.compile(
    r'^(?:\d{1,2}\s+)?'
    r'(?:январ[яь]|феврал[яь]|март[а]?|апрел[яь]|ма[йя]|июн[яь]|июл[яь]|август[а]?|'
    r'сентябр[яь]|октябр[яь]|ноябр[яь]|декабр[яь])?\s*'
    r'\d{4}(?:\s*[-–—]\s*\d{2,4})?\s*(?:г\.?|год[а]?)?\.?$',
    re.IGNORECASE,
)
_MONTH_YEAR_RE = re.compile(
    r'^(?:январь|февраль|март|апрель|май|июнь|июль|август|сентябрь|октябрь|ноябрь|декабрь)'
    r'(?:\s+\d{4})?\s*(?:г\.?)?\.?$',
    re.IGNORECASE,
)
_DEDICATION_RE = re.compile(r'^(?:посвящается|памяти|посв\.)\b', re.IGNORECASE)
_HEADING_STYLE_PREFIXES = ('heading', 'title', 'subtitle', 'заголовок', 'название', 'подзаголовок')


@dataclass(frozen=True)
class ParagraphInfo:
    '''Lightweight metadata for one paragraph in a .docx or .txt document.'''

    text: str
    style_name: str = ''
    is_bold: bool = False
    alignment: str = ''  # 'left' | 'center' | 'right' | 'justify' | ''


def _is_all_caps_short(text: str) -> bool:
    letters = [ch for ch in text if ch.isalpha()]
    if len(letters) < 2 or len(text) > 70:
        return False
    return all(ch.isupper() for ch in letters)


def classify_paragraphs(paragraphs: Sequence[ParagraphInfo]) -> list[str]:
    '''Classify each paragraph as blank, title_or_heading, metadata, or verse_line.'''
    n = len(paragraphs)
    if n == 0:
        return []

    labels: list[str] = ['verse_line'] * n
    is_non_empty = [bool(p.text.strip()) for p in paragraphs]

    for i, p in enumerate(paragraphs):
        raw = p.text.strip()
        if not raw:
            labels[i] = 'blank'
            continue

        style_low = (p.style_name or '').strip().lower()
        if any(style_low.startswith(pref) for pref in _HEADING_STYLE_PREFIXES):
            labels[i] = 'title_or_heading'
            continue

        if _DIVIDER_RE.match(raw):
            labels[i] = 'title_or_heading'
            continue

        if _YEAR_DATE_RE.match(raw) or _MONTH_YEAR_RE.match(raw):
            labels[i] = 'metadata'
            continue

        prev_blank = (i == 0) or (not is_non_empty[i - 1])
        next_blank = (i == n - 1) or (not is_non_empty[i + 1])

        if _DEDICATION_RE.match(raw) and len(raw) <= 80 and (prev_blank or next_blank):
            labels[i] = 'metadata'
            continue

        # Short right-aligned line after verse/blank is typically signature/date/location
        if p.alignment == 'right' and len(raw) <= 45 and (prev_blank or next_blank):
            labels[i] = 'metadata'
            continue

        # Isolated single short bold/centered/ALL-CAPS line surrounded by blank lines -> title
        words = raw.split()
        is_short = len(raw) <= 65 and len(words) <= 9
        ends_with_sentence_punct = raw[-1] in '.!?,;'
        if prev_blank and next_blank and is_short:
            if p.is_bold or p.alignment == 'center' or _is_all_caps_short(raw):
                if not ends_with_sentence_punct or _is_all_caps_short(raw) or p.is_bold:
                    labels[i] = 'title_or_heading'
                    continue

        # Very first standalone short line without terminal punctuation followed by blank -> title
        if i == 0 and next_blank and is_short and not ends_with_sentence_punct:
            labels[i] = 'title_or_heading'
            continue

    return labels


def group_poem_segments(labels: Sequence[str]) -> list[list[int]]:
    '''Group contiguous verse_line / internal blank indices into poem segments.'''
    segments: list[list[int]] = []
    current: list[int] = []

    for i, label in enumerate(labels):
        if label in ('title_or_heading', 'metadata'):
            # Trim trailing blank lines from finished poem segment
            while current and labels[current[-1]] == 'blank':
                current.pop()
            if any(labels[idx] == 'verse_line' for idx in current):
                segments.append(current)
            current = []
        else:
            if label == 'blank' and not current:
                continue
            current.append(i)

    while current and labels[current[-1]] == 'blank':
        current.pop()
    if any(labels[idx] == 'verse_line' for idx in current):
        segments.append(current)

    return segments
