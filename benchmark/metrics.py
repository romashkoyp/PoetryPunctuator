'''Evaluation metrics and draft perturbation helpers for poetry punctuation.'''

from __future__ import annotations

from collections import Counter
import random
import re
from typing import Sequence

from app.core.poetry_aligner import (
    _slot_effective_author_mark,
    canonicalize_mark,
    parse_poetry_slots,
    verify_invariants,
)

EVAL_CLASSES = (',', '.', '!', '?', ':', ';', '—', '...')
SOFT_END_CLASSES = frozenset({'.', '!', '...', ';', '?!'})

_STRIP_PUNCT_RE = re.compile(r'[.,!?:;…—–«»„“"\'()\[\]{}]+')


def strip_all_punctuation(text: str) -> str:
    '''Remove punctuation while preserving words, intra-word hyphens, casing, and line breaks.'''
    if not text:
        return text
    lines = text.replace('\r\n', '\n').replace('\r', '\n').split('\n')
    out_lines: list[str] = []
    for line in lines:
        if not line.strip():
            out_lines.append('')
            continue
        cleaned = _STRIP_PUNCT_RE.sub(' ', line)
        # Also remove standalone spaced hyphens like ' - ' while keeping intra-word 'из-за'
        cleaned = re.sub(r'(?:^|\s)-(?=\s|$)', ' ', cleaned)
        cleaned = re.sub(r'[ \t]{2,}', ' ', cleaned).strip()
        out_lines.append(cleaned)
    return '\n'.join(out_lines)


def perturb_draft(text: str, seed: int = 42, drop_rate: float = 0.30, insert_comma_rate: float = 0.10) -> str:
    '''Simulate an imperfect poet draft: drop 30% weak marks, inject 10% wrong commas, keep ! ? ... —.'''
    rng = random.Random(seed)
    slots = parse_poetry_slots(text)
    if not slots:
        return text

    parts: list[str] = []
    for slot in slots:
        author_mark = _slot_effective_author_mark(slot)
        mark = author_mark
        if author_mark in {',', '.', ':', ';'}:
            if rng.random() < drop_rate:
                mark = ''
        elif author_mark == '' and not slot.is_line_end and not slot.is_stanza_end:
            if rng.random() < insert_comma_rate:
                mark = ','

        lead = slot.leading_dash + slot.leading_punct
        wrappers = ''.join(ch for ch in slot.trailing_punct if ch in '»„“"\')]}')
        if mark == '—':
            parts.append(f'{lead}{slot.word}{wrappers} —{slot.separator_after}')
        elif mark:
            if wrappers and mark in {'.', '!', '?', '...', '?!', ','}:
                parts.append(f'{lead}{slot.word}{mark}{wrappers}{slot.separator_after}')
            else:
                parts.append(f'{lead}{slot.word}{mark}{wrappers}{slot.separator_after}')
        else:
            parts.append(f'{lead}{slot.word}{wrappers}{slot.separator_after}')

    return ''.join(parts)


def _prf(tp: int, fp: int, fn: int) -> tuple[float, float, float]:
    precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) > 0 else 0.0
    return (precision, recall, f1)


def _to_soft_class(mark: str) -> str:
    if mark in SOFT_END_CLASSES:
        return 'END'
    return mark


def evaluate_predictions(
    gold_texts: Sequence[str],
    pred_texts: Sequence[str],
    capitalize_lines: bool = False,
) -> dict:
    '''Compute strict, per-class, soft-boundary F1 and hard invariant rates.'''
    if len(gold_texts) != len(pred_texts):
        raise ValueError('gold_texts and pred_texts must have the same length')

    words_ok_count = 0
    lines_ok_count = 0

    tp_per: Counter[str] = Counter()
    fp_per: Counter[str] = Counter()
    fn_per: Counter[str] = Counter()
    gold_per: Counter[str] = Counter()

    soft_tp = soft_fp = soft_fn = 0
    strict_tp = strict_fp = strict_fn = 0

    for gold, pred in zip(gold_texts, pred_texts):
        w_ok, l_ok = verify_invariants(gold, pred, capitalize_lines=capitalize_lines)
        if w_ok:
            words_ok_count += 1
        if l_ok:
            lines_ok_count += 1

        g_slots = parse_poetry_slots(gold)
        p_slots = parse_poetry_slots(pred)
        if len(g_slots) != len(p_slots):
            # Invariant violation fallback: skip token-level comparison for this poem
            continue

        for gs, ps in zip(g_slots, p_slots):
            gm = canonicalize_mark(_slot_effective_author_mark(gs))
            pm = canonicalize_mark(_slot_effective_author_mark(ps))
            # Fold ?! into ! for standard 8-class breakdown
            if gm == '?!':
                gm = '!'
            if pm == '?!':
                pm = '!'

            if gm:
                gold_per[gm] += 1

            # Strict evaluation
            if gm == pm:
                if gm:
                    tp_per[gm] += 1
                    strict_tp += 1
            else:
                if gm:
                    fn_per[gm] += 1
                    strict_fn += 1
                if pm:
                    fp_per[pm] += 1
                    strict_fp += 1

            # Soft boundary evaluation
            sg = _to_soft_class(gm)
            sp = _to_soft_class(pm)
            if sg == sp:
                if sg:
                    soft_tp += 1
            else:
                if sg:
                    soft_fn += 1
                if sp:
                    soft_fp += 1

    strict_p, strict_r, strict_f1 = _prf(strict_tp, strict_fp, strict_fn)
    soft_p, soft_r, soft_f1 = _prf(soft_tp, soft_fp, soft_fn)

    per_class_f1: dict[str, float] = {}
    present_f1s: list[float] = []
    for cls in EVAL_CLASSES:
        _, _, f1 = _prf(tp_per[cls], fp_per[cls], fn_per[cls])
        per_class_f1[cls] = round(f1, 4)
        if gold_per[cls] > 0:
            present_f1s.append(f1)

    macro_f1 = sum(present_f1s) / len(present_f1s) if present_f1s else 0.0
    n = len(gold_texts) or 1

    return {
        'poem_count': len(gold_texts),
        'word_identity_rate': round(words_ok_count / n, 4),
        'line_identity_rate': round(lines_ok_count / n, 4),
        'strict_micro_p': round(strict_p, 4),
        'strict_micro_r': round(strict_r, 4),
        'strict_micro_f1': round(strict_f1, 4),
        'strict_macro_f1': round(macro_f1, 4),
        'soft_boundary_p': round(soft_p, 4),
        'soft_boundary_r': round(soft_r, 4),
        'soft_boundary_f1': round(soft_f1, 4),
        'per_class_f1': per_class_f1,
        'gold_mark_counts': dict(gold_per),
    }
