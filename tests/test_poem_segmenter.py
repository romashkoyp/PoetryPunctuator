'''Unit tests for multi-poem document segmentation.'''

from app.core.poem_segmenter import ParagraphInfo, classify_paragraphs, group_poem_segments


def test_classifies_headings_dates_dividers_and_verses():
    paras = [
        ParagraphInfo(text='Берёза', style_name='Heading 1', is_bold=True, alignment='center'),
        ParagraphInfo(text=''),
        ParagraphInfo(text='Белая берёза'),
        ParagraphInfo(text='Под моим окном'),
        ParagraphInfo(text=''),
        ParagraphInfo(text='1913 г.', alignment='right'),
        ParagraphInfo(text=''),
        ParagraphInfo(text='* * *', alignment='center'),
        ParagraphInfo(text=''),
        ParagraphInfo(text='ВТОРОЙ СТИХ'),
        ParagraphInfo(text=''),
        ParagraphInfo(text='Поёт зима — аукает,'),
        ParagraphInfo(text='Мохнатый лес баюкает'),
        ParagraphInfo(text=''),
        ParagraphInfo(text='Май 1915'),
    ]
    labels = classify_paragraphs(paras)
    assert labels[0] == 'title_or_heading'
    assert labels[2] == 'verse_line'
    assert labels[3] == 'verse_line'
    assert labels[5] == 'metadata'
    assert labels[7] == 'title_or_heading'
    assert labels[9] == 'title_or_heading'
    assert labels[11] == 'verse_line'
    assert labels[12] == 'verse_line'
    assert labels[14] == 'metadata'

    segments = group_poem_segments(labels)
    assert segments == [[2, 3], [11, 12]]


def test_single_poem_with_stanzas_and_dedication():
    paras = [
        ParagraphInfo(text='И. Д. Рудинскому', is_bold=True),
        ParagraphInfo(text=''),
        ParagraphInfo(text='Посвящается другу', alignment='right'),
        ParagraphInfo(text=''),
        ParagraphInfo(text='Первая строка'),
        ParagraphInfo(text='Вторая строка'),
        ParagraphInfo(text=''),
        ParagraphInfo(text='Третья строка'),
        ParagraphInfo(text='Четвёртая строка'),
    ]
    labels = classify_paragraphs(paras)
    assert labels[0] == 'title_or_heading'
    assert labels[2] == 'metadata'
    segments = group_poem_segments(labels)
    assert segments == [[4, 5, 6, 7, 8]]


def test_roman_numeral_section_skipped():
    paras = [
        ParagraphInfo(text='II'),
        ParagraphInfo(text=''),
        ParagraphInfo(text='Тихо в чаще можжевеля по обрыву.'),
    ]
    labels = classify_paragraphs(paras)
    assert labels[0] == 'title_or_heading'
    assert labels[2] == 'verse_line'
    assert group_poem_segments(labels) == [[2]]
