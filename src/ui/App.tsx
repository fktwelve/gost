import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import type { ChangeEvent, FormEvent } from 'react';
import { DocumentWorker } from '../engine/client';
import type { Analysis, ExportInfo, FormatOptions, Reply } from '../engine/protocol';
import { bibliographicLabels, bibliographyFields, settings, sources, warningText } from './options';

type Phase = 'pdf' | 'runtime' | 'analyze' | 'format' | 'paginate' | null;
type Result = {
  url: string;
  name: string;
  info: ExportInfo;
  metrics: { processingMs: number; wasmBytes: number };
};
type Setting = typeof settings[number][0];

const labels = {
  pdf: 'Восстанавливаем структуру PDF…',
  paginate: 'Word проверяет содержание, фотографии и переносы таблиц…',
  runtime: 'Загружаем локальный обработчик…',
  analyze: 'Читаем структуру документа…',
  format: 'Оформляем документ и проверяем целостность…',
};
// The standard build stays DOCX-only, even for direct #pdf-demo links.
// The hosted demo is an explicit, separate target; a preview flag never
// grants a non-loopback origin access to the experimental PDF workflow.
const loopback = ['127.0.0.1', 'localhost', '[::1]'].includes(window.location.hostname);
const demoTabs = import.meta.env.VITE_ENABLE_PDF_DEMO === '1'
  && (window.location.protocol === 'https:' || loopback);
const pdfPreview = !demoTabs && import.meta.env.VITE_ENABLE_PDF_PREVIEW === '1' && loopback;
const modes = ['docx', 'pdf-demo'] as const;
type Mode = typeof modes[number];
function currentMode(): Mode {
  return demoTabs && window.location.hash === '#pdf-demo' ? 'pdf-demo' : 'docx';
}
const docxAccept = '.docx,application/vnd.openxmlformats-officedocument.wordprocessingml.document';
const pdfAccept = '.pdf,application/pdf';
const baseSettings = { tables: true, drawings: true, references: true, bibliography: true, toc: true };
const sizeLabel = (size: number) => size > 1_048_576
  ? `${(size / 1_048_576).toLocaleString('ru', { maximumFractionDigits: 1 })} МБ`
  : `${Math.max(1, Math.round(size / 1024))} КБ`;

function DocumentMark({ small = false }: { small?: boolean }) {
  return <span aria-hidden="true" className={small ? 'paper-mark small' : 'paper-mark'}>
    <i /><i /><i />
  </span>;
}

function PagePreview() {
  return <div className="page-preview" aria-hidden="true">
    <div className="page-shadow" />
    <div className="page-sheet">
      <span className="page-margin" />
      <strong>Введение</strong>
      <span className="page-lines"><i /><i /><i /><i /></span>
      <span className="page-grid"><i /><i /><i /><i /><i /><i /></span>
      <span className="page-number">1</span>
    </div>
  </div>;
}

function Warnings({ warnings }: { warnings: string[] }) {
  if (!warnings.length) return null;
  return <ul className="warnings">
    {warnings.map(code => <li key={code}>{warningText(code)}</li>)}
  </ul>;
}

