import { PDFDocument } from 'pdf-lib';
import { toCanvas } from 'html-to-image';

function jpeg(canvas: HTMLCanvasElement): Promise<Blob | null> {
  return new Promise(resolve => canvas.toBlob(resolve, 'image/jpeg', 0.94));
}

function paperSize(section: HTMLElement) {
  const horizontal = section.offsetWidth > 900;
  const pxWidth = section.offsetWidth;
  const pxHeight = pxWidth * (horizontal ? 210 / 297 : 297 / 210);
  return { width: pxWidth, height: pxHeight };
}

function containsContent(canvas: HTMLCanvasElement, from: number, to: number) {
  const context = canvas.getContext('2d');
  if (!context) return true;
  const width = canvas.width;
  const raster = context.getImageData(0, from, width, to - from).data;
  let rows = 0;
  for (let y = 0; y < to - from; y += 2) {
    let count = 0, segments = 0;
    let active = false;
    for (let x = 20; x < width - 20; x += 2) {
      const offset = (y * width + x) * 4;
      const marked = raster[offset + 3] && Math.min(raster[offset], raster[offset + 1], raster[offset + 2]) < 215;
      if (marked) {
        count++;
        if (!active) segments++;
      }
      active = Boolean(marked);
    }
    if (count > 5 && (segments > 2 || count < 0.12 * width) && ++rows > 2) return true;
  }
  return false;
}

/** Split browser-rendered pages at gaps between rendered content blocks when possible. */
export async function exportPdf(preview: HTMLElement, signal: AbortSignal) {
  const pages = Array.from(preview.querySelectorAll<HTMLElement>('section.word-sheet'));
  if (!pages.length) throw new Error('Нет страниц для экспорта.');
  const document = await PDFDocument.create();
  document.setTitle('fkgost');
  for (const section of pages) {
    signal.throwIfAborted();
    const paper = paperSize(section);
    if (!paper.width || section.scrollHeight > 28000) {
      throw new Error('Раздел слишком длинный для PDF в браузере. Вставьте разрыв раздела в Word и повторите.');
    }
    const bounds = section.getBoundingClientRect();
    const breaks = Array.from(section.querySelectorAll('article > *, article tr')).map(node => {
      const row = node.getBoundingClientRect();
      return row.bottom - bounds.top;
    });
    const canvas = await toCanvas(section, {
      backgroundColor: '#ffffff', pixelRatio: 1.65, skipFonts: true,
      width: paper.width, height: Math.max(section.scrollHeight, Math.ceil(paper.height)),
    });
    signal.throwIfAborted();
    const ratio = canvas.width / paper.width;
    const slot = Math.floor(paper.height * ratio);
    const padding = Math.round(42 * ratio);
    const article = section.querySelector('article');
    const oneImagePage = article && !article.textContent?.trim() && article.querySelectorAll('img').length === 1;
    if (oneImagePage) {
      const blob = await jpeg(canvas);
      if (!blob) throw new Error('Не удалось собрать скан PDF.');
      const image = await document.embedJpg(await blob.arrayBuffer());
      const page = document.addPage([paper.width * 0.75, paper.height * 0.75]);
      const scale = Math.min(page.getWidth() / canvas.width, page.getHeight() / canvas.height);
      const width = canvas.width * scale, height = canvas.height * scale;
      page.drawImage(image, { x: (page.getWidth() - width) / 2, y: (page.getHeight() - height) / 2, width, height });
      canvas.width = canvas.height = 0;
      continue;
    }
    let offset = 0;
    while (offset < canvas.height) {
      signal.throwIfAborted();
      if (offset > 0 && !containsContent(canvas, offset, Math.min(canvas.height, offset + slot))) {
        offset += slot;
        continue;
      }
      if (document.getPageCount() >= 100) throw new Error('PDF превысил 100 страниц.');
      const inset = offset > 0 ? padding : 0;
      const available = slot - inset;
      let end = Math.min(offset + available, canvas.height);
      if (end < canvas.height && canvas.height - end < 3) end = canvas.height;
      else if (end < canvas.height) {
        const candidates = breaks.map(item => Math.round(item * ratio))
          .filter(item => item > offset + available * 0.82 && item < end);
        if (candidates.length) end = Math.max(...candidates);
      }
      const tile = window.document.createElement('canvas');
      tile.width = canvas.width;
      tile.height = slot;
      const context = tile.getContext('2d');
      if (!context) throw new Error('Браузер не смог открыть предпросмотр.');
      context.fillStyle = '#ffffff';
      context.fillRect(0, 0, tile.width, slot);
      context.drawImage(canvas, 0, offset, canvas.width, end - offset, 0, inset, tile.width, end - offset);
      const blob = await jpeg(tile);
      if (!blob) throw new Error('Не удалось собрать страницу PDF.');
      const image = await document.embedJpg(await blob.arrayBuffer());
      const pdfPage = document.addPage([paper.width * 0.75, paper.height * 0.75]);
      pdfPage.drawImage(image, { x: 0, y: 0, width: pdfPage.getWidth(), height: pdfPage.getHeight() });
      tile.width = tile.height = 0;
      offset = end;
    }
    canvas.width = canvas.height = 0;
  }
  return new Blob([new Uint8Array(await document.save())], { type: 'application/pdf' });
}
