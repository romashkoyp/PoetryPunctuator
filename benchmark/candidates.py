'''ONNX candidate model downloaders, quantizer, and CPU inference adapters.'''

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import time
from typing import Callable

from huggingface_hub import hf_hub_download
import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

CACHE_ROOT = Path(__file__).resolve().parent / 'models_cache'

RUPUNCT_SUFFIX_MAP = {
    'O': '',
    'PERIOD': '.',
    'COMMA': ',',
    'QUESTION': '?',
    'TIRE': '—',
    'VOSKL': '!',
    'DVOETOCHIE': ':',
    'PERIODCOMMA': ';',
    'DEFIS': '',
    'QUESTIONVOSKL': '?!',
    'MNOGOTOCHIE': '...',
}

HORIZON_LABEL_MAP = {
    '0': '',
    '.': '.',
    ',': ',',
    '?': '?',
    '-': '—',
    ':': ':',
}


@dataclass(frozen=True)
class CandidateSpec:
    name: str
    display_name: str
    family: str  # 'rupunct' | 'horizon'
    pooling: str  # 'first' | 'last'
    lowercase_input: bool
    max_chunk_tokens: int
    overlap_tokens: int


CANDIDATES: dict[str, CandidateSpec] = {
    'rupunct_big_fp32': CandidateSpec(
        name='rupunct_big_fp32',
        display_name='RUPunct_big (FP32 ONNX)',
        family='rupunct',
        pooling='first',
        lowercase_input=True,
        max_chunk_tokens=400,
        overlap_tokens=60,
    ),
    'rupunct_big_int8': CandidateSpec(
        name='rupunct_big_int8',
        display_name='RUPunct_big (INT8 ONNX)',
        family='rupunct',
        pooling='first',
        lowercase_input=True,
        max_chunk_tokens=400,
        overlap_tokens=60,
    ),
    'rupunct_small_int8': CandidateSpec(
        name='rupunct_small_int8',
        display_name='RUPunct_small (INT8 ONNX)',
        family='rupunct',
        pooling='first',
        lowercase_input=True,
        max_chunk_tokens=400,
        overlap_tokens=60,
    ),
    'horizon_small_int8': CandidateSpec(
        name='horizon_small_int8',
        display_name='Horizon-Labs small (INT8 ONNX)',
        family='horizon',
        pooling='last',
        lowercase_input=True,
        max_chunk_tokens=400,
        overlap_tokens=50,
    ),
}


def _decode_rupunct_label(label: str) -> str:
    # Labels look like LOWER_COMMA, UPPER_PERIOD, UPPER_TOTAL_TIRE
    for prefix in ('UPPER_TOTAL_', 'UPPER_', 'LOWER_'):
        if label.startswith(prefix):
            suffix = label[len(prefix) :]
            return RUPUNCT_SUFFIX_MAP.get(suffix, '')
    return RUPUNCT_SUFFIX_MAP.get(label, '')


def _download_files(repo_id: str, filenames: list[str], target_dir: Path) -> dict[str, Path]:
    target_dir.mkdir(parents=True, exist_ok=True)
    paths: dict[str, Path] = {}
    for fname in filenames:
        dest = target_dir / fname
        if dest.exists() and dest.stat().st_size > 0:
            paths[fname] = dest
            continue
        print(f'  Downloading {repo_id}/{fname} ...')
        downloaded = hf_hub_download(
            repo_id=repo_id,
            filename=fname,
            local_dir=str(target_dir),
        )
        paths[fname] = Path(downloaded)
    return paths


