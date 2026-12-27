'''Local loopback FastAPI server for PoetryPunctuator desktop UI.'''

from __future__ import annotations

import base64
from dataclasses import asdict
from pathlib import Path
import sys
import tempfile
from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app.core.docx_processor import (
    EngineProtocol,
    export_text_to_docx,
    extract_file_text,
    extract_upload_text,
    process_docx_file,
    process_txt_file,
    resolve_output_path,
)
from app.core.engine import PunctuationEngine


def _resolve_static_dir() -> Path:
    if getattr(sys, 'frozen', False):
        base = Path(getattr(sys, '_MEIPASS', Path(sys.executable).resolve().parent))
    else:
        base = Path(__file__).resolve().parent.parent
    return base / 'app' / 'static'


class TextRequest(BaseModel):
    text: str = ''
    mode: str = Field(default='full', pattern='^(full|gentle)$')
    capitalize_lines: bool = False


class FilesRequest(BaseModel):
    paths: list[str]
    output_dir: str | None = None
    mode: str = Field(default='full', pattern='^(full|gentle)$')
    capitalize_lines: bool = False
    include_preview: bool | None = None


class FilePreviewRequest(BaseModel):
    path: str


class SaveDocxRequest(BaseModel):
    text: str
    output_path: str | None = None


def create_app(engine: EngineProtocol | None = None) -> FastAPI:
    '''Create the FastAPI application with an optional injected engine (for tests).'''
    app = FastAPI(title='Пунктуация стихов', docs_url=None, redoc_url=None)
    state: dict[str, Any] = {'engine': engine, 'load_error': ''}

    @app.middleware('http')
    async def disable_static_cache(request: Request, call_next):
        response = await call_next(request)
        if not request.url.path.startswith('/api/'):
            response.headers['Cache-Control'] = 'no-store'
        return response

    def _get_engine() -> EngineProtocol:
        if state['engine'] is None:
            try:
                state['engine'] = PunctuationEngine()
                state['load_error'] = ''
            except Exception as exc:
                state['load_error'] = str(exc)
                raise HTTPException(
                    status_code=503,
                    detail=f'Локальная модель не загружена: {exc}',
                ) from exc
        return state['engine']

    @app.get('/api/status')
    def api_status():
        if state['engine'] is None:
            try:
                state['engine'] = PunctuationEngine()
                state['load_error'] = ''
            except Exception as exc:
                state['load_error'] = str(exc)
                return {
                    'ready': False,
                    'offline': True,
                    'model_name': '',
                    'display_name': '',
                    'error': str(exc),
                }
        eng = state['engine']
        return {
            'ready': True,
            'offline': True,
            'model_name': getattr(eng, 'model_name', 'local-onnx'),
            'display_name': getattr(eng, 'display_name', 'Локальная ONNX-модель'),
            'error': '',
        }

    @app.post('/api/correct/text')
    def api_correct_text(req: TextRequest):
        eng = _get_engine()
        res = eng.correct_text(
            req.text,
            mode=req.mode,
            capitalize_lines=req.capitalize_lines,
        )
        return asdict(res)

    @app.post('/api/preview/file')
    def api_preview_file(req: FilePreviewRequest):
        src = Path(req.path)
        if not src.exists() or not src.is_file():
            raise HTTPException(status_code=404, detail='Файл не найден')
        if src.suffix.lower() not in ('.docx', '.txt'):
            raise HTTPException(
                status_code=400,
                detail='Поддерживаются только файлы .docx и .txt',
            )
        try:
            text = extract_file_text(src)
        except Exception as exc:
            raise HTTPException(
                status_code=400,
                detail=f'Не удалось прочитать файл: {exc}',
            ) from exc
        return {'filename': src.name, 'text': text}

    @app.post('/api/preview/upload')
    async def api_preview_upload(file: UploadFile = File(...)):
        filename = Path(file.filename or 'poem.txt').name
        if Path(filename).suffix.lower() not in ('.docx', '.txt'):
            raise HTTPException(
                status_code=400,
                detail='Поддерживаются только файлы .docx и .txt',
            )
        try:
            text = extract_upload_text(filename, await file.read())
        except Exception as exc:
            raise HTTPException(
                status_code=400,
                detail=f'Не удалось прочитать файл: {exc}',
            ) from exc
        return {'filename': filename, 'text': text}

    @app.post('/api/correct/files')
    def api_correct_files(req: FilesRequest):
        eng = _get_engine()
        out_dir = Path(req.output_dir) if req.output_dir else None
        if out_dir is not None:
            out_dir.mkdir(parents=True, exist_ok=True)

        want_preview = (
            req.include_preview if req.include_preview is not None else (len(req.paths) == 1)
        )

        results: list[dict[str, Any]] = []
        for raw_path in req.paths:
            src = Path(raw_path)
            if not src.exists() or not src.is_file():
                results.append({
                    'input_path': raw_path,
                    'output_path': '',
                    'poem_count': 0,
                    'skipped_blocks': 0,
                    'added_count': 0,
                    'replaced_count': 0,
                    'removed_count': 0,
                    'elapsed_ms': 0.0,
                    'status': 'error',
                    'error': 'Файл не найден',
                    'original_text': '',
                    'corrected_text': '',
                    'spans': [],
                })
                continue

            suffix = src.suffix.lower()
            try:
                if suffix == '.docx':
                    res = process_docx_file(
                        src,
                        eng,
                        output_dir=out_dir,
                        mode=req.mode,
                        capitalize_lines=req.capitalize_lines,
                        include_diff=want_preview,
                    )
                elif suffix == '.txt':
                    res = process_txt_file(
                        src,
                        eng,
                        output_dir=out_dir,
                        mode=req.mode,
                        capitalize_lines=req.capitalize_lines,
                        include_diff=want_preview,
                    )
                else:
                    results.append({
                        'input_path': str(src),
                        'output_path': '',
                        'poem_count': 0,
                        'skipped_blocks': 0,
                        'added_count': 0,
                        'replaced_count': 0,
                        'removed_count': 0,
                        'elapsed_ms': 0.0,
                        'status': 'error',
                        'error': f'Неподдерживаемый формат: {suffix} (нужны .docx или .txt)',
                        'original_text': '',
                        'corrected_text': '',
                        'spans': [],
                    })
                    continue
                results.append(asdict(res))
            except Exception as exc:
                results.append({
                    'input_path': str(src),
                    'output_path': '',
                    'poem_count': 0,
                    'skipped_blocks': 0,
                    'added_count': 0,
                    'replaced_count': 0,
                    'removed_count': 0,
                    'elapsed_ms': 0.0,
                    'status': 'error',
                    'error': str(exc),
                    'original_text': '',
                    'corrected_text': '',
                    'spans': [],
                })

        return {'results': results}

    @app.post('/api/correct/upload')
    async def api_correct_upload(
        file: UploadFile = File(...),
        mode: str = Form('full'),
        capitalize_lines: bool = Form(False),
    ):
        '''Browser-mode fallback: accept uploaded .docx/.txt and return corrected file.'''
        eng = _get_engine()
        if mode not in ('full', 'gentle'):
            raise HTTPException(status_code=400, detail='Недопустимый режим')

        filename = Path(file.filename or 'poem.docx').name
        suffix = Path(filename).suffix.lower()
        if suffix not in ('.docx', '.txt'):
            raise HTTPException(status_code=400, detail='Поддерживаются только файлы .docx и .txt')

        tmp_dir = Path(tempfile.mkdtemp(prefix='poetry_punct_'))
        src_path = tmp_dir / filename
        src_path.write_bytes(await file.read())

        if suffix == '.docx':
            res = process_docx_file(src_path, eng, output_dir=tmp_dir, mode=mode, capitalize_lines=capitalize_lines)
        else:
            res = process_txt_file(src_path, eng, output_dir=tmp_dir, mode=mode, capitalize_lines=capitalize_lines)

        out_path = Path(res.output_path)
        return FileResponse(
            path=str(out_path),
            filename=out_path.name,
            media_type='application/octet-stream',
        )

    @app.post('/api/correct/upload-result')
    async def api_correct_upload_result(
        file: UploadFile = File(...),
        mode: str = Form('gentle'),
        include_diff: bool = Form(False),
    ):
        '''Browser-mode endpoint returning JSON metadata, optional diff spans, and base64 file.'''
        eng = _get_engine()
        if mode not in ('full', 'gentle'):
            raise HTTPException(status_code=400, detail='Недопустимый режим')

        filename = Path(file.filename or 'poem.docx').name
        suffix = Path(filename).suffix.lower()
        if suffix not in ('.docx', '.txt'):
            raise HTTPException(status_code=400, detail='Поддерживаются только файлы .docx и .txt')

        tmp_dir = Path(tempfile.mkdtemp(prefix='poetry_punct_'))
        src_path = tmp_dir / filename
        src_path.write_bytes(await file.read())

        if suffix == '.docx':
            res = process_docx_file(
                src_path,
                eng,
                output_dir=tmp_dir,
                mode=mode,
                capitalize_lines=False,
                include_diff=include_diff,
            )
        else:
            res = process_txt_file(
                src_path,
                eng,
                output_dir=tmp_dir,
                mode=mode,
                capitalize_lines=False,
                include_diff=include_diff,
            )

        out_path = Path(res.output_path)
        payload = asdict(res)
        payload['output_filename'] = out_path.name
        payload['file_base64'] = base64.b64encode(out_path.read_bytes()).decode('ascii')
        return payload

    @app.post('/api/save/docx')
    def api_save_docx(req: SaveDocxRequest):
        if not req.text.strip():
            raise HTTPException(status_code=400, detail='Нет текста для сохранения')

        if req.output_path:
            target = Path(req.output_path)
            if target.suffix.lower() != '.docx':
                target = target.with_suffix('.docx')
            if target.exists():
                target = resolve_output_path(target, target.parent)
            export_text_to_docx(req.text, target)
            return JSONResponse({'status': 'ok', 'output_path': str(target)})

        tmp_dir = Path(tempfile.mkdtemp(prefix='poetry_punct_export_'))
        tmp_out = tmp_dir / 'poem_punctuated.docx'
        export_text_to_docx(req.text, tmp_out)
        return FileResponse(
            path=str(tmp_out),
            filename='poem_punctuated.docx',
            media_type='application/vnd.openxmlformats-officedocument.wordprocessingml.document',
        )

    static_dir = _resolve_static_dir()
    if static_dir.exists():
        app.mount('/', StaticFiles(directory=str(static_dir), html=True), name='static')

    return app


app = create_app()
