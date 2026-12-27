'''Production CPU-only ONNX punctuation inference engine with diff spans.'''

from __future__ import annotations

from dataclasses import dataclass
import difflib
import json
from pathlib import Path
import re
import sys
import time
from typing import Any

import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

from app.core.poetry_aligner import (
    _slot_effective_author_mark,
    canonicalize_mark,
    group_slots_by_stanza,
    merge_punctuation,
    parse_poetry_slots,
    verify_invariants,
)


def resolve_models_dir() -> Path:
    '''Locate the sidecar models/ folder in dev or PyInstaller frozen builds.'''
    if getattr(sys, 'frozen', False):
        return Path(sys.executable).resolve().parent / 'models'
    return Path(__file__).resolve().parent.parent.parent / 'models'


@dataclass
class CorrectionResult:
    '''Structured output of one punctuation correction call.'''

    text: str
    spans: list[dict[str, str]]
    added_count: int
    replaced_count: int
    removed_count: int
    elapsed_ms: float
    words_ok: bool
    lines_ok: bool


_DIFF_LINE_TOKEN_RE = re.compile(
    r'\.\.\.|[!?]{2}|(?:[^\W\d_\u0300-\u036f][\u0300-\u036f]*)+|\d+|[ \t]+|.',
    re.UNICODE,
)
_DIFF_FULL_TOKEN_RE = re.compile(
    r'\n|\.\.\.|[!?]{2}|(?:[^\W\d_\u0300-\u036f][\u0300-\u036f]*)+|\d+|[ \t]+|.',
    re.UNICODE,
)


def build_diff_spans(original: str, corrected: str) -> tuple[list[dict[str, str]], int, int, int]:
    '''Compute token-level diff spans comparing original and corrected poetry text.'''
    norm_orig = original.replace('\r\n', '\n').replace('\r', '\n')
    norm_corr = corrected.replace('\r\n', '\n').replace('\r', '\n')

    if norm_orig == norm_corr:
        return ([{'type': 'unchanged', 'text': norm_corr}] if norm_corr else [], 0, 0, 0)

    spans: list[dict[str, str]] = []
    added = 0
    replaced = 0
    removed = 0

    def _push(kind: str, text: str) -> None:
        if not text:
            return
        if spans and spans[-1]['type'] == kind:
            spans[-1]['text'] += text
        else:
            spans.append({'type': kind, 'text': text})

    def _push_trimmed_change(kind: str, text: str) -> None:
        lead_len = len(text) - len(text.lstrip(' \t'))
        trail_len = len(text) - len(text.rstrip(' \t'))
        if lead_len:
            _push('unchanged', text[:lead_len])
        core_end = len(text) - trail_len if trail_len else len(text)
        core = text[lead_len:core_end]
        if core:
            _push(kind, core)
        if trail_len:
            _push('unchanged', text[core_end:])

    def _diff_tokens(o_toks: list[str], c_toks: list[str]) -> None:
        nonlocal added, replaced, removed
        matcher = difflib.SequenceMatcher(a=o_toks, b=c_toks, autojunk=False)
        for tag, i1, i2, j1, j2 in matcher.get_opcodes():
            if tag == 'equal':
                _push('unchanged', ''.join(c_toks[j1:j2]))
            elif tag == 'insert':
                ins = ''.join(c_toks[j1:j2])
                if not ins.strip():
                    _push('unchanged', ins)
                else:
                    _push_trimmed_change('added', ins)
                    added += 1
            elif tag == 'delete':
                rem = ''.join(o_toks[i1:i2])
                if rem.strip():
                    _push('removed', rem.strip(' \t'))
                    removed += 1
            elif tag == 'replace':
                old_t = ''.join(o_toks[i1:i2])
                new_t = ''.join(c_toks[j1:j2])
                old_ws = not old_t.strip()
                new_ws = not new_t.strip()
                if old_ws and new_ws:
                    _push('unchanged', new_t)
                elif new_ws and not old_ws:
                    _push('removed', old_t.strip(' \t'))
                    _push('unchanged', new_t)
                    removed += 1
                elif old_ws and not new_ws:
                    _push_trimmed_change('added', new_t)
                    added += 1
                else:
                    _push_trimmed_change('replaced', new_t)
                    replaced += 1

    orig_lines = norm_orig.split('\n')
    corr_lines = norm_corr.split('\n')

    if len(orig_lines) == len(corr_lines):
        for idx, (o_line, c_line) in enumerate(zip(orig_lines, corr_lines)):
            if idx > 0:
                _push('unchanged', '\n')
            if o_line == c_line:
                _push('unchanged', c_line)
            else:
                _diff_tokens(
                    _DIFF_LINE_TOKEN_RE.findall(o_line),
                    _DIFF_LINE_TOKEN_RE.findall(c_line),
                )
    else:
        _diff_tokens(
            _DIFF_FULL_TOKEN_RE.findall(norm_orig),
            _DIFF_FULL_TOKEN_RE.findall(norm_corr),
        )

    return (spans, added, replaced, removed)


