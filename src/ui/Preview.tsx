import { useEffect, useRef, useState } from 'react';
import { drawPdf, openPdf } from '../pdf/input';
import type { PDFDocumentProxy } from 'pdfjs-dist/types/src/display/api';

export function PdfPages({ file }: { file: Blob }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const [document, setDocument] = useState<PDFDocumentProxy | null>(null);
  const [index, setIndex] = useState(1);
  const [error, setError] = useState('');
  useEffect(() => {
    const control = new AbortController();
    let close: (() => Promise<void>) | undefined;
    setDocument(null);
    setIndex(1);
    setError('');
    void openPdf(file, control.signal).then(result => {
      if (control.signal.aborted) {
        void result.close();
      } else {
        close = result.close;
        setDocument(result.document);
      }
    }).catch(() => {
      if (!control.signal.aborted) setError('Не удалось показать PDF.');
    });
    return () => { control.abort(); void close?.(); };
  }, [file]);
  useEffect(() => {
    if (!document || !canvas.current) return;
    const target = canvas.current;
    const control = new AbortController();
    void document.getPage(index).then(page => {
      if (!control.signal.aborted) return drawPdf(page, target, 1250, control.signal);
    }).catch(() => {
      if (!control.signal.aborted) setError('Не удалось показать страницу.');
    });
    return () => control.abort();
  }, [document, index]);
  return <div className="preview-panel">
    {error && <p className="error">{error}</p>}
    {!document && !error && <p className="note" role="status">Загружаем страницы…</p>}
    <canvas ref={canvas} aria-label={`Страница PDF ${index}`} hidden={!document || Boolean(error)} />
    {document && <div className="preview-controls">
      <button type="button" className="button quiet" disabled={index === 1} onClick={() => setIndex(index - 1)}>Назад</button>
      <span>{index} / {document.numPages}</span>
      <button type="button" className="button quiet" disabled={index === document.numPages} onClick={() => setIndex(index + 1)}>Далее</button>
    </div>}
  </div>;
}

export function WordPreview({ file, fileName, charts }: { file: Blob; fileName: string; charts: number }) {
  const target = useRef<HTMLDivElement>(null);
  const cancel = useRef<AbortController | null>(null);
  const url = useRef('');
  const [ready, setReady] = useState(false);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [pdf, setPdf] = useState<{ file: Blob; url: string } | null>(null);
  const [showPdf, setShowPdf] = useState(false);
  useEffect(() => {
    const container = target.current;
    if (!container) return;
    let active = true;
    const holder = window.document.createElement('div');
    void import('docx-preview').then(({ renderAsync }) => renderAsync(file, holder, holder, {
      className: 'word-sheet', useBase64URL: true, breakPages: true,
      ignoreLastRenderedPageBreak: true, renderAltChunks: false,
      renderComments: false, debug: false,
    })).then(() => {
      if (!active) return;
      container.replaceChildren(holder);
      setReady(true);
    }).catch(() => {
      if (active) setError('Не удалось показать Word в браузере.');
    });
    return () => {
      active = false;
      cancel.current?.abort();
      if (url.current) URL.revokeObjectURL(url.current);
    };
  }, [file]);

  async function makePdf() {
    if (busy || !target.current || charts) return;
    setError('');
    setBusy(true);
    const control = new AbortController();
    cancel.current = control;
    try {
      const { exportPdf } = await import('../pdf/export');
      const output = await exportPdf(target.current, control.signal);
      if (control.signal.aborted) return;
      if (url.current) URL.revokeObjectURL(url.current);
      url.current = URL.createObjectURL(output);
      setPdf({ file: output, url: url.current });
    } catch (issue) {
      if (!control.signal.aborted) setError(issue instanceof Error ? issue.message : 'Не удалось сохранить PDF.');
    } finally {
      if (!control.signal.aborted) setBusy(false);
    }
  }

  return <div className="preview-panel word-preview-panel">
    <p className="note">Это браузерный предпросмотр. Раскладка и поля могут отличаться от настольного Word.</p>
    {!!charts && <p className="note">У документа есть редактируемые диаграммы. Для PDF откройте скачанный DOCX в Word, чтобы диаграммы вошли в экспорт.</p>}
    {error && <p className="error">{error}</p>}
    {!ready && !error && <p role="status" className="note">Готовим предпросмотр…</p>}
    {ready && !charts && <div className="template-actions">
      {!pdf && <button className="button secondary" type="button" onClick={makePdf} disabled={busy}>
        {busy ? 'Собираем PDF…' : 'Подготовить PDF'}
      </button>}
      {pdf && <>
        <a className="button primary" href={pdf.url} download={fileName.replace(/\.docx$/i, '.pdf')}>Скачать PDF</a>
        <button className="button secondary" type="button" onClick={() => setShowPdf(value => !value)}>
          {showPdf ? 'Вернуться к виду Word' : 'Предпросмотр PDF'}
        </button>
      </>}
    </div>}
    {showPdf && pdf && <PdfPages file={pdf.file} />}
    <div ref={target} className="word-preview-scroll" hidden={showPdf} tabIndex={0} aria-label="Страницы документа Word" />
  </div>;
}
