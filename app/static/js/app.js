(() => {
  'use strict';

  const MODE_HINTS = {
    gentle: 'Сохраняет ваши «!», «?», «...» и «—», исправляет запятые, точки, двоеточия.',
    full: 'Расставляет все знаки заново (подходит и для текста без пунктуации).',
  };

  const state = {
    queuedPaths: [],      // Native PyWebView absolute file paths
    queuedFiles: [],      // Browser-mode File objects fallback
    correctedText: '',
    hasSingleResult: false,
    previewRequestId: 0,
    isProcessing: false,
  };

  const el = {
    form: document.getElementById('correct-form'),
    modeGentle: document.getElementById('mode-gentle'),
    modeFull: document.getElementById('mode-full'),
    modeHint: document.getElementById('mode-hint'),
    clearBtn: document.getElementById('clear-btn'),
    pickFilesBtn: document.getElementById('pick-files-btn'),
    browserFileInput: document.getElementById('browser-file-input'),
    fileQueue: document.getElementById('file-queue'),
    sourceTextView: document.getElementById('source-text-view'),
    sourcePreview: document.getElementById('source-preview'),
    submitBtn: document.getElementById('submit-btn'),
    highlightToggleLabel: document.getElementById('highlight-toggle-label'),
    highlightToggle: document.getElementById('highlight-toggle'),
    diffLegend: document.getElementById('diff-legend'),
    outputTextView: document.getElementById('output-text-view'),
    outputPlaceholder: document.getElementById('output-placeholder'),
    outputPreview: document.getElementById('output-preview'),
    outputFilesView: document.getElementById('output-files-view'),
    statsBar: document.getElementById('stats-bar'),
    copyBtn: document.getElementById('copy-btn'),
    saveDocxBtn: document.getElementById('save-docx-btn'),
    announcer: document.getElementById('live-announcer'),
  };

  function hasPyWebViewAPI() {
    return Boolean(window.pywebview && window.pywebview.api);
  }

  function getQueuedCount() {
    return hasPyWebViewAPI() ? state.queuedPaths.length : state.queuedFiles.length;
  }

  function getSelectedMode() {
    return el.modeGentle.checked ? 'gentle' : 'full';
  }

  function announce(msg) {
    el.announcer.textContent = '';
    window.setTimeout(() => {
      el.announcer.textContent = msg;
    }, 30);
  }

  function basename(path) {
    return path.split(/[\\/]/).pop() || path;
  }

  function createResultCard(r) {
    const card = document.createElement('div');
    card.className = r.status === 'ok' ? 'result-card' : 'result-card error';

    const meta = document.createElement('div');
    meta.className = 'result-meta';

    const title = document.createElement('div');
    title.className = 'result-title';
    title.textContent = r.status === 'ok'
      ? basename(r.output_filename || r.output_path)
      : basename(r.input_path);

    const detail = document.createElement('div');
    detail.className = 'result-detail';
    if (r.status === 'ok') {
      detail.textContent = `Стихов: ${r.poem_count} · Добавлено: ${r.added_count} · Заменено: ${r.replaced_count} · Пропущено заголовков/дат: ${r.skipped_blocks}`;
    } else {
      detail.textContent = `Ошибка: ${r.error}`;
    }

    meta.append(title, detail);
    card.appendChild(meta);

    if (r.status === 'ok' && hasPyWebViewAPI() && r.output_path) {
      const openBtn = document.createElement('button');
      openBtn.type = 'button';
      openBtn.className = 'btn btn-secondary';
      openBtn.textContent = 'Открыть папку';
      openBtn.addEventListener('click', () => {
        window.pywebview.api.open_folder(r.output_path);
      });
      card.appendChild(openBtn);
    }

    return card;
  }

  function resetOutputView() {
    state.correctedText = '';
    state.hasSingleResult = false;
    el.outputTextView.hidden = false;
    el.outputPlaceholder.hidden = false;
    el.outputPreview.hidden = true;
    el.outputPreview.replaceChildren();
    el.diffLegend.hidden = true;
    el.outputFilesView.hidden = true;
    el.outputFilesView.classList.remove('batch-mode');
    el.outputFilesView.replaceChildren();
    el.copyBtn.disabled = true;
    el.saveDocxBtn.disabled = true;
    el.statsBar.textContent = '';
  }

  async function syncSourcePreview() {
    const reqId = ++state.previewRequestId;
    const count = getQueuedCount();

    if (count !== 1) {
      el.sourceTextView.hidden = true;
      el.sourcePreview.textContent = '';
      el.highlightToggleLabel.hidden = count > 1;
      if (!state.hasSingleResult && el.outputFilesView.hidden) {
        if (count === 0) {
          el.outputPlaceholder.textContent = 'Выберите файл .docx или .txt, чтобы увидеть результат.';
        } else {
          const suffix = hasPyWebViewAPI()
            ? 'исправленные файлы сохранятся рядом с исходными.'
            : 'исправленные файлы будут скачаны автоматически.';
          el.outputPlaceholder.textContent = `Выбрано файлов: ${count}. При пакетной обработке предпросмотр текста не отображается — ${suffix}`;
        }
      }
      return;
    }

    el.highlightToggleLabel.hidden = false;
    el.sourceTextView.hidden = false;
    el.sourcePreview.textContent = 'Загрузка текста файла…';
    if (!state.hasSingleResult) {
      el.outputPlaceholder.textContent = 'Нажмите «Исправить пунктуацию», чтобы увидеть исправленный текст и отличия.';
    }

    try {
      let resp;
      if (hasPyWebViewAPI()) {
        resp = await fetch('/api/preview/file', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ path: state.queuedPaths[0] }),
        });
      } else {
        const formData = new FormData();
        formData.append('file', state.queuedFiles[0]);
        resp = await fetch('/api/preview/upload', { method: 'POST', body: formData });
      }
      if (!resp.ok) {
        const err = await resp.json().catch(() => ({ detail: 'Не удалось прочитать файл' }));
        throw new Error(err.detail || 'Не удалось прочитать файл');
      }
      const data = await resp.json();
      if (reqId !== state.previewRequestId) {
        return;
      }
      el.sourcePreview.textContent = data.text || '(Файл не содержит текста)';
    } catch (err) {
      if (reqId !== state.previewRequestId) {
        return;
      }
      el.sourcePreview.textContent = err.message || 'Не удалось загрузить текст файла.';
    }
  }

  function renderFileQueue() {
    const items = hasPyWebViewAPI()
      ? state.queuedPaths.map((p, idx) => ({ label: basename(p), idx }))
      : state.queuedFiles.map((f, idx) => ({ label: f.name, idx }));

    if (items.length === 0) {
      el.fileQueue.replaceChildren();
      el.fileQueue.hidden = true;
    } else {
      const liNodes = items.map(({ label, idx }) => {
        const li = document.createElement('li');
        const nameSpan = document.createElement('span');
        nameSpan.className = 'file-name';
        nameSpan.textContent = label;

        const rmBtn = document.createElement('button');
        rmBtn.type = 'button';
        rmBtn.className = 'file-remove';
        rmBtn.textContent = '×';
        rmBtn.setAttribute('aria-label', `Убрать файл ${label}`);
        rmBtn.addEventListener('click', () => {
          if (hasPyWebViewAPI()) {
            state.queuedPaths.splice(idx, 1);
          } else {
            state.queuedFiles.splice(idx, 1);
          }
          renderFileQueue();
        });

        li.append(nameSpan, rmBtn);
        return li;
      });
      el.fileQueue.replaceChildren(...liNodes);
      el.fileQueue.hidden = false;
    }

    resetOutputView();
    syncSourcePreview();
  }

  function renderSingleFileResult(item) {
    state.correctedText = item.corrected_text || '';
    state.hasSingleResult = true;

    el.highlightToggleLabel.hidden = false;
    el.outputTextView.hidden = false;
    el.outputPlaceholder.hidden = true;
    el.outputPreview.hidden = false;

    const spans = Array.isArray(item.spans) && item.spans.length > 0
      ? item.spans
      : [{ type: 'unchanged', text: state.correctedText }];

    const nodes = spans.map((sp) => {
      if (sp.type === 'added') {
        const mark = document.createElement('mark');
        mark.className = 'diff-added';
        mark.textContent = sp.text;
        return mark;
      }
      if (sp.type === 'replaced') {
        const mark = document.createElement('mark');
        mark.className = 'diff-replaced';
        mark.textContent = sp.text;
        return mark;
      }
      if (sp.type === 'removed') {
        const del = document.createElement('del');
        del.className = 'diff-removed';
        del.textContent = sp.text;
        return del;
      }
      return document.createTextNode(sp.text);
    });

    el.outputPreview.replaceChildren(...nodes);
    el.outputPreview.classList.toggle('no-highlight', !el.highlightToggle.checked);
    el.diffLegend.hidden = !el.highlightToggle.checked;

    el.outputFilesView.classList.remove('batch-mode');
    el.outputFilesView.replaceChildren(createResultCard(item));
    el.outputFilesView.hidden = false;

    el.copyBtn.disabled = !state.correctedText;
    el.saveDocxBtn.disabled = !state.correctedText;

    const added = item.added_count || 0;
    const replaced = item.replaced_count || 0;
    const removed = item.removed_count || 0;
    const sec = ((item.elapsed_ms || 0) / 1000).toFixed(2);
    const summary = `Добавлено: ${added} · Заменено: ${replaced} · Убрано: ${removed} · ${sec} с`;
    el.statsBar.textContent = summary;
    announce(`Готово. ${summary}`);
  }

  function renderBatchFileResults(results) {
    state.correctedText = '';
    state.hasSingleResult = false;

    el.outputTextView.hidden = true;
    el.outputPreview.hidden = true;
    el.outputPreview.replaceChildren();
    el.diffLegend.hidden = true;
    el.highlightToggleLabel.hidden = true;
    el.copyBtn.disabled = true;
    el.saveDocxBtn.disabled = true;

    let okCount = 0;
    const cards = results.map((r) => {
      if (r.status === 'ok') {
        okCount += 1;
      }
      return createResultCard(r);
    });
    el.outputFilesView.classList.add('batch-mode');
    el.outputFilesView.replaceChildren(...cards);
    el.outputFilesView.hidden = false;

    const summary = `Обработано файлов: ${okCount} из ${results.length}`;
    el.statsBar.textContent = summary;
    announce(summary);
  }

  function triggerBase64Download(base64Data, filename) {
    const binary = atob(base64Data);
    const bytes = new Uint8Array(binary.length);
    for (let i = 0; i < binary.length; i += 1) {
      bytes[i] = binary.charCodeAt(i);
    }
    const blob = new Blob([bytes], { type: 'application/octet-stream' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = filename;
    a.click();
    URL.revokeObjectURL(url);
  }

  function setBusy(busy) {
    state.isProcessing = busy;
    el.submitBtn.disabled = busy;
    el.submitBtn.textContent = busy ? 'Обработка...' : 'Исправить пунктуацию';
  }

  async function processSubmission() {
    if (state.isProcessing) {
      return;
    }

    const count = getQueuedCount();
    if (count === 0) {
      el.statsBar.textContent = 'Выберите один или несколько файлов .docx или .txt.';
      el.pickFilesBtn.focus();
      return;
    }

    const mode = getSelectedMode();
    const isSingle = count === 1;

    setBusy(true);
    try {
      if (hasPyWebViewAPI()) {
        const resp = await fetch('/api/correct/files', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            paths: state.queuedPaths,
            mode,
            include_preview: isSingle,
          }),
        });
        if (!resp.ok) {
          const err = await resp.json().catch(() => ({ detail: 'Ошибка обработки файлов' }));
          throw new Error(err.detail || 'Ошибка обработки файлов');
        }
        const payload = await resp.json();
        const results = payload.results || [];
        if (isSingle && results.length === 1 && results[0].status === 'ok') {
          renderSingleFileResult(results[0]);
        } else {
          renderBatchFileResults(results);
        }
      } else {
        const results = [];
        for (const file of state.queuedFiles) {
          const formData = new FormData();
          formData.append('file', file);
          formData.append('mode', mode);
          formData.append('include_diff', String(isSingle));
          const resp = await fetch('/api/correct/upload-result', { method: 'POST', body: formData });
          if (!resp.ok) {
            const err = await resp.json().catch(() => ({ detail: 'Ошибка загрузки' }));
            results.push({ input_path: file.name, status: 'error', error: err.detail || 'Ошибка загрузки' });
            continue;
          }
          const data = await resp.json();
          if (data.file_base64 && data.output_filename) {
            triggerBase64Download(data.file_base64, data.output_filename);
          }
          results.push(data);
        }
        if (isSingle && results.length === 1 && results[0].status === 'ok') {
          renderSingleFileResult(results[0]);
        } else {
          renderBatchFileResults(results);
        }
      }
    } catch (err) {
      el.statsBar.textContent = err.message || 'Не удалось выполнить обработку.';
      announce(el.statsBar.textContent);
    } finally {
      setBusy(false);
    }
  }

  async function loadStatus() {
    try {
      const resp = await fetch('/api/status');
      const data = await resp.json();
      if (!data.ready) {
        el.statsBar.textContent = data.error || 'Положите модель в папку models/.';
      }
    } catch {
      el.statsBar.textContent = 'Нет связи с локальным сервером';
    }
  }

  // Prevent browser/WebView2 from navigating away on accidental file drag-and-drop
  window.addEventListener('dragover', (e) => {
    e.preventDefault();
    if (e.dataTransfer) {
      e.dataTransfer.dropEffect = 'none';
    }
  });
  window.addEventListener('drop', (e) => {
    e.preventDefault();
  });

  // Event bindings
  el.modeGentle.addEventListener('change', () => {
    el.modeHint.textContent = MODE_HINTS.gentle;
  });
  el.modeFull.addEventListener('change', () => {
    el.modeHint.textContent = MODE_HINTS.full;
  });

  el.form.addEventListener('submit', (e) => {
    e.preventDefault();
    processSubmission();
  });

  el.highlightToggle.addEventListener('change', () => {
    el.outputPreview.classList.toggle('no-highlight', !el.highlightToggle.checked);
    el.diffLegend.hidden = !state.hasSingleResult || !el.highlightToggle.checked;
  });

  el.clearBtn.addEventListener('click', () => {
    state.queuedPaths = [];
    state.queuedFiles = [];
    renderFileQueue();
    el.pickFilesBtn.focus();
  });

  el.pickFilesBtn.addEventListener('click', async () => {
    if (hasPyWebViewAPI()) {
      const picked = await window.pywebview.api.pick_files();
      if (picked && picked.length) {
        picked.forEach((p) => {
          if (!state.queuedPaths.includes(p)) {
            state.queuedPaths.push(p);
          }
        });
        renderFileQueue();
      }
    } else {
      el.browserFileInput.click();
    }
  });

  el.browserFileInput.addEventListener('change', () => {
    Array.from(el.browserFileInput.files || []).forEach((f) => {
      state.queuedFiles.push(f);
    });
    el.browserFileInput.value = '';
    renderFileQueue();
  });

  el.copyBtn.addEventListener('click', async () => {
    if (!state.correctedText) {
      return;
    }
    try {
      await navigator.clipboard.writeText(state.correctedText);
      const prev = el.copyBtn.textContent;
      el.copyBtn.textContent = 'Скопировано!';
      announce('Результат скопирован в буфер обмена');
      window.setTimeout(() => {
        el.copyBtn.textContent = prev;
      }, 1600);
    } catch {
      el.statsBar.textContent = 'Не удалось скопировать автоматически — выделите текст вручную.';
    }
  });

  el.saveDocxBtn.addEventListener('click', async () => {
    if (!state.correctedText) {
      return;
    }
    try {
      if (hasPyWebViewAPI()) {
        const target = await window.pywebview.api.save_docx_dialog('poem_punctuated.docx');
        if (!target) {
          return;
        }
        const resp = await fetch('/api/save/docx', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ text: state.correctedText, output_path: target }),
        });
        if (!resp.ok) {
          throw new Error('Ошибка сохранения .docx');
        }
        const data = await resp.json();
        el.statsBar.textContent = `Сохранено: ${basename(data.output_path)}`;
        announce(el.statsBar.textContent);
      } else {
        const resp = await fetch('/api/save/docx', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ text: state.correctedText }),
        });
        if (!resp.ok) {
          throw new Error('Ошибка экспорта .docx');
        }
        const blob = await resp.blob();
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = 'poem_punctuated.docx';
        a.click();
        URL.revokeObjectURL(url);
      }
    } catch (err) {
      el.statsBar.textContent = err.message || 'Не удалось сохранить файл.';
    }
  });

  loadStatus();
})();