export default function App() {
  const [mode, setMode] = useState<Mode>(currentMode);
  const tabs = useRef<Partial<Record<Mode, HTMLButtonElement | null>>>({});

  function activate(next: Mode) {
    if (window.location.hash !== '#' + next) window.history.pushState(null, '', '#' + next);
    setMode(next);
    tabs.current[next]?.focus();
  }

  useEffect(() => {
    if (!demoTabs) return;
    const sync = () => {
      const next = currentMode();
      setMode(next);
      tabs.current[next]?.focus();
    };
    window.addEventListener('hashchange', sync);
    window.addEventListener('popstate', sync);
    return () => {
      window.removeEventListener('hashchange', sync);
      window.removeEventListener('popstate', sync);
    };
  }, []);

  return <>
    <header className="topbar">
      <div className="topbar-inner">
        <a className="brand" href={import.meta.env.BASE_URL} aria-label="fkgost, главная">
          <span className="brand-icon" aria-hidden="true"><i /><i /><i /></span>
          fkgost
        </a>
      </div>
    </header>
    <main>
      <section className="intro" aria-labelledby="main-heading">
        <div className="intro-content">
          <h1 id="main-heading">{mode === 'pdf-demo' ? 'Из PDF в Word' : 'Оформление отчётов Word'}</h1>
          <p>{mode === 'pdf-demo'
            ? 'Загрузите PDF и скачайте редактируемый DOCX с оформлением по профилю Губкинского университета.'
            : 'Настройте титульный лист, содержание и оформление по профилю Губкинского университета.'}</p>
        </div>
        <PagePreview />
      </section>

      {demoTabs ? <>
        <div className="mode-bar">
          <div className="mode-tabs" role="tablist" aria-label="Формат исходного документа">
            {modes.map(name => <button key={name} type="button" role="tab"
              id={`tab-${name}`} aria-controls={`panel-${name}`} aria-selected={mode === name}
              ref={node => { tabs.current[name] = node; }} tabIndex={mode === name ? 0 : -1}
              onClick={() => activate(name)} onKeyDown={event => {
                if (event.altKey || event.metaKey || event.ctrlKey) return;
                const next = event.key === 'Home' ? 'docx' : event.key === 'End' ? 'pdf-demo'
                  : ['ArrowLeft', 'ArrowRight'].includes(event.key) ? (name === 'docx' ? 'pdf-demo' : 'docx') : null;
                if (next) { event.preventDefault(); activate(next); }
              }}>
              {name === 'docx' ? 'DOCX' : 'Попробовать PDF'}
            </button>)}
          </div>
          <span className="privacy"><span aria-hidden="true" />Файл обрабатывается в вашем браузере</span>
        </div>
        {modes.map(name => <div key={name} role="tabpanel" id={`panel-${name}`}
          aria-labelledby={`tab-${name}`} hidden={mode !== name}>
          {mode === name && <DocumentWorkspace mode={name} />}
        </div>)}
      </> : <DocumentWorkspace mode="docx" />}
    </main>
    <footer><span>fkgost</span><span>Документы остаются на вашем устройстве</span></footer>
  </>;
}

