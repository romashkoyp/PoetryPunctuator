'''Promote the winning benchmarked model (rupunct_big_int8) into sidecar models/.'''

from __future__ import annotations

import json
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from benchmark.candidates import _decode_rupunct_label

INT8_SRC = ROOT / 'benchmark' / 'models_cache' / 'rupunct_big_int8' / 'model_int8.onnx'
TOK_SRC = ROOT / 'benchmark' / 'models_cache' / 'rupunct_big_fp32' / 'tokenizer.json'
ID2LABEL_SRC = ROOT / 'benchmark' / 'models_cache' / 'rupunct_big_fp32' / 'id2label.json'
MODELS_DIR = ROOT / 'models'


def main() -> None:
    for p in (INT8_SRC, TOK_SRC, ID2LABEL_SRC):
        if not p.exists():
            raise FileNotFoundError(f'Missing benchmark artifact: {p}')

    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    shutil.copy2(INT8_SRC, MODELS_DIR / 'model_int8.onnx')
    shutil.copy2(TOK_SRC, MODELS_DIR / 'tokenizer.json')

    raw_map = json.loads(ID2LABEL_SRC.read_text(encoding='utf-8'))
    label_map = {str(k): _decode_rupunct_label(str(v)) for k, v in raw_map.items()}

    manifest = {
        'name': 'rupunct_big_int8',
        'display_name': 'RUPunct Big (INT8)',
        'model_file': 'model_int8.onnx',
        'tokenizer_file': 'tokenizer.json',
        'family': 'rupunct',
        'pooling': 'first',
        'lowercase_input': True,
        'max_chunk_tokens': 400,
        'overlap_tokens': 60,
        'label_map': label_map,
    }
    manifest_path = MODELS_DIR / 'model_manifest.json'
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')

    total_mb = sum(f.stat().st_size for f in MODELS_DIR.iterdir() if f.is_file()) / (1024 * 1024)
    print(f'Installed winning model to {MODELS_DIR} ({total_mb:.1f} MB total)')
    for f in sorted(MODELS_DIR.iterdir()):
        if f.is_file():
            print(f'  {f.name}: {f.stat().st_size / (1024 * 1024):.1f} MB')


if __name__ == '__main__':
    main()