class PunctuationEngine:
    '''Loads a local ONNX token-classification model from models/model_manifest.json.'''

    def __init__(self, models_dir: Path | None = None, intra_threads: int = 4):
        self.models_dir = Path(models_dir) if models_dir is not None else resolve_models_dir()
        manifest_path = self.models_dir / 'model_manifest.json'
        if not manifest_path.exists():
            raise FileNotFoundError(f'Missing model manifest: {manifest_path}')

        self.manifest: dict[str, Any] = json.loads(manifest_path.read_text(encoding='utf-8'))
        self.display_name: str = str(self.manifest.get('display_name', 'Local ONNX'))
        self.model_name: str = str(self.manifest.get('name', 'unknown'))
        self.pooling: str = str(self.manifest.get('pooling', 'first'))
        self.lowercase_input: bool = bool(self.manifest.get('lowercase_input', True))
        self.max_chunk_tokens: int = int(self.manifest.get('max_chunk_tokens', 400))
        self.overlap_tokens: int = int(self.manifest.get('overlap_tokens', 60))
        self.id2label: dict[int, str] = {
            int(k): str(v) for k, v in self.manifest['label_map'].items()
        }

        model_path = self.models_dir / self.manifest['model_file']
        tok_path = self.models_dir / self.manifest['tokenizer_file']
        if not model_path.exists():
            raise FileNotFoundError(f'Missing ONNX model file: {model_path}')
        if not tok_path.exists():
            raise FileNotFoundError(f'Missing tokenizer file: {tok_path}')

        self.tokenizer = Tokenizer.from_file(str(tok_path))
        self.tokenizer.truncation = None
        self.tokenizer.padding = None
        self._tok = self.tokenizer.compile() if hasattr(self.tokenizer, 'compile') else self.tokenizer
        empty_ids = list(self._tok.encode('', add_special_tokens=True).ids)
        self._cls_ids = empty_ids[:1] if len(empty_ids) >= 2 else []
        self._sep_ids = empty_ids[1:2] if len(empty_ids) >= 2 else []

        opts = ort.SessionOptions()
        opts.intra_op_num_threads = intra_threads
        opts.inter_op_num_threads = 1
        opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        self.session = ort.InferenceSession(
            str(model_path),
            sess_options=opts,
            providers=['CPUExecutionProvider'],
        )
        self.input_names = {inp.name for inp in self.session.get_inputs()}

    def _run_word_chunk(self, chunk_words: list[str]) -> list[int]:
        enc_inputs = [chunk_words[0]] + [' ' + w for w in chunk_words[1:]]
        word_encs = self._tok.encode_batch(enc_inputs, add_special_tokens=False)

        ids: list[int] = list(self._cls_ids)
        word_spans: list[tuple[int, int]] = []
        for we in word_encs:
            w_ids = list(we.ids)
            start = len(ids)
            ids.extend(w_ids)
            word_spans.append((start, len(ids)))
        ids.extend(self._sep_ids)

        feeds: dict[str, np.ndarray] = {'input_ids': np.array([ids], dtype=np.int64)}
        if 'attention_mask' in self.input_names:
            feeds['attention_mask'] = np.ones((1, len(ids)), dtype=np.int64)
        if 'token_type_ids' in self.input_names:
            feeds['token_type_ids'] = np.zeros((1, len(ids)), dtype=np.int64)

        logits = self.session.run(None, feeds)[0][0]
        pred_ids = np.argmax(logits, axis=-1).tolist()

        word_preds: list[int] = []
        for s, e in word_spans:
            if e <= s:
                word_preds.append(-1)
            elif self.pooling == 'first':
                word_preds.append(int(pred_ids[s]))
            else:
                word_preds.append(int(pred_ids[e - 1]))
        return word_preds

    def predict_words(self, words: list[str]) -> list[str]:
        if not words:
            return []

        proc_words = [w.lower() if self.lowercase_input else w for w in words]
        max_words = max(40, self.max_chunk_tokens // 3)
        overlap_words = max(12, self.overlap_tokens // 3)

        marks = [''] * len(words)
        start_w = 0
        n = len(proc_words)

        while start_w < n:
            end_w = min(n, start_w + max_words)
            chunk_words = proc_words[start_w:end_w]

            enc_inputs = [chunk_words[0]] + [' ' + w for w in chunk_words[1:]]
            tok_len = len(self._cls_ids) + len(self._sep_ids) + sum(
                len(e.ids) for e in self._tok.encode_batch(enc_inputs, add_special_tokens=False)
            )
            while tok_len > 500 and len(chunk_words) > 20:
                end_w = start_w + (len(chunk_words) * 3) // 4
                chunk_words = proc_words[start_w:end_w]
                enc_inputs = [chunk_words[0]] + [' ' + w for w in chunk_words[1:]]
                tok_len = len(self._cls_ids) + len(self._sep_ids) + sum(
                    len(e.ids) for e in self._tok.encode_batch(enc_inputs, add_special_tokens=False)
                )

            word_preds = self._run_word_chunk(chunk_words)

            margin = overlap_words // 2
            keep_start = 0 if start_w == 0 else margin
            keep_end = (end_w - start_w) if end_w == n else (end_w - start_w) - margin

            for local_w in range(keep_start, keep_end):
                chosen = word_preds[local_w]
                if chosen >= 0:
                    marks[start_w + local_w] = canonicalize_mark(self.id2label.get(chosen, ''))

            if end_w == n:
                break
            start_w = max(start_w + 1, end_w - overlap_words)

        return marks

    def correct_text(
        self,
        text: str,
        mode: str = 'full',
        capitalize_lines: bool = False,
    ) -> CorrectionResult:
        '''Correct punctuation in one poem or stanza block while preserving words & lines.'''
        t0 = time.perf_counter()
        if not text or not text.strip():
            return CorrectionResult(
                text=text,
                spans=[{'type': 'unchanged', 'text': text}] if text else [],
                added_count=0,
                replaced_count=0,
                removed_count=0,
                elapsed_ms=0.0,
                words_ok=True,
                lines_ok=True,
            )

        slots = parse_poetry_slots(text)
        if not slots:
            return CorrectionResult(
                text=text,
                spans=[{'type': 'unchanged', 'text': text}],
                added_count=0,
                replaced_count=0,
                removed_count=0,
                elapsed_ms=0.0,
                words_ok=True,
                lines_ok=True,
            )

        predicted_marks = [''] * len(slots)
        for idxs in group_slots_by_stanza(slots):
            words = [slots[i].word for i in idxs]
            group_marks = self.predict_words(words)
            for i, m in zip(idxs, group_marks):
                predicted_marks[i] = m

        corrected = merge_punctuation(
            slots,
            predicted_marks,
            mode=mode,
            capitalize_lines=capitalize_lines,
            normalize_typo=True,
            original_text=text,
        )
        words_ok, lines_ok = verify_invariants(text, corrected, capitalize_lines=capitalize_lines)
        if not (words_ok and lines_ok):
            # Hard safety fallback: never return mutated words or broken lines
            corrected = text
            words_ok = True
            lines_ok = True

        spans, added, replaced, removed = build_diff_spans(text, corrected)
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)
        return CorrectionResult(
            text=corrected,
            spans=spans,
            added_count=added,
            replaced_count=replaced,
            removed_count=removed,
            elapsed_ms=elapsed_ms,
            words_ok=words_ok,
            lines_ok=lines_ok,
        )