// Only the selected tab mounts a workspace. Leaving the tab disposes its job,
// controls, original file, derived document and download URL in one lifecycle.
function DocumentWorkspace({ mode }: { mode: Mode }) {
  const pdfMode = mode === 'pdf-demo';
  const fileAccept = pdfPreview ? `${docxAccept},${pdfAccept}` : pdfMode ? pdfAccept : docxAccept;
  const [pdfSource, setPdfSource] = useState<Pick<File, 'name' | 'size'> | null>(null);
  const [pdfNote, setPdfNote] = useState('');
  const [file, setFile] = useState<File | null>(null);
  const [analysis, setAnalysis] = useState<Analysis | null>(null);
  const [phase, setPhase] = useState<Phase>(null);
  const [error, setError] = useState('');
  const [result, setResult] = useState<Result | null>(null);
  const [dragging, setDragging] = useState(false);
  const [inspectAll, setInspectAll] = useState(false);
  const [reviewLimit, setReviewLimit] = useState(60);
  const [options, setOptions] = useState(baseSettings);
  const [depth, setDepth] = useState(3);
  const [overrides, setOverrides] = useState<NonNullable<FormatOptions['overrides']>>({});
  const [bibliography, setBibliography] = useState<NonNullable<FormatOptions['bibliography_approvals']>>({});
  const worker = useRef(new DocumentWorker());
  const fileInput = useRef<HTMLInputElement>(null);
  const downloadUrl = useRef('');
  const chosenFile = useRef<File | null>(null);
  const pagination = useRef<AbortController | null>(null);
  const phaseTimer = useRef<ReturnType<typeof setTimeout> | null>(null);

  function cancelTimer() {
    if (phaseTimer.current) clearTimeout(phaseTimer.current);
    phaseTimer.current = null;
  }

  useLayoutEffect(() => {
    const client = worker.current;
    return () => {
      client.stop();
      pagination.current?.abort();
      cancelTimer();
      if (downloadUrl.current) URL.revokeObjectURL(downloadUrl.current);
    };
  }, []);

  function clearResult() {
    if (downloadUrl.current) URL.revokeObjectURL(downloadUrl.current);
    downloadUrl.current = '';
    setResult(null);
  }

  function cancel() {
    worker.current.stop();
    const activeImport = pagination.current;
    pagination.current = null; // A cancelled import must not reset a replacement job's phase.
    activeImport?.abort();
    cancelTimer();
    setPhase(null);
  }

  // The download and any running export belong to one settings snapshot.
  // Never leave an older file available after an edit; analysis stays valid.
  useLayoutEffect(() => {
    if (!analysis) return;
    if (phase) cancel();
    if (downloadUrl.current) clearResult();
  }, [options, depth, overrides, bibliography]);

  function reset() {
    cancel();
    clearResult();
    chosenFile.current = null;
    setInspectAll(false);
    setReviewLimit(60);
    if (fileInput.current) fileInput.current.value = '';
    setFile(null);
    setAnalysis(null);
    setError('');
    setPdfNote('');
    setPdfSource(null);
    setOverrides({});
    setBibliography({});

  }

  function receive(message: Reply) {
    if (message.type === 'progress') {
      setPhase(message.phase);
      return;
    }
    cancelTimer();
    setPhase(null);
    if (message.type === 'error') {
      setError(message.message);
    } else if (message.type === 'analysis') {
      setAnalysis(message.analysis);
    } else {
      void finishExport(message);
    }
  }

  async function finishExport(message: Extract<Reply, { type: 'export' }>) {
    const file = chosenFile.current;
    const blob = new Blob([message.bytes], {
      type: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    });
    const url = URL.createObjectURL(blob);
    downloadUrl.current = url;
    const name = (file?.name ?? 'Документ').replace(/\.docx$/i, '') + '_fkgost-full16-next.docx';
    setResult({ url, name, info: message.info, metrics: message.measurements });
    worker.current.stop();
  }

  function run(action: 'analyze' | 'format', input: File, format?: FormatOptions) {
    setError('');
    setPhase(action);
    cancelTimer();
    phaseTimer.current = setTimeout(() => {
      cancel();
      setError('Обработка заняла больше 90 секунд. Попробуйте меньший документ.');
    }, 90_000);
    void worker.current.run(action, input, receive, format);
  }

  async function pick(input?: File) {
    if (!input) return;
    const isPdf = /\.pdf$/i.test(input.name);
    reset();
    if (isPdf && !pdfPreview && !pdfMode) {
      setError(demoTabs ? 'Здесь принимается только DOCX. Для PDF откройте «Попробовать PDF».'
        : 'В этой версии поддерживается только DOCX.'); return;
    }
    if (pdfMode && !isPdf) {
      setError('На этой вкладке принимается только PDF. Для документов Word выберите «DOCX».'); return;
    }
    if ((!isPdf && !/\.docx$/i.test(input.name)) || input.size === 0 || input.size > 20 * 1024 * 1024) {
      setError(pdfPreview ? 'Выберите непустой DOCX или PDF до 20 МБ.'
        : pdfMode ? 'Выберите непустой PDF до 20 МБ.' : 'Выберите непустой DOCX до 20 МБ.'); return;
    }
    if (isPdf) {
      const controller = new AbortController();
      pagination.current = controller;
      setPhase('pdf');
      try {
        // Even in preview, process in the browser; do not POST document bytes.
        const { importPdf } = await import('../pdf/input');
        const result = await importPdf(input, controller.signal, () => undefined);
        if (controller.signal.aborted) return;
        setPdfNote(`PDF: ${result.pages} стр.; редактируемых таблиц: ${result.tables}; рисунков: ${result.images}. Сверьте результат с оригиналом. Текст на рисунках не распознаётся.`);
        if (pdfMode) setPdfSource({ name: input.name, size: input.size });
        input = result.file;
      } catch (e) {
        if (!controller.signal.aborted) setError(e instanceof Error ? e.message : 'Не удалось импортировать PDF.');
        return;
      } finally {
        if (pagination.current === controller) { pagination.current = null; setPhase(null); }
      }
    }
    chosenFile.current = input; setFile(input); run('analyze', input);
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!analysis || !file || phase) return;
    clearResult();
    run('format', file, {
      ...options,
      toc_depth: depth, source_digest: analysis.source_digest, overrides,
      bibliography_approvals: bibliography,
    });
  }

  function changeSource(id: number, event: ChangeEvent<HTMLSelectElement>) {
    const kind = event.target.value;
    setBibliography(current => {
      const updated = { ...current };
      if (kind) updated[id] = { kind };
      else delete updated[id];
      return updated;
    });
  }

  const editable = analysis?.blocks.filter(block => block.preview && (
    ['candidate_heading', 'heading', 'unnumbered_heading'].includes(block.kind)
    || (inspectAll && block.kind === 'paragraph')
  )) ?? [];
  const unresolved = analysis?.links.filter(link => link.state === 'review').length ?? 0;

  return (
      <form className="workspace" onSubmit={submit}>
        <section className="card document" aria-labelledby="document-title">
          <div className="card-heading">
            <h2 id="document-title">{pdfMode ? <>PDF → DOCX <span className="demo-label">Демо-версия</span></> : 'Документ'}</h2>
            {pdfMode ? <p id="pdf-limits">Подойдёт PDF с выделяемым текстом, простыми таблицами и отдельными рисунками. Сканы и сложную вёрстку не поддерживаем. До 60 страниц, без OCR.</p>
              : demoTabs ? <p>Загрузите отчёт Word. Есть только PDF? <a className="demo-link" href="#pdf-demo">Демо-версия импорта PDF</a></p>
              : <p>Загрузите исходный отчёт, чтобы проверить его структуру.</p>}
            {pdfPreview && <p className="note">Пробный импорт PDF на этом устройстве: текст, простые таблицы и отдельно расположенные рисунки. Без OCR.</p>}
          </div>
          <input ref={fileInput} className="assistive" id="word-file" type="file"
            accept={fileAccept} aria-describedby={pdfMode ? 'pdf-limits' : undefined}
            onChange={event => pick(event.target.files?.[0])} aria-label="Исходный документ" tabIndex={-1} />
          {!file ? <div className={`dropzone ${dragging ? 'dragging' : ''}`}
            onDragOver={event => { event.preventDefault(); setDragging(true); }}
            onDragLeave={() => setDragging(false)}
            onDrop={event => { event.preventDefault(); setDragging(false); pick(event.dataTransfer.files[0]); }}>
            <DocumentMark />
            <strong>{pdfMode ? 'Добавьте PDF' : 'Добавьте отчёт'}</strong>
            <span>Перетащите {pdfPreview ? 'DOCX или PDF' : pdfMode ? 'PDF' : 'DOCX'} сюда · до 20 МБ</span>
            <button type="button" className="button primary" onClick={() => fileInput.current?.click()}>
              Выбрать файл
            </button>
          </div> : <div className="file-summary">
            <DocumentMark small />
            <div className="file-description"><strong>{pdfSource?.name ?? file.name}</strong>
              <span>{pdfSource ? 'Документ PDF' : 'Документ Word'} · {sizeLabel(pdfSource?.size ?? file.size)}</span></div>
            <button type="button" className="button quiet" onClick={() => reset()}>Убрать</button>
          </div>}

          <div className="status" role="status" aria-live="polite">
            {phase && <div className="progress"><span className="spinner" />{labels[phase]}
              <button type="button" className="button quiet" onClick={cancel}>Отменить</button>
            </div>}
            {error && <p className="error">{error}</p>}
            {pdfNote && <p className="note">{pdfNote}</p>}
            {file && !analysis && !phase && <button className="button secondary" type="button" onClick={() => run('analyze', file)}>
              Повторить анализ
            </button>}
          </div>

          {analysis && <>
            <div className="inventory" aria-label="Структура документа">
              {[['tables', 'Таблицы'], ['formulas', 'Формулы'], ['charts', 'Диаграммы'], ['drawings', 'Рисунки и графики']].map(([key, label]) =>
                <div key={key}><strong>{analysis.inventory[key] ?? 0}</strong><span>{label}</span></div>)}
            </div>
            <Warnings warnings={analysis.warnings} />
            {unresolved > 0 && <p className="note">Ссылки на объекты, требующие проверки: {unresolved}.</p>}
            <details className="disclosure">
              <summary>Проверить заголовки <span>{editable.length}</span></summary>
              <label className="toggle"><span>Показать обычные абзацы</span>
                <input type="checkbox" checked={inspectAll} onChange={event => {
                  setInspectAll(event.target.checked);
                  setReviewLimit(60);
                }} />
              </label>
              {!editable.length && <p className="note">Заголовки не распознаны. Откройте список абзацев и назначьте нужные уровни.</p>}
              <ul className="review-list">
                {editable.slice(0, reviewLimit).map(block => <li key={block.id}>
                  <span>{block.preview}</span>
                  <select aria-label={`Тип блока ${block.id + 1}`}
                    value={overrides[block.id] ? (overrides[block.id].kind === 'heading' ? String(overrides[block.id].level) : overrides[block.id].kind) : ''}
                    onChange={event => {
                      const value = event.target.value;
                      setOverrides(current => {
                        const next = { ...current };
                        if (!value) delete next[block.id];
                        else next[block.id] = ['paragraph', 'unnumbered_heading'].includes(value)
                          ? { kind: value, level: 1 } : { kind: 'heading', level: Number(value) };
                        return next;
                      });
                    }}>
                    <option value="">{block.kind === 'heading' ? `Уровень ${block.level} · из файла`
                      : block.kind === 'unnumbered_heading' ? 'Заголовок без номера · из файла'
                        : block.kind === 'paragraph' ? 'Абзац · из файла' : 'Проверить'}</option>
                    <option value="paragraph">Основной текст</option>
                    <option value="unnumbered_heading">Заголовок без номера</option>
                    {[1, 2, 3].map(level => <option key={level} value={level}>Заголовок {level}</option>)}
                  </select>
                </li>)}
              </ul>
              {editable.length > reviewLimit && <button className="button quiet" type="button"
                onClick={() => setReviewLimit(current => current + 60)}>Показать ещё абзацы</button>}
            </details>
            {analysis.bibliography.length > 0 && options.bibliography && <details className="disclosure">
              <summary>Проверить список литературы <span>{analysis.bibliography.length}</span></summary>
              {analysis.bibliography.slice(0, 50).map(entry => <div className="source-entry" key={entry.id}>
                <p>{entry.raw}</p>
                {entry.possible_duplicate && <small>Возможный дубликат</small>}
                <select aria-label={`Тип источника ${entry.id + 1}`}
                  value={bibliography[entry.id]?.kind ?? ''} onChange={event => changeSource(entry.id, event)}>
                  <option value="">Сохранить исходную запись</option>
                  {Object.entries(sources).map(([key, name]) => <option key={key} value={key}>{name}</option>)}
                </select>
                {bibliography[entry.id] && <div className="field-grid">
                  {bibliographyFields[bibliography[entry.id].kind]?.map(key => <label key={key}>
                    {bibliographicLabels[key]}
                    <input maxLength={4000} value={bibliography[entry.id][key] ?? ''}
                      onChange={event => setBibliography(current => ({
                        ...current, [entry.id]: { ...current[entry.id], [key]: event.target.value },
                      }))} />
                  </label>)}
                </div>}
              </div>)}
              {analysis.bibliography.length > 50 && <p className="note">Показаны первые 50 записей.</p>}
            </details>}
          </>}

          {result && <div className="output" data-wasm-bytes={result.metrics.wasmBytes}
            data-processing-ms={Math.round(result.metrics.processingMs)}>
            <div className="output-heading"><span className="result-dot" aria-hidden="true">✓</span>
              <div><h3>{pdfMode ? 'DOCX для проверки' : 'Документ готов'}</h3><span>{result.info.independent_acceptance?.status === 'FAIL' ? 'Обнаружены изменения защищённых данных' : result.info.independent_acceptance?.status === 'REVIEW' ? 'Требуется проверка изменений' : 'Контроль структуры выполнен; вёрстка не подтверждена'}</span></div></div>
            <div className="template-actions">
              <a className="button primary" href={result.url} download={result.name}>Скачать DOCX</a>
            </div>
            {pdfMode && <p>Перед сдачей сверьте числа, формулы, таблицы и подписи с исходным PDF.</p>}
            <p>Номера страниц рассчитаны приблизительно. После открытия в Word обновляйте поля{result.info.has_toc ? ' через команду обновления оглавления' : ''}.</p>
            <Warnings warnings={result.info.warnings} />
          </div>}
        </section>

        <aside className="card preferences" aria-labelledby="settings-title">
          <div className="card-heading">
            <h2 id="settings-title">Оформление</h2>
            <p>Профиль по двум оформленным образцам</p>
          </div>
          <dl className="profile-spec">
            <div><dt>Страница</dt><dd>A4</dd></div>
            <div><dt>Основной текст</dt><dd>Times New Roman, 14 пт</dd></div>
            <div><dt>Межстрочный интервал</dt><dd>1,5</dd></div>
            <div><dt>Поля слева / справа</dt><dd>25 / 15 мм</dd></div>
            <div><dt>Поля сверху / снизу</dt><dd>20 / 20 мм</dd></div>
          </dl>

          <details className="disclosure">
            <summary>Что оформить</summary>
            {settings.map(([key, label]) => <label className="toggle" key={key}>
              <span>{label}</span>
              <input type="checkbox" checked={options[key]} onChange={event =>
                setOptions(current => ({ ...current, [key as Setting]: event.target.checked }))} />
            </label>)}
            {options.toc && <label className="inline-field">Уровни содержания
              <select value={depth} onChange={event => setDepth(Number(event.target.value))}>
                <option value={2}>1–2</option><option value={3}>1–3</option>
              </select>
            </label>}
          </details>
          <details className="disclosure">
            <summary>Титульный лист</summary>
            {analysis?.cover_state === 'present'
              ? <p className="note">Титульный лист взят из исходного файла.</p>
              : analysis?.cover_state === 'uncertain'
                ? <p className="note">Начало похоже на титульный лист. Оставим его без добавления второй страницы.</p>
                : <p className="note">Если титульного листа нет, добавим шаблон. Заполните его в Word после скачивания.</p>}
          </details>
          <button type="submit" className="button primary apply" disabled={!analysis || Boolean(phase)}>
            Оформить документ
          </button>
        </aside>
      </form>
  );
}
