import { useEffect, useRef, useState } from 'react';
import type { ChangeEvent, FormEvent } from 'react';
import { DocumentWorker } from '../engine/client';
import type { Analysis, ExportInfo, FormatOptions, Reply } from '../engine/protocol';
import { bibliographicLabels, bibliographyFields, settings, sources, titleFields, warningLabels } from './options';

type Phase = 'runtime' | 'analyze' | 'format' | null;
type Result = {
  url: string;
  name: string;
  info: ExportInfo;
  metrics: { processingMs: number; wasmBytes: number };
};
type Setting = typeof settings[number][0];

const labels = {
  runtime: 'Загружаем локальный обработчик…',
  analyze: 'Читаем структуру документа…',
  format: 'Оформляем документ и проверяем целостность…',
};
const baseSettings = { tables: true, drawings: true, references: true, bibliography: true, toc: true };
const sizeLabel = (size: number) => size > 1_048_576
  ? `${(size / 1_048_576).toLocaleString('ru', { maximumFractionDigits: 1 })} МБ`
  : `${Math.max(1, Math.round(size / 1024))} КБ`;

function DocumentMark({ small = false }: { small?: boolean }) {
  return <span aria-hidden="true" className={small ? 'paper-mark small' : 'paper-mark'}>
    <i /><i /><i />
  </span>;
}

function Warnings({ warnings }: { warnings: string[] }) {
  if (!warnings.length) return null;
  return <ul className="warnings">
    {warnings.map(code => <li key={code}>{warningLabels[code] ?? code}</li>)}
  </ul>;
}

