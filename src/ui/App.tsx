import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { DocumentWorker } from '../engine/client';
import type { ExportInfo, Reply } from '../engine/protocol';
import { warningText } from './options';

type Phase = 'pdf' | 'pdf-copy' | 'runtime' | 'analyze' | 'format' | null;
type Result = {
  url: string;
  name: string;
  info?: ExportInfo;
  metrics?: { processingMs: number; wasmBytes: number };
  visual?: true;
};
const labels = {
  pdf: 'Восстанавливаем структуру PDF…',
  'pdf-copy': 'Готовим копию страниц PDF…',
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
const pdfBuild = import.meta.env.VITE_ENABLE_PDF_DEMO === '1' || import.meta.env.VITE_ENABLE_PDF_PREVIEW === '1';
const pdfCopyOnly = import.meta.env.VITE_PDF_COPY_ONLY === '1';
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

const changeCodes = new Set([
  'blank_title_template_added', 'floating_object_to_inline', 'manual_toc_matched_to_headings',
  'legacy_title_city_recovered', 'managed_toc_numbering_repaired',
  'caption_moved_above_table', 'inline_assignment_heading_split', 'ministry_two_lines', 'narrow_landscape_to_portrait',
  'bibliography_heading_canonicalized', 'bibliography_heading_prefix_removed',
  'caption_canonicalized', 'equation_label_canonicalized', 'heading_case_normalized',
  'heading_canonicalized', 'redundant_page_break_removed', 'object_break_removed',
  'heading_numbering_renumbered_review',
]);

function ResultDetails({ notices }: { notices: string[] }) {
  const keys = [...new Set(notices.map(code => code.replace(/^Контроль:\s*/, '')))];
  const changes = keys.filter(code => changeCodes.has(code)).map(code => code === 'blank_title_template_added'
    ? 'Добавлен шаблон титульного листа.' : warningText(code));
  // Report source limitations, not a workflow the reader must complete.
  const limits: string[] = [];
  if (keys.some(code => /^table_(title_unconfirmed|caption_missing)/.test(code))) {
    limits.push('Названия, которых не было в исходнике, не придуманы.');
  }
  if (keys.some(code => /^(manual_contents_unverified|manual_toc_unmatched_preserved|complex_toc_preserved)$/.test(code))) {
    limits.push('Исходное оглавление сохранено там, где не удалось однозначно определить ссылки.');
  }
  if (keys.includes('toc_no_headings')) limits.push('В исходнике нет распознанных заголовков для содержания.');
  if (keys.includes('protected_cover_requires_layout_review')) limits.push('Сложная вёрстка исходного титульного листа сохранена.');
  if (keys.includes('duplicate_figure_number')) limits.push('В подписях рисунков повторяются номера. Движок не стал угадывать соответствие ссылок.');
  if (keys.includes('duplicate_equation_number')) limits.push('У формул повторяются номера. Движок не стал угадывать соответствие ссылок.');
  if (keys.includes('page_numbers_estimated')) limits.push('Номера страниц в оглавлении предварительные.');
  if (keys.includes('independent_acceptance_review') && !limits.length) limits.push('Некоторые элементы исходника не удалось уверенно распознать.');
  if (!changes.length && !limits.length) return null;
  return <details className="disclosure">
    <summary>Что изменилось</summary>
    {changes.length > 0 && <ul>{changes.map(change => <li key={change}>{change}</li>)}</ul>}
    {limits.length > 0 && <><p className="note">Особенности результата</p>
      <ul>{limits.map(limit => <li key={limit}>{limit}</li>)}</ul></>}
  </details>;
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
            ? pdfCopyOnly ? 'Загрузите PDF и скачайте копию всех страниц в Word.' : 'Загрузите PDF и скачайте редактируемый DOCX с оформлением по профилю Губкинского университета.'
            : 'Загрузите DOCX и скачайте оформленный отчёт по профилю Губкинского университета.'}</p>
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
              {name === 'docx' ? 'DOCX' : pdfCopyOnly ? 'PDF' : 'Попробовать PDF'}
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
  const [copySource, setCopySource] = useState<File | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const [phase, setPhase] = useState<Phase>(null);
  const [error, setError] = useState('');
  const [result, setResult] = useState<Result | null>(null);
  const [dragging, setDragging] = useState(false);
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

  function reset() {
    cancel();
    clearResult();
    chosenFile.current = null;
    if (fileInput.current) fileInput.current.value = '';
    setFile(null);
    setError('');
    setPdfNote('');
    setPdfSource(null);
    setCopySource(null);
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
    } else if (message.type === 'export') {
      if (message.info.independent_acceptance?.status === 'FAIL') {
        setError('При обработке изменились данные документа. Результат не выдан.');
        return;
      }
      try {
        finishExport(message);
      } catch {
        worker.current.stop();
        setError('Не удалось подготовить файл для скачивания. Повторите обработку.');
      }
    }
  }

  function finishExport(message: Extract<Reply, { type: 'export' }>) {
    const file = chosenFile.current;
    const blob = new Blob([message.bytes], {
      type: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    });
    const name = (file?.name ?? 'Документ').replace(/\.docx$/i, '') + '_fkgost-full16-next.docx';
    finishDownload(blob, { name, info: message.info, metrics: message.measurements });
  }

  function finishDownload(blob: Blob, details: Omit<Result, 'url'>) {
    clearResult();
    const url = URL.createObjectURL(blob);
    downloadUrl.current = url;
    setResult({ url, ...details });
  }

  async function copyPages(source: File) {
    cancel();
    clearResult();
    setError('');
    setPdfNote('');
    const controller = new AbortController();
    pagination.current = controller;
    setPhase('pdf-copy');
    try {
      const { copyPdfPages } = await import('../pdf/input');
      const output = await copyPdfPages(source, controller.signal, (page, total) => {
        setPdfNote(`Подготовлено страниц: ${page} из ${total}.`);
      });
      if (controller.signal.aborted) return;
      finishDownload(output, { name: output.name, visual: true });
      setPdfNote('Страницы сохранены как изображения. Текст, ссылки и вложения остаются в исходном PDF.');
    } catch (e) {
      if (!controller.signal.aborted) setError(e instanceof Error ? e.message : 'Не удалось создать копию PDF.');
    } finally {
      if (pagination.current === controller) { pagination.current = null; setPhase(null); }
    }
  }

  function run(input: File) {
    setError('');
    setPhase('format');
    cancelTimer();
    phaseTimer.current = setTimeout(() => {
      cancel();
      setError('Обработка заняла больше 90 секунд. Попробуйте меньший документ.');
    }, 90_000);
    void worker.current.run('format', input, receive, { ...baseSettings, toc_depth: 3 });
  }

  async function pick(input?: File) {
    if (!input) return;
    const isPdf = /\.pdf$/i.test(input.name);
    reset();
    if (isPdf && !pdfPreview && !pdfMode) {
      setError(demoTabs ? (pdfCopyOnly ? 'Здесь принимается только DOCX. Для PDF откройте вкладку «PDF».' : 'Здесь принимается только DOCX. Для PDF откройте «Попробовать PDF».')
        : 'В этой версии поддерживается только DOCX.'); return;
    }
    if (pdfMode && !isPdf) {
      setError('На этой вкладке принимается только PDF. Для документов Word выберите «DOCX».'); return;
    }
    if ((!isPdf && !/\.docx$/i.test(input.name)) || input.size === 0 || input.size > 20 * 1024 * 1024) {
      setError(pdfPreview ? 'Выберите непустой DOCX или PDF до 20 МБ.'
        : pdfMode ? 'Выберите непустой PDF до 20 МБ.' : 'Выберите непустой DOCX до 20 МБ.'); return;
    }
    if (isPdf && pdfMode && pdfCopyOnly) {
      setPdfSource({ name: input.name, size: input.size });
      await copyPages(input);
      return;
    }
    if (isPdf && pdfBuild) {
      const controller = new AbortController();
      pagination.current = controller;
      setPhase('pdf');
      let pdf: typeof import('../pdf/input') | undefined;
      try {
        // Even in preview, process in the browser; do not POST document bytes.
        pdf = await import('../pdf/input');
        const result = await pdf.importPdf(input, controller.signal, () => undefined);
        if (controller.signal.aborted) return;
        setPdfNote(`PDF: ${result.pages} стр.; редактируемых таблиц: ${result.tables}; рисунков: ${result.images}. Сверьте результат с оригиналом. Текст на рисунках не распознаётся.`);
        if (pdfMode) setPdfSource({ name: input.name, size: input.size });
        input = result.file;
      } catch (e) {
        if (!controller.signal.aborted) {
          setError(e instanceof Error ? e.message : 'Не удалось импортировать PDF.');
          if (pdfMode && pdf && e instanceof pdf.PdfEditUnsupported) setCopySource(input);
        }
        return;
      } finally {
        if (pagination.current === controller) { pagination.current = null; setPhase(null); }
      }
    }
    chosenFile.current = input;
    setFile(input);
    run(input);
  }

  return (
      <div className="workspace automatic-workspace">
        <section className="card document" aria-labelledby="document-title">
          <div className="card-heading">
            <h2 id="document-title">{pdfMode ? <>PDF → DOCX {!pdfCopyOnly && <span className="demo-label">Демо-версия</span>}</> : 'Документ'}</h2>
            {pdfMode ? <p id="pdf-limits">{pdfCopyOnly ? 'Сохраните все страницы PDF как изображения в Word. До 60 страниц.' : 'Для редактирования подойдёт PDF с текстом и простой вёрсткой. Для сканов и сложных страниц можно сохранить копию в Word. До 60 страниц.'}</p>
              : demoTabs ? <p>Загрузите отчёт Word. Есть только PDF? <a className="demo-link" href="#pdf-demo">{pdfCopyOnly ? 'Копия страниц PDF' : 'Демо-версия импорта PDF'}</a></p>
              : <p>Файл оформится автоматически после загрузки.</p>}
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
            {file && !phase && !result && <button className="button secondary" type="button" onClick={() => run(file)}>
              Повторить обработку
            </button>}

          </div>

          {pdfBuild && copySource && !phase && !result &&
            <button type="button" className="button secondary" onClick={() => void copyPages(copySource)}>
              Создать копию страниц в Word
            </button>}
          {result && <div className="output" data-wasm-bytes={result.metrics?.wasmBytes}
            data-processing-ms={result.metrics && Math.round(result.metrics.processingMs)}>
            <div className="output-heading"><span className="result-dot" aria-hidden="true">✓</span>
              <h3>{result.visual ? 'Копия страниц готова' : 'Документ готов'}</h3></div>
            <div className="template-actions">
              <a className="button primary" href={result.url} download={result.name}>{result.visual ? 'Скачать копию DOCX' : 'Скачать DOCX'}</a>
            </div>
            {result.info && <ResultDetails notices={result.info.warnings} />}
          </div>}
        </section>

      </div>
  );
}