def prepare_candidate_assets(name: str) -> tuple[Path, Path, dict[int, str], float]:
    '''Ensure ONNX model + tokenizer + id2label exist locally. Returns (model_path, tok_path, id2label, size_mb).'''
    if name == 'rupunct_big_fp32':
        out_dir = CACHE_ROOT / 'rupunct_big_fp32'
        files = _download_files(
            'IcPlus/rupunct-onnx',
            ['model.onnx', 'tokenizer.json', 'id2label.json'],
            out_dir,
        )
        model_path = files['model.onnx']
        tok_path = files['tokenizer.json']
        raw_map = json.loads(files['id2label.json'].read_text(encoding='utf-8'))
        id2label = {int(k): _decode_rupunct_label(str(v)) for k, v in raw_map.items()}
        size_mb = model_path.stat().st_size / (1024 * 1024)
        return model_path, tok_path, id2label, size_mb

    if name == 'rupunct_big_int8':
        fp32_model, tok_path, id2label, _ = prepare_candidate_assets('rupunct_big_fp32')
        out_dir = CACHE_ROOT / 'rupunct_big_int8'
        out_dir.mkdir(parents=True, exist_ok=True)
        int8_model = out_dir / 'model_int8.onnx'
        if not int8_model.exists() or int8_model.stat().st_size == 0:
            from onnxruntime.quantization import QuantType, quantize_dynamic

            print(f'  Quantizing {fp32_model.name} -> {int8_model.name} (INT8 dynamic) ...')
            t0 = time.monotonic()
            quantize_dynamic(
                model_input=str(fp32_model),
                model_output=str(int8_model),
                weight_type=QuantType.QInt8,
            )
            print(f'  Quantization finished in {time.monotonic() - t0:.1f}s')
        size_mb = int8_model.stat().st_size / (1024 * 1024)
        return int8_model, tok_path, id2label, size_mb

    if name == 'rupunct_small_int8':
        out_dir = CACHE_ROOT / 'rupunct_small_int8'
        files = _download_files(
            'ekhodzitsky/rupunct-small-onnx',
            ['rupunct_small_int8.onnx', 'tokenizer.json', 'config.json'],
            out_dir,
        )
        model_path = files['rupunct_small_int8.onnx']
        tok_path = files['tokenizer.json']
        cfg = json.loads(files['config.json'].read_text(encoding='utf-8'))
        raw_map = cfg['id2label']
        id2label = {int(k): _decode_rupunct_label(str(v)) for k, v in raw_map.items()}
        size_mb = model_path.stat().st_size / (1024 * 1024)
        return model_path, tok_path, id2label, size_mb

    if name == 'horizon_small_int8':
        out_dir = CACHE_ROOT / 'horizon_small_int8'
        files = _download_files(
            'Horizon-Labs/punctuation-restoration-small',
            ['onnx/model_quantized.onnx', 'tokenizer.json', 'config.json'],
            out_dir,
        )
        model_path = files['onnx/model_quantized.onnx']
        tok_path = files['tokenizer.json']
        cfg = json.loads(files['config.json'].read_text(encoding='utf-8'))
        raw_map = cfg['id2label']
        id2label = {int(k): HORIZON_LABEL_MAP.get(str(v), '') for k, v in raw_map.items()}
        size_mb = model_path.stat().st_size / (1024 * 1024)
        return model_path, tok_path, id2label, size_mb

    raise ValueError(f'Unknown candidate: {name}')


def _folder_size_mb(model_path: Path, tok_path: Path) -> float:
    total = model_path.stat().st_size + tok_path.stat().st_size
    return total / (1024 * 1024)


class OnnxPunctuator:
    '''CPU-only ONNX Runtime wrapper for token-classification punctuation models.'''

    def __init__(self, spec: CandidateSpec, model_path: Path, tok_path: Path, id2label: dict[int, str]):
        self.spec = spec
        self.model_path = model_path
        self.tok_path = tok_path
        self.id2label = id2label
        self.disk_mb = round(_folder_size_mb(model_path, tok_path), 1)

        self.tokenizer = Tokenizer.from_file(str(tok_path))
        # Disable truncation/padding; we chunk manually with exact overlaps
        self.tokenizer.truncation = None
        self.tokenizer.padding = None
        # tokenizers 1.x uses compile(); keep 0.2x fallback
        self._tok = self.tokenizer.compile() if hasattr(self.tokenizer, 'compile') else self.tokenizer
        empty_ids = list(self._tok.encode('', add_special_tokens=True).ids)
        self._cls_ids = empty_ids[:1] if len(empty_ids) >= 2 else []
        self._sep_ids = empty_ids[1:2] if len(empty_ids) >= 2 else []

        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 4
        opts.inter_op_num_threads = 1
        opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        self.session = ort.InferenceSession(
            str(model_path),
            sess_options=opts,
            providers=['CPUExecutionProvider'],
        )
        self.input_names = {inp.name for inp in self.session.get_inputs()}

    def _run_word_chunk(self, chunk_words: list[str]) -> list[int]:
        '''Run model on pre-tokenized words and return one predicted label id per word.'''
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

        input_ids = np.array([ids], dtype=np.int64)
        feeds: dict[str, np.ndarray] = {'input_ids': input_ids}
        if 'attention_mask' in self.input_names:
            feeds['attention_mask'] = np.ones((1, len(ids)), dtype=np.int64)
        if 'token_type_ids' in self.input_names:
            feeds['token_type_ids'] = np.zeros((1, len(ids)), dtype=np.int64)

        logits = self.session.run(None, feeds)[0][0]  # [seq, num_labels]
        pred_ids = np.argmax(logits, axis=-1).tolist()

        word_preds: list[int] = []
        for s, e in word_spans:
            if e <= s:
                word_preds.append(-1)
            elif self.spec.pooling == 'first':
                word_preds.append(int(pred_ids[s]))
            else:
                word_preds.append(int(pred_ids[e - 1]))
        return word_preds

    def predict_words(self, words: list[str]) -> list[str]:
        '''Predict one canonical trailing punctuation mark per word in `words`.'''
        if not words:
            return []

        proc_words = [w.lower() if self.spec.lowercase_input else w for w in words]
        # Chunk conservatively by word count so subword length stays well below 512
        max_words = max(40, self.spec.max_chunk_tokens // 3)
        overlap_words = max(12, self.spec.overlap_tokens // 3)

        marks = [''] * len(words)
        start_w = 0
        n = len(proc_words)

        while start_w < n:
            end_w = min(n, start_w + max_words)
            chunk_words = proc_words[start_w:end_w]

            # Check subword count safety; shrink window if oversized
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
                    marks[start_w + local_w] = self.id2label.get(chosen, '')

            if end_w == n:
                break
            start_w = max(start_w + 1, end_w - overlap_words)

        return marks
