'''Live integration tests using the promoted ONNX model in models/.'''

from pathlib import Path

from docx import Document
from fastapi.testclient import TestClient
import pytest

from app.core.engine import PunctuationEngine, resolve_models_dir
from app.server import create_app

MANIFEST_EXISTS = (resolve_models_dir() / 'model_manifest.json').exists()

pytestmark = pytest.mark.skipif(
    not MANIFEST_EXISTS,
    reason='Winning model not installed in models/',
)


@pytest.fixture(scope='module')
def live_engine() -> PunctuationEngine:
    return PunctuationEngine()


def test_live_bereza_full_mode(live_engine: PunctuationEngine):
    src = 'Белая берёза\nПод моим окном\nПринакрылась снегом\nТочно серебром'
    res = live_engine.correct_text(src, mode='full', capitalize_lines=False)
    assert res.words_ok is True
    assert res.lines_ok is True
    assert 'Принакрылась снегом,' in res.text
    assert 'Точно серебром.' in res.text
    assert res.added_count >= 2


def test_live_gentle_mode_preserves_strong_marks(live_engine: PunctuationEngine):
    src = 'С добрым утром! Как дела?\nВот заря — и светло кругом'
    res = live_engine.correct_text(src, mode='gentle', capitalize_lines=False)
    assert res.words_ok is True
    assert res.lines_ok is True
    assert 'утром!' in res.text
    assert 'дела?' in res.text
    assert 'заря —' in res.text


def test_live_capitalize_lines_toggle(live_engine: PunctuationEngine):
    src = 'белая берёза\nпод моим окном'
    res = live_engine.correct_text(src, mode='full', capitalize_lines=True)
    assert res.words_ok is True
    assert res.lines_ok is True
    assert res.text.startswith('Белая ')
    assert '\nПод ' in res.text


def test_live_server_endpoints_and_docx(live_engine: PunctuationEngine, tmp_path: Path):
    client = TestClient(create_app(engine=live_engine))
    st = client.get('/api/status')
    assert st.status_code == 200
    assert st.json()['ready'] is True
    assert st.json()['offline'] is True
    assert st.json()['model_name'] == 'rupunct_big_int8'

    txt_res = client.post('/api/correct/text', json={
        'text': 'Белая берёза\nПод моим окном\nПринакрылась снегом\nТочно серебром',
        'mode': 'full',
        'capitalize_lines': False,
    })
    assert txt_res.status_code == 200
    assert 'снегом,' in txt_res.json()['text']

    src_docx = tmp_path / 'test_poem.docx'
    doc = Document()
    doc.add_paragraph('Берёза').runs[0].bold = True
    doc.add_paragraph('')
    doc.add_paragraph('Белая берёза')
    doc.add_paragraph('Под моим окном')
    doc.add_paragraph('Принакрылась снегом')
    doc.add_paragraph('Точно серебром')
    doc.save(str(src_docx))

    f_res = client.post('/api/correct/files', json={
        'paths': [str(src_docx)],
        'mode': 'full',
        'capitalize_lines': False,
    })
    assert f_res.status_code == 200
    item = f_res.json()['results'][0]
    assert item['status'] == 'ok'
    out_doc = Document(item['output_path'])
    assert out_doc.paragraphs[0].text == 'Берёза'
    assert out_doc.paragraphs[4].text == 'Принакрылась снегом,'
    assert out_doc.paragraphs[5].text == 'Точно серебром.'
