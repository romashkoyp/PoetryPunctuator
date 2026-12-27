'''Run Wikisource Yesenin 1910-1915 punctuation benchmark across compact ONNX candidates.'''

from __future__ import annotations

import argparse
import json
from pathlib import Path
import statistics
import subprocess
import sys
import time

import psutil

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.core.poetry_aligner import (
    group_slots_by_line,
    group_slots_by_stanza,
    merge_punctuation,
    parse_poetry_slots,
)
from benchmark.candidates import CANDIDATES, OnnxPunctuator, prepare_candidate_assets
from benchmark.metrics import evaluate_predictions, perturb_draft, strip_all_punctuation

DATASET_PATH = Path(__file__).resolve().parent / 'data' / 'yesenin_1910_1915.json'
RESULTS_DIR = Path(__file__).resolve().parent / 'results'
REPORT_PATH = RESULTS_DIR / 'yesenin_benchmark.md'


def _predict_poem(
    model: OnnxPunctuator,
    input_text: str,
    chunk_mode: str = 'stanza_flat',
    mode: str = 'full',
) -> str:
    slots = parse_poetry_slots(input_text)
    if not slots:
        return input_text

    predicted_marks = [''] * len(slots)
    groups = group_slots_by_stanza(slots) if chunk_mode == 'stanza_flat' else group_slots_by_line(slots)
    for idxs in groups:
        words = [slots[i].word for i in idxs]
        group_marks = model.predict_words(words)
        for i, m in zip(idxs, group_marks):
            predicted_marks[i] = m

    return merge_punctuation(
        slots,
        predicted_marks,
        mode=mode,
        capitalize_lines=False,
        normalize_typo=True,
        original_text=input_text,
    )


def _smoke_test(model: OnnxPunctuator) -> str:
    test_words = 'белая берёза под моим окном принакрылась снегом точно серебром'.split()
    marks = model.predict_words(test_words)
    return ' '.join(f'{w}{m}' for w, m in zip(test_words, marks))


def _run_single_candidate(
    name: str,
    chunk_mode: str = 'stanza_flat',
    run_modes: list[str] | None = None,
    save_samples: bool = False,
) -> dict:
    poems = json.loads(DATASET_PATH.read_text(encoding='utf-8'))
    gold_texts = [p['text'] for p in poems]
    stripped_texts = [strip_all_punctuation(g) for g in gold_texts]
    perturbed_texts = [perturb_draft(g, seed=42) for g in gold_texts]

    spec = CANDIDATES[name]
    model_path, tok_path, id2label, _ = prepare_candidate_assets(name)

    proc = psutil.Process()
    model = OnnxPunctuator(spec, model_path, tok_path, id2label)
    smoke = _smoke_test(model)

    # Warmup run (excluded from latency stats)
    _ = _predict_poem(model, stripped_texts[0], chunk_mode=chunk_mode, mode='full')

    latencies: list[float] = []
    preds_strip: list[str] = []
    for text in stripped_texts:
        t0 = time.perf_counter()
        pred = _predict_poem(model, text, chunk_mode=chunk_mode, mode='full')
        latencies.append(time.perf_counter() - t0)
        preds_strip.append(pred)

    strip_metrics = evaluate_predictions(gold_texts, preds_strip)
    lat_sorted = sorted(latencies)
    p95_idx = min(len(lat_sorted) - 1, int(0.95 * len(lat_sorted)))

    result: dict = {
        'name': name,
        'display_name': spec.display_name,
        'chunk_mode': chunk_mode,
        'disk_mb': model.disk_mb,
        'peak_rss_mb': round(proc.memory_info().peak_wset / (1024 * 1024), 1),
        'median_sec': round(statistics.median(latencies), 3),
        'p95_sec': round(lat_sorted[p95_idx], 3),
        'smoke': smoke,
        'strip_all': strip_metrics,
    }

    if run_modes:
        draft_results: dict[str, dict] = {}
        for mode in run_modes:
            preds_draft = [
                _predict_poem(model, pt, chunk_mode=chunk_mode, mode=mode)
                for pt in perturbed_texts
            ]
            draft_results[mode] = evaluate_predictions(gold_texts, preds_draft)
        result['draft_baseline'] = evaluate_predictions(gold_texts, perturbed_texts)
        result['draft_repair'] = draft_results

    if save_samples:
        result['samples'] = [
            {
                'title': poems[i]['title'],
                'gold': gold_texts[i],
                'pred': preds_strip[i],
            }
            for i in range(min(3, len(poems)))
        ]

    return result


