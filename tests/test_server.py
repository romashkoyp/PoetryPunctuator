'''Integration tests for FastAPI desktop backend endpoints.'''

import base64
from pathlib import Path

from docx import Document
from fastapi.testclient import TestClient

from app.core.engine import CorrectionResult, build_diff_spans
from app.server import create_app


class FakeEngine:
    model_name = 'fake-onnx'
    display_name = 'Fake ONNX'

    def correct_text(self, text: str, mode: str = 'full', capitalize_lines: bool = False) -> CorrectionResult:
        out = text.replace('снегом', 'снегом,')
        if mode == 'full' and out and out[-1] not in '.!?,':
            out += '.'
        if capitalize_lines and out:
            out = out[0].upper() + out[1:]
        spans, added, replaced, removed = build_diff_spans(text, out)
        return CorrectionResult(
            text=out,
            spans=spans,
            added_count=added,
            replaced_count=replaced,
            removed_count=removed,
            elapsed_ms=2.5,
            words_ok=True,
            lines_ok=True,
        )


def test_status_and_correct_text():
    client = TestClient(create_app(engine=FakeEngine()))
    r = client.get('/api/status')
    assert r.status_code == 200
    assert r.json()['ready'] is True
    assert r.json()['offline'] is True

    r2 = client.post('/api/correct/text', json={
        'text': 'принакрылась снегом',
        'mode': 'full',
        'capitalize_lines': True,
    })
    assert r2.status_code == 200
    data = r2.json()
    assert data['text'] == 'Принакрылась снегом,'
    assert data['words_ok'] is True
    assert data['lines_ok'] is True


def test_correct_files_and_save_docx(tmp_path: Path):
    client = TestClient(create_app(engine=FakeEngine()))
    src = tmp_path / 'sample.txt'
    src.write_text('принакрылась снегом', encoding='utf-8')
    out_dir = tmp_path / 'out'

    r = client.post('/api/correct/files', json={
        'paths': [str(src)],
        'output_dir': str(out_dir),
        'mode': 'full',
        'capitalize_lines': False,
    })
    assert r.status_code == 200
    item = r.json()['results'][0]
    assert item['status'] == 'ok'
    assert Path(item['output_path']).parent == out_dir

    save_target = tmp_path / 'saved.docx'
    r2 = client.post('/api/save/docx', json={
        'text': 'Белая берёза\nПод моим окном.',
        'output_path': str(save_target),
    })
    assert r2.status_code == 200
    assert save_target.exists()


def test_preview_endpoints_txt_cp1251_and_docx(tmp_path: Path):
    client = TestClient(create_app(engine=FakeEngine()))

    utf8_txt = tmp_path / 'utf8.txt'
    utf8_txt.write_text('Белая берёза\nПод моим окном', encoding='utf-8')
    r = client.post('/api/preview/file', json={'path': str(utf8_txt)})
    assert r.status_code == 200
    assert r.json() == {'filename': 'utf8.txt', 'text': 'Белая берёза\nПод моим окном'}

    cp1251_bytes = 'Мороз и солнце'.encode('cp1251')
    r_up = client.post(
        '/api/preview/upload',
        files={'file': ('cp.txt', cp1251_bytes, 'text/plain')},
    )
    assert r_up.status_code == 200
    assert r_up.json()['text'] == 'Мороз и солнце'

    docx_path = tmp_path / 'poem.docx'
    doc = Document()
    doc.add_paragraph('Строка раз')
    doc.add_paragraph('Строка два')
    doc.save(str(docx_path))

    r_doc = client.post('/api/preview/file', json={'path': str(docx_path)})
    assert r_doc.status_code == 200
    assert r_doc.json()['text'] == 'Строка раз\nСтрока два'

    r_doc_up = client.post(
        '/api/preview/upload',
        files={
            'file': (
                'poem.docx',
                docx_path.read_bytes(),
                'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
            )
        },
    )
    assert r_doc_up.status_code == 200
    assert r_doc_up.json()['text'] == 'Строка раз\nСтрока два'


def test_correct_files_single_vs_multiple_diff_preview(tmp_path: Path):
    client = TestClient(create_app(engine=FakeEngine()))
    f1 = tmp_path / 'one.txt'
    f2 = tmp_path / 'two.txt'
    f1.write_text('принакрылась снегом\nточно серебром', encoding='utf-8')
    f2.write_text('укрылась снегом\nточно серебром', encoding='utf-8')

    # Single file defaults to including preview/diff
    r_single = client.post('/api/correct/files', json={'paths': [str(f1)], 'mode': 'full'})
    assert r_single.status_code == 200
    single_item = r_single.json()['results'][0]
    assert single_item['original_text'] == 'принакрылась снегом\nточно серебром'
    assert single_item['corrected_text'] == 'принакрылась снегом,\nточно серебром.'
    assert any(sp['type'] == 'added' and sp['text'] == ',' for sp in single_item['spans'])

    # Multiple files skip preview/diff
    r_multi = client.post(
        '/api/correct/files',
        json={'paths': [str(f1), str(f2)], 'mode': 'full'},
    )
    assert r_multi.status_code == 200
    for item in r_multi.json()['results']:
        assert item['status'] == 'ok'
        assert item['original_text'] == ''
        assert item['corrected_text'] == ''
        assert item['spans'] == []


def test_upload_result_conditional_diff():
    client = TestClient(create_app(engine=FakeEngine()))
    raw = 'принакрылась снегом\nточно серебром'.encode('utf-8')

    r_with = client.post(
        '/api/correct/upload-result',
        files={'file': ('a.txt', raw, 'text/plain')},
        data={'mode': 'full', 'include_diff': 'true'},
    )
    assert r_with.status_code == 200
    d_with = r_with.json()
    assert d_with['output_filename'] == 'a_punctuated.txt'
    assert (
        base64.b64decode(d_with['file_base64']).decode('utf-8').replace('\r\n', '\n')
        == 'принакрылась снегом,\nточно серебром.'
    )
    assert any(sp['type'] == 'added' for sp in d_with['spans'])

    r_without = client.post(
        '/api/correct/upload-result',
        files={'file': ('a.txt', raw, 'text/plain')},
        data={'mode': 'full', 'include_diff': 'false'},
    )
    assert r_without.status_code == 200
    d_without = r_without.json()
    assert d_without['original_text'] == ''
    assert d_without['corrected_text'] == ''
    assert d_without['spans'] == []


def test_index_html_matches_ui_requirements():
    client = TestClient(create_app(engine=FakeEngine()))
    r = client.get('/')
    assert r.status_code == 200
    assert r.headers.get('cache-control') == 'no-store'
    html = r.text

    # Default careful mode on the left
    gentle_pos = html.index('id="mode-gentle"')
    full_pos = html.index('id="mode-full"')
    assert gentle_pos < full_pos
    assert 'id="mode-gentle" name="mode" value="gentle" checked' in html

    # Removed elements/text
    for forbidden in (
        'capitalize-lines',
        'Заглавная в начале каждой строки',
        'model-badge',
        'Локально',
        'output-folder-row',
        'Папка сохранения',
        'drop-zone',
        'id="input-text"',
    ):
        assert forbidden not in html

    # Conditional source preview starts hidden
    assert 'id="source-text-view" class="source-surface" hidden' in html
