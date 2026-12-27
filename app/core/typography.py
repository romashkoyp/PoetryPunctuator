'''Russian typography normalization and optional line capitalization.'''

from __future__ import annotations

import re

_SPACED_DASH_RE = re.compile(r'(?<=\S)[ \t]+(?:-|--|–|—)[ \t]+(?=\S)')
_LINE_END_DASH_RE = re.compile(r'(?<=\S)[ \t]+(?:-|--|–|—)([ \t]*)$')
_LINE_START_DASH_RE = re.compile(r'^([ \t]*)(?:-|--|–|—)[ \t]+')
_ELLIPSIS_RE = re.compile(r'…|\.{2,}')
_SPACE_BEFORE_PUNCT_RE = re.compile(r'[ \t]+([,.;:!?])')
_MISSING_SPACE_AFTER_PUNCT_RE = re.compile(r'([,;:])(?=[^\s\d»"\)\]\—–-])')
_MISSING_SPACE_AFTER_END_RE = re.compile(r'([!?])(?=[^\s!?.»"\)\]\—–-])')
_MISSING_SPACE_AFTER_DOT_RE = re.compile(r'(?<!\.)\.(?!\.)(?=[^\s.»"\)\]\d—–-])')
_MULTI_SPACE_RE = re.compile(r'(?<=\S)[ \t]{2,}')
_STRAIGHT_QUOTE_PAIR_RE = re.compile(r'"([^"\n]+)"')
_ALPHA_RE = re.compile(r'[^\W\d_]', re.UNICODE)


def _normalize_line(line: str) -> str:
    if not line.strip():
        return ''

    # Preserve leading indentation if any
    stripped_leading = line.lstrip(' \t')
    indent = line[: len(line) - len(stripped_leading)]
    s = stripped_leading.rstrip(' \t')

    # Normalize ellipsis variants first so dot spacing rules stay clean
    s = _ELLIPSIS_RE.sub('...', s)

    # Normalize dashes (inline, line-end, line-start), leaving intra-word hyphens untouched
    s = _LINE_START_DASH_RE.sub(r'\1— ', s)
    s = _SPACED_DASH_RE.sub(' — ', s)
    s = _LINE_END_DASH_RE.sub(' —', s)

    # Remove stray spaces before , . ; : ! ?
    s = _SPACE_BEFORE_PUNCT_RE.sub(r'\1', s)

    # Ensure single space after punctuation when followed directly by a word/opening quote
    s = _MISSING_SPACE_AFTER_PUNCT_RE.sub(r'\1 ', s)
    s = _MISSING_SPACE_AFTER_END_RE.sub(r'\1 ', s)
    s = _MISSING_SPACE_AFTER_DOT_RE.sub('. ', s)

    # Collapse repeated internal spaces
    s = _MULTI_SPACE_RE.sub(' ', s)

    # Avoid double space after guillemet/paren or before closing ones
    s = re.sub(r'([«(])[ \t]+', r'\1', s)
    s = re.sub(r'[ \t]+([»)])', r'\1', s)

    return indent + s


def normalize_typography(text: str) -> str:
    '''Normalize Russian typography while preserving words and exact line breaks.'''
    if not text:
        return text

    # Normalize line endings to \n for consistent handling
    normalized = text.replace('\r\n', '\n').replace('\r', '\n')
    lines = normalized.split('\n')
    out_lines = [_normalize_line(line) for line in lines]
    result = '\n'.join(out_lines)

    # Balance straight quotes into Russian guillemets within each line/stanza
    # Process line-by-line first, then across multi-line quotes inside a stanza
    stanzas = result.split('\n\n')
    fixed_stanzas: list[str] = []
    for stanza in stanzas:
        if '"' in stanza:
            # Replace balanced pairs; leave unmatched lone quote untouched
            def _replace_pair(match: re.Match[str]) -> str:
                inner = match.group(1).strip()
                return f'«{inner}»'

            stanza = _STRAIGHT_QUOTE_PAIR_RE.sub(_replace_pair, stanza)
            if '"' in stanza:
                # Handle quotes spanning line breaks inside a stanza
                parts = stanza.split('"')
                if len(parts) >= 3 and len(parts) % 2 == 1:
                    rebuilt = []
                    for i, part in enumerate(parts[:-1]):
                        rebuilt.append(part)
                        rebuilt.append('«' if i % 2 == 0 else '»')
                    rebuilt.append(parts[-1])
                    stanza = ''.join(rebuilt)
        fixed_stanzas.append(stanza)

    return '\n\n'.join(fixed_stanzas)


def apply_line_capitalization(text: str) -> str:
    '''Capitalize the first alphabetic character of each non-empty verse line.'''
    if not text:
        return text

    lines = text.split('\n')
    result: list[str] = []
    for line in lines:
        match = _ALPHA_RE.search(line)
        if match:
            idx = match.start()
            line = line[:idx] + line[idx].upper() + line[idx + 1 :]
        result.append(line)
    return '\n'.join(result)