def _run_isolated(name: str, chunk_mode: str = 'stanza_flat', run_modes: list[str] | None = None, save_samples: bool = False) -> dict:
    '''Run one candidate in a clean subprocess so Peak RSS measurement is isolated.'''
    out_json = RESULTS_DIR / f'_tmp_{name}_{chunk_mode}.json'
    cmd = [
        sys.executable,
        __file__,
        '--single-candidate',
        name,
        '--chunk-mode',
        chunk_mode,
        '--output-json',
        str(out_json),
    ]
    if run_modes:
        cmd.extend(['--draft-modes', ','.join(run_modes)])
    if save_samples:
        cmd.append('--save-samples')

    print(f'\n>>> Running {name} ({chunk_mode}) in isolated subprocess ...')
    proc = subprocess.run(cmd, check=True)
    assert proc.returncode == 0
    data = json.loads(out_json.read_text(encoding='utf-8'))
    out_json.unlink(missing_ok=True)
    return data


def _format_markdown(
    poems: list[dict],
    main_results: list[dict],
    ablation_result: dict,
    draft_results: list[dict],
) -> str:
    total_lines = sum(p['line_count'] for p in poems)
    total_words = sum(p['word_count'] for p in poems)

    lines: list[str] = [
        '# Wikisource Yesenin 1910–1915 Punctuation Benchmark',
        '',
        f'- **Dataset:** {len(poems)} modern-orthography poems (`{total_lines}` lines, `{total_words}` words)',
        '- **Hardware target:** CPU-only Windows 11 laptop, `<= 8 GB RAM` budget (`Peak RSS <= 1.5 GB`), portable bundle `< 1 GB`',
        '- **Inference mode:** `stanza_flat` (line breaks preserved via word-index map), `Полная расстановка`',
        '',
        '## 1. Main Comparison (`strip_all` Full Restoration)',
        '',
        '| Model | Disk (MB) | Peak RSS (MB) | Median s/poem | p95 s/poem | Word/Line Lock | Strict F1 | Soft F1 | `,` F1 | `.` F1 | `—` F1 | `!` F1 | `?` F1 | `...` F1 |',
        '|---|---:|---:|---:|---:|:---:|---:|---:|---:|---:|---:|---:|---:|---:|',
    ]

    for r in main_results:
        m = r['strip_all']
        pc = m['per_class_f1']
        lock = f"{m['word_identity_rate']*100:.0f}%/{m['line_identity_rate']*100:.0f}%"
        lines.append(
            f"| {r['display_name']} | {r['disk_mb']:.1f} | {r['peak_rss_mb']:.1f} | "
            f"{r['median_sec']:.3f} | {r['p95_sec']:.3f} | {lock} | "
            f"**{m['strict_micro_f1']:.4f}** | {m['soft_boundary_f1']:.4f} | "
            f"{pc[',']:.3f} | {pc['.']:.3f} | {pc['—']:.3f} | {pc['!']:.3f} | {pc['?']:.3f} | {pc['...']:.3f} |"
        )

    lines.extend([
        '',
        '### Smoke Test Outputs',
        '',
    ])
    for r in main_results:
        lines.append(f"- **{r['name']}:** `{r['smoke']}`")

    best = max(main_results, key=lambda r: r['strip_all']['strict_micro_f1'])
    bm = best['strip_all']
    am = ablation_result['strip_all']
    lines.extend([
        '',
        f"## 2. Stanza-Flattening Ablation ({best['display_name']})",
        '',
        '| Chunking Strategy | Strict F1 | Soft F1 | `,` F1 | `.` F1 | `—` F1 | Median s/poem |',
        '|---|---:|---:|---:|---:|---:|---:|',
        f"| `stanza_flat` (poetry-aware) | **{bm['strict_micro_f1']:.4f}** | {bm['soft_boundary_f1']:.4f} | {bm['per_class_f1'][',']:.3f} | {bm['per_class_f1']['.']:.3f} | {bm['per_class_f1']['—']:.3f} | {best['median_sec']:.3f} |",
        f"| `raw_lines` (line-by-line) | {am['strict_micro_f1']:.4f} | {am['soft_boundary_f1']:.4f} | {am['per_class_f1'][',']:.3f} | {am['per_class_f1']['.']:.3f} | {am['per_class_f1']['—']:.3f} | {ablation_result['median_sec']:.3f} |",
        '',
        '## 3. Imperfect Draft Repair (`perturb_draft`: -30% weak marks, +10% wrong commas, keep `! ? ... —`)',
        '',
        '| Model | Mode | Strict F1 | Soft F1 | `,` F1 | `.` F1 | `—` F1 | `!` F1 | `?` F1 |',
        '|---|---|---:|---:|---:|---:|---:|---:|---:|',
    ])

    if draft_results:
        base = draft_results[0]['draft_baseline']
        bpc = base['per_class_f1']
        lines.append(
            f"| *(unfixed draft)* | baseline | {base['strict_micro_f1']:.4f} | {base['soft_boundary_f1']:.4f} | "
            f"{bpc[',']:.3f} | {bpc['.']:.3f} | {bpc['—']:.3f} | {bpc['!']:.3f} | {bpc['?']:.3f} |"
        )
        for dr in draft_results:
            for mode_key, label in (('full', 'Полная расстановка'), ('gentle', 'Бережный режим')):
                dm = dr['draft_repair'][mode_key]
                pc = dm['per_class_f1']
                lines.append(
                    f"| {dr['display_name']} | {label} | **{dm['strict_micro_f1']:.4f}** | {dm['soft_boundary_f1']:.4f} | "
                    f"{pc[',']:.3f} | {pc['.']:.3f} | {pc['—']:.3f} | {pc['!']:.3f} | {pc['?']:.3f} |"
                )

    samples = best.get('samples', [])
    if samples:
        lines.extend([
            '',
            f"## 4. Sample Predictions ({best['display_name']}, `strip_all`)",
            '',
        ])
        for s in samples:
            gold_preview = '\n'.join(s['gold'].split('\n')[:10])
            pred_preview = '\n'.join(s['pred'].split('\n')[:10])
            lines.extend([
                f"### {s['title']}",
                '',
                '**Gold (Wikisource):**',
                '```text',
                gold_preview,
                '```',
                '**Predicted:**',
                '```text',
                pred_preview,
                '```',
                '',
            ])

    return '\n'.join(lines) + '\n'


