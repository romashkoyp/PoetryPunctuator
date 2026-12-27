'''Unit tests for Russian typography normalization and line capitalization.'''

from app.core.typography import apply_line_capitalization, normalize_typography


def test_spaced_dash_normalized_and_intraword_hyphen_preserved():
    src = 'Я помню из-за леса - по-прежнему светло - \nКое-кто идёт.'
    out = normalize_typography(src)
    assert 'из-за' in out
    assert 'по-прежнему' in out
    assert 'Кое-кто' in out
    assert 'леса — по-прежнему' in out
    assert 'светло —\n' in out


def test_ellipsis_and_spaces_around_punct():
    src = 'Привет , мир…  как  дела ?  Отлично !'
    out = normalize_typography(src)
    assert out == 'Привет, мир... как дела? Отлично!'


def test_straight_quotes_to_guillemets():
    src = 'Он сказал: "Здравствуй, друг!"'
    out = normalize_typography(src)
    assert out == 'Он сказал: «Здравствуй, друг!»'


def test_multiline_quotes_in_stanza():
    src = 'Он сказал: "Первая строка,\nВторая строка!"'
    out = normalize_typography(src)
    assert out == 'Он сказал: «Первая строка,\nВторая строка!»'


def test_line_breaks_preserved():
    src = 'Строка 1\nСтрока 2\n\nСтрока 3\nСтрока 4'
    assert normalize_typography(src) == src


def test_apply_line_capitalization_skips_leading_dash_and_quote():
    src = '— белая берёза\n«под моим окном»\nпринакрылась снегом.'
    out = apply_line_capitalization(src)
    assert out == '— Белая берёза\n«Под моим окном»\nПринакрылась снегом.'