export default function App() {
  const [file, setFile] = useState<File | null>(null);
  const [analysis, setAnalysis] = useState<Analysis | null>(null);
  const [phase, setPhase] = useState<Phase>(null);
  const [error, setError] = useState('');
  const [result, setResult] = useState<Result | null>(null);
  const [dragging, setDragging] = useState(false);
  const [options, setOptions] = useState(baseSettings);
  const [titleEnabled, setTitleEnabled] = useState(false);
  const [existingYear, setExistingYear] = useState('');
  const [templateMessage, setTemplateMessage] = useState('');
  const templateInput = useRef<HTMLInputElement>(null);
  const [title, setTitle] = useState<Record<string, string>>({ year: String(new Date().getFullYear()) });
  const [depth, setDepth] = useState(2);
  const [overrides, setOverrides] = useState<NonNullable<FormatOptions['overrides']>>({});
  const [bibliography, setBibliography] = useState<NonNullable<FormatOptions['bibliography_approvals']>>({});
  const worker = useRef(new DocumentWorker());
  const fileInput = useRef<HTMLInputElement>(null);
  const downloadUrl = useRef('');
  const chosenFile = useRef<File | null>(null);
  const phaseTimer = useRef<ReturnType<typeof setTimeout> | null>(null);

  function cancelTimer() {
    if (phaseTimer.current) clearTimeout(phaseTimer.current);
    phaseTimer.current = null;
  }

  useEffect(() => {
    const client = worker.current;
    return () => {
      client.stop();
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
    cancelTimer();
    setPhase(null);
  }

  function reset() {
    cancel();
    clearResult();
    chosenFile.current = null;
    if (fileInput.current) fileInput.current.value = '';
    setFile(null);
    setAnalysis(null);
    setError('');
    setOverrides({});
    setBibliography({});
    setTitleEnabled(false);
    setExistingYear('');
    setTemplateMessage('');
    setTitle({ year: String(new Date().getFullYear()) });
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
      setExistingYear(message.analysis.existing_cover?.city_line.match(/\d{4}/)?.[0] ?? '');
    } else {
      const blob = new Blob([message.bytes], {
        type: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
      });
      const url = URL.createObjectURL(blob);
      downloadUrl.current = url;
      const name = (chosenFile.current?.name ?? 'Документ').replace(/\.docx$/i, '') + '_fkgost.docx';
      setResult({ url, name, info: message.info, metrics: message.measurements });
      worker.current.stop();
    }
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

  function pick(input?: File) {
    if (!input) return;
    if (!input.name.toLowerCase().endsWith('.docx') || input.size === 0 || input.size > 20 * 1024 * 1024) {
      setError('Выберите непустой документ .docx размером до 20 МБ.');
      return;
    }
    reset();
    chosenFile.current = input;
    setFile(input);
    run('analyze', input);
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!analysis || !file || phase) return;
    clearResult();
    run('format', file, {
      ...options, toc_depth: depth, source_digest: analysis.source_digest, overrides,
      title: titleEnabled && !analysis.existing_cover ? title : undefined,
      title_year: analysis.existing_cover && existingYear && !analysis.existing_cover.city_line.includes(existingYear)
        ? existingYear : undefined,
      bibliography_approvals: bibliography,
    });
  }

  async function importTemplate(data?: File) {
    if (!data) return;
    try {
      if (data.size > 64_000) throw new Error();
      const input: unknown = JSON.parse(await data.text());
      if (!input || typeof input !== 'object' || Array.isArray(input)) throw new Error();
      const fields = input as Record<string, unknown>;
      const entries = titleFields.flatMap(([key]) => {
        const value = fields[key];
        if (value === undefined) return [];
        if (typeof value !== 'string' || value.length > (key === 'year' ? 4 : 400)
            || /[\u0000-\u001f]/.test(value)) throw new Error();
        return [[key, value]];
      });
      setTitle({ year: String(new Date().getFullYear()), ...Object.fromEntries(entries) });
      setTitleEnabled(true);
      setTemplateMessage('Шаблон загружен.');
    } catch {
      setTemplateMessage('Не удалось прочитать шаблон. Выберите JSON, сохранённый из fkgost.');
    }
  }

  function exportTemplate() {
    const blob = new Blob([JSON.stringify(title, null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = 'fkgost-title.json';
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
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

  const editable = analysis?.blocks.filter(block => ['candidate_heading', 'heading'].includes(block.kind)) ?? [];
  const unresolved = analysis?.links.filter(link => link.state === 'review').length ?? 0;
  const formatHint = titleEnabled && !analysis?.existing_cover
    ? titleFields.some(([key]) => key !== 'detail' && !title[key]?.trim())
    : false;

  return <>
    <header className="topbar">
      <div className="topbar-inner">
        <a className="brand" href={import.meta.env.BASE_URL} aria-label="fkgost, главная">
          <span className="brand-icon" aria-hidden="true"><i /><i /><i /></span>
          fkgost
        </a>
        <span className="privacy"><span /> Обработка на устройстве</span>
      </div>
    </header>
    <main>
      <section className="intro" aria-labelledby="main-heading">
        <h1 id="main-heading">Оформление отчётов Word</h1>
        <p>Примените согласованный профиль Губкинского университета к документу DOCX. Файл обрабатывается в браузере.</p>
      </section>

      <form className="workspace" onSubmit={submit}>
        <section className="card document" aria-labelledby="document-title">
          <div className="card-heading">
            <h2 id="document-title">Документ</h2>
            <p>Формулы, таблицы и диаграммы сохраняются в редактируемом виде.</p>
          </div>
          <input ref={fileInput} className="assistive" id="word-file" type="file"
            accept=".docx,application/vnd.openxmlformats-officedocument.wordprocessingml.document"
            onChange={event => pick(event.target.files?.[0])} aria-label="Документ Word" tabIndex={-1} />
          {!file ? <div className={`dropzone ${dragging ? 'dragging' : ''}`}
            onDragOver={event => { event.preventDefault(); setDragging(true); }}
            onDragLeave={() => setDragging(false)}
            onDrop={event => { event.preventDefault(); setDragging(false); pick(event.dataTransfer.files[0]); }}>
            <DocumentMark />
            <strong>Перетащите DOCX сюда</strong>
            <span>До 20 МБ</span>
            <button type="button" className="button primary" onClick={() => fileInput.current?.click()}>
              Выбрать файл
            </button>
          </div> : <div className="file-summary">
            <DocumentMark small />
            <div className="file-description"><strong>{file.name}</strong><span>Документ Word · {sizeLabel(file.size)}</span></div>
            <button type="button" className="button quiet" onClick={reset}>Убрать</button>
          </div>}

          <div className="status" role="status" aria-live="polite">
            {phase && <div className="progress"><span className="spinner" />{labels[phase]}
              <button type="button" className="button quiet" onClick={cancel}>Отменить</button>
            </div>}
            {error && <p className="error">{error}</p>}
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
            {editable.length > 0 && <details className="disclosure">
              <summary>Проверить заголовки <span>{editable.length}</span></summary>
              <ul className="review-list">
                {editable.slice(0, 100).map(block => <li key={block.id}>
                  <span>{block.preview}</span>
                  <select aria-label={`Тип блока ${block.id + 1}`}
                    value={overrides[block.id] ? (overrides[block.id].kind === 'heading' ? String(overrides[block.id].level) : 'paragraph') : ''}
                    onChange={event => {
                      const value = event.target.value;
                      setOverrides(current => {
                        const next = { ...current };
                        if (!value) delete next[block.id];
                        else next[block.id] = value === 'paragraph' ? { kind: 'paragraph', level: 1 } : { kind: 'heading', level: Number(value) };
                        return next;
                      });
                    }}>
                    <option value="">{block.kind === 'heading' ? `Уровень ${block.level} · из файла` : 'Проверить'}</option>
                    <option value="paragraph">Основной текст</option>
                    {[1, 2, 3].map(level => <option key={level} value={level}>Заголовок {level}</option>)}
                  </select>
                </li>)}
              </ul>
              {editable.length > 100 && <p className="note">Показаны первые 100 заголовков.</p>}
            </details>}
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
              <div><h3>Документ готов</h3><span>Целостность проверена</span></div></div>
            <a className="button primary" href={result.url} download={result.name}>Скачать DOCX</a>
            <p>Откройте копию в настольном Word и обновите поля{result.info.has_toc ? ', затем обновите оглавление целиком' : ''}.</p>
            <Warnings warnings={result.info.warnings} />
          </div>}
        </section>

        <aside className="card preferences" aria-labelledby="settings-title">
          <div className="card-heading">
            <h2 id="settings-title">Оформление</h2>
            <p>Профиль Губкинского университета</p>
          </div>
          <dl className="profile-spec">
            <div><dt>Страница</dt><dd>A4</dd></div>
            <div><dt>Основной текст</dt><dd>Times New Roman, 14 пт</dd></div>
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
            {analysis?.existing_cover ? <>
              <p className="note">Титульный лист взят из исходного файла.</p>
              <label className="inline-field">Год на титульном листе
                <input value={existingYear} inputMode="numeric" pattern="(19|20|21)[0-9]{2}" maxLength={4}
                  onChange={event => setExistingYear(event.target.value)} />
              </label>
            </> : <>
              <label className="toggle"><span>Добавить титульный лист</span>
                <input type="checkbox" checked={titleEnabled} onChange={event => setTitleEnabled(event.target.checked)} />
              </label>
              {titleEnabled && <>
                <p className="note">Город — Москва</p>
                <div className="field-grid">
                  {titleFields.map(([key, label]) => <label key={key}>{label}
                    <input autoComplete="off" maxLength={key === 'year' ? 4 : 400} value={title[key] ?? ''}
                      inputMode={key === 'year' ? 'numeric' : 'text'} required={key !== 'detail'}
                      onChange={event => setTitle(current => ({ ...current, [key]: event.target.value }))} />
                  </label>)}
                </div>
              </>}
              <input ref={templateInput} type="file" accept=".json,application/json" hidden
                aria-label="Шаблон титульного листа"
                onChange={event => {
                  void importTemplate(event.target.files?.[0]);
                  event.target.value = '';
                }} />
              <div className="template-actions">
                <button className="button quiet" type="button" onClick={() => templateInput.current?.click()}>
                  Импорт JSON
                </button>
                {titleEnabled && <button className="button quiet" type="button" onClick={exportTemplate}>Экспорт JSON</button>}
              </div>
              {templateMessage && <p className="note" role="status">{templateMessage}</p>}
            </>}
          </details>
          <button type="submit" className="button primary apply" disabled={!analysis || Boolean(phase) || formatHint}>
            Оформить документ
          </button>
        </aside>
      </form>
    </main>
    <footer><span>fkgost</span><span>Документы остаются на вашем устройстве</span></footer>
  </>;
}