def main() -> None:
    parser = argparse.ArgumentParser(description='Benchmark compact Russian punctuation ONNX models on Yesenin.')
    parser.add_argument('--single-candidate', type=str, default=None)
    parser.add_argument('--chunk-mode', type=str, default='stanza_flat', choices=['stanza_flat', 'raw_lines'])
    parser.add_argument('--draft-modes', type=str, default='')
    parser.add_argument('--save-samples', action='store_true')
    parser.add_argument('--output-json', type=str, default=None)
    args = parser.parse_args()

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)

    if args.single_candidate:
        modes = [m for m in args.draft_modes.split(',') if m] if args.draft_modes else None
        res = _run_single_candidate(
            args.single_candidate,
            chunk_mode=args.chunk_mode,
            run_modes=modes,
            save_samples=args.save_samples,
        )
        assert args.output_json
        Path(args.output_json).write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding='utf-8')
        return

    if not DATASET_PATH.exists():
        raise FileNotFoundError(f'Dataset missing at {DATASET_PATH}. Run benchmark/fetch_yesenin.py first.')

    poems = json.loads(DATASET_PATH.read_text(encoding='utf-8'))
    order = ['rupunct_small_int8', 'horizon_small_int8', 'rupunct_big_fp32', 'rupunct_big_int8']

    # Pre-download / quantize before measuring runtime RSS in clean subprocesses
    print('Preparing candidate assets (download / INT8 quantization) ...')
    for name in order:
        prepare_candidate_assets(name)

    main_results: list[dict] = []
    for name in order:
        res = _run_isolated(name, chunk_mode='stanza_flat', save_samples=True)
        main_results.append(res)
        m = res['strip_all']
        print(
            f"  {name}: disk={res['disk_mb']:.1f}MB rss={res['peak_rss_mb']:.1f}MB "
            f"med={res['median_sec']:.3f}s strictF1={m['strict_micro_f1']:.4f} softF1={m['soft_boundary_f1']:.4f}"
        )

    ranked = sorted(main_results, key=lambda r: r['strip_all']['strict_micro_f1'], reverse=True)
    best_name = ranked[0]['name']
    top2_names = [r['name'] for r in ranked[:2]]

    ablation_result = _run_isolated(best_name, chunk_mode='raw_lines', save_samples=False)
    print(
        f"  ablation {best_name} raw_lines: strictF1={ablation_result['strip_all']['strict_micro_f1']:.4f} "
        f"softF1={ablation_result['strip_all']['soft_boundary_f1']:.4f}"
    )

    draft_results: list[dict] = []
    for name in top2_names:
        dr = _run_isolated(name, chunk_mode='stanza_flat', run_modes=['full', 'gentle'], save_samples=False)
        draft_results.append(dr)

    report = _format_markdown(poems, main_results, ablation_result, draft_results)
    REPORT_PATH.write_text(report, encoding='utf-8')
    print(f'\nSaved benchmark report to {REPORT_PATH}')


if __name__ == '__main__':
    main()
