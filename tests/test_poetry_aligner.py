'''Unit tests for poetry slot parsing, alignment, modes, and hard invariants.'''

from app.core.poetry_aligner import (
    align_seq2seq_marks,
    build_sliding_windows,
    group_slots_by_line,
    group_slots_by_stanza,
    merge_punctuation,
    parse_poetry_slots,
    verify_invariants,
)
from benchmark.metrics import evaluate_predictions, perturb_draft, strip_all_punctuation


SAMPLE_POEM = '''Белая берёза
Под моим окном
Принакрылась снегом,
Точно серебром.

На пушистых ветках
Снежною каймой —
Распустились кисти!
Белой бахромой?'''


def test_parse_slots_preserves_hyphens_and_stanzas():
    text = 'Из-за леса — по-прежнему тихо!\n\nКое-кто поёт…'
    slots = parse_poetry_slots(text)
    words = [s.word for s in slots]
    assert words == ['Из-за', 'леса', 'по-прежнему', 'тихо', 'Кое-кто', 'поёт']
    assert slots[1].trailing_dash is True
    assert slots[3].trailing_punct == '!'
    assert slots[3].is_stanza_end is True
    assert slots[4].stanza_idx == 1
    assert len(group_slots_by_stanza(slots)) == 2
    assert len(group_slots_by_line(slots)) == 2


def test_preserves_russian_combining_stress_marks():
    text = 'И хотел бы провто\u0301рить ей я'
    slots = parse_poetry_slots(text)
    assert [s.word for s in slots] == ['И', 'хотел', 'бы', 'провто\u0301рить', 'ей', 'я']
    out = merge_punctuation(slots, ['', '', '', '', '', '.'], mode='full', original_text=text)
    assert out == 'И хотел бы провто\u0301рить ей я.'
    assert verify_invariants(text, out) == (True, True)


def test_full_mode_replaces_all_marks_and_preserves_words_lines():
    stripped = strip_all_punctuation(SAMPLE_POEM)
    slots = parse_poetry_slots(stripped)
    by_word = {s.word: i for i, s in enumerate(slots)}
    preds = [''] * len(slots)
    preds[by_word['снегом']] = ','
    preds[by_word['серебром']] = '.'
    preds[by_word['бахромой']] = '!'

    out = merge_punctuation(slots, preds, mode='full', original_text=stripped)
    words_ok, lines_ok = verify_invariants(stripped, out)
    assert words_ok is True
    assert lines_ok is True
    assert 'снегом,\n' in out
    assert 'серебром.\n\n' in out
    assert out.endswith('бахромой!')


def test_gentle_mode_preserves_strong_author_marks():
    slots = parse_poetry_slots(SAMPLE_POEM)
    by_word = {s.word: i for i, s in enumerate(slots)}
    # Model tries to erase '—', '!', '?' and replace them with ',' or '.'
    preds = [''] * len(slots)
    preds[by_word['каймой']] = ','   # author had '—' -> must keep '—'
    preds[by_word['кисти']] = '.'    # author had '!' -> must keep '!'
    preds[by_word['бахромой']] = '.' # author had '?' -> must keep '?'
    preds[by_word['снегом']] = ','   # weak slot -> takes ','

    out = merge_punctuation(slots, preds, mode='gentle', original_text=SAMPLE_POEM)
    assert 'каймой —\n' in out
    assert 'кисти!\n' in out
    assert 'бахромой?' in out
    assert 'снегом,\n' in out
    assert verify_invariants(SAMPLE_POEM, out) == (True, True)


def test_capitalize_lines_toggle():
    src = 'белая берёза\nпод моим окном'
    slots = parse_poetry_slots(src)
    out = merge_punctuation(slots, ['', '', '', '', '.'], mode='full', capitalize_lines=True, original_text=src)
    assert out == 'Белая берёза\nПод моим окном.'
    assert verify_invariants(src, out, capitalize_lines=False) == (False, True)
    assert verify_invariants(src, out, capitalize_lines=True) == (True, True)


def test_align_seq2seq_blocks_word_hallucinations():
    orig = 'Белая берёза\nПод моим окном'
    slots = parse_poetry_slots(orig)
    # Hallucinated word change ('берёза' -> 'сосна') must be ignored
    gen = 'Белая сосна,\nПод моим окном.'
    marks = align_seq2seq_marks(slots, gen)
    out = merge_punctuation(slots, marks, mode='full', original_text=orig)
    assert 'берёза' in out
    assert 'сосна' not in out
    assert verify_invariants(orig, out) == (True, True)


def test_sliding_windows_cover_full_range():
    wins = build_sliding_windows(450, window_size=180, stride=120)
    covered = set()
    for _, _, ks, ke in wins:
        covered.update(range(ks, ke))
    assert covered == set(range(450))


def test_strip_and_perturb_and_evaluate():
    stripped = strip_all_punctuation(SAMPLE_POEM)
    assert ',' not in stripped
    assert '.' not in stripped
    assert '!' not in stripped
    assert '?' not in stripped
    assert '—' not in stripped
    assert verify_invariants(SAMPLE_POEM, stripped) == (True, True)

    perturbed = perturb_draft(SAMPLE_POEM, seed=42)
    assert verify_invariants(SAMPLE_POEM, perturbed) == (True, True)
    assert '!' in perturbed
    assert '?' in perturbed
    assert '—' in perturbed

    perfect = evaluate_predictions([SAMPLE_POEM], [SAMPLE_POEM])
    assert perfect['word_identity_rate'] == 1.0
    assert perfect['line_identity_rate'] == 1.0
    assert perfect['strict_micro_f1'] == 1.0
    assert perfect['soft_boundary_f1'] == 1.0
