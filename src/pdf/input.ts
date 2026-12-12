import { getDocument, GlobalWorkerOptions, OPS } from 'pdfjs-dist/legacy/build/pdf.mjs';
import workerUrl from 'pdfjs-dist/legacy/build/pdf.worker.min.mjs?url';
import type { PDFDocumentProxy, PDFPageProxy, TextItem } from 'pdfjs-dist/types/src/display/api';
import JSZip from 'jszip';
import { ruledGrid } from './grid';
import { singlePhoto } from './photo';

GlobalWorkerOptions.workerSrc = workerUrl;
const office = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships/';
const pkg = 'http://schemas.openxmlformats.org/package/2006/';
const drawing = 'http://schemas.openxmlformats.org/drawingml/2006/';

export async function openPdf(file: Blob, signal?: AbortSignal): Promise<{ document: PDFDocumentProxy; close: () => Promise<void> }> {
  const data = await file.arrayBuffer();
  signal?.throwIfAborted();
  const task = getDocument({
    data, enableXfa: false, useWasm: false,
    isOffscreenCanvasSupported: false, isImageDecoderSupported: false, maxImageSize: 24_000_000,
  });
  const stop = () => { void task.destroy().catch(() => undefined); };
  signal?.addEventListener('abort', stop, { once: true });
  try {
    return { document: await task.promise, close: () => task.destroy() };
  } catch (error) {
    stop();
    signal?.throwIfAborted();
    if (error instanceof Error && error.name === 'PasswordException') throw new Error('PDF защищён паролем.');
    throw new Error('Не удалось прочитать PDF.');
  } finally {
    signal?.removeEventListener('abort', stop);
  }
}

export async function drawPdf(page: PDFPageProxy, canvas: HTMLCanvasElement, maxEdge: number, signal?: AbortSignal) {
  const base = page.getViewport({ scale: 1 });
  const viewport = page.getViewport({ scale: maxEdge / Math.max(base.width, base.height) });
  canvas.width = Math.ceil(viewport.width);
  canvas.height = Math.ceil(viewport.height);
  const job = page.render({ canvas, viewport, background: '#ffffff', intent: 'print' });
  const cancel = () => job.cancel();
  signal?.addEventListener('abort', cancel, { once: true });
  try {
    await job.promise;
  } finally {
    signal?.removeEventListener('abort', cancel);
  }
  signal?.throwIfAborted();
}

type Line = { value: string; y: number; height: number; left: number; centered: boolean; bold: boolean; columnGap: boolean };
type Paragraph = { label: string; heading: number; centered: boolean; bold: boolean };
type Grid = NonNullable<ReturnType<typeof ruledGrid>>;
type Page = { paragraphs: Paragraph[]; table?: Grid; afterTable?: Paragraph[]; afterImage?: Paragraph[]; jpeg?: Blob; width: number; height: number };

const imageOps = new Set<number>([
  OPS.paintImageXObject, OPS.paintInlineImageXObject, OPS.paintImageMaskXObject,
  OPS.paintInlineImageXObjectGroup, OPS.paintImageXObjectRepeat,
]);

function linesFrom(items: TextItem[], fonts: Record<string, { fontFamily?: string }>, width: number): Line[] {
  const groups = new Map<number, TextItem[]>();
  for (const item of items) {
    if (!item.str.trim()) continue;
    const y = Math.round(item.transform[5] / 2) * 2;
    const group = groups.get(y) ?? [];
    group.push(item);
    groups.set(y, group);
  }
  return [...groups.entries()].sort(([a], [b]) => b - a).map(([y, group]) => {
    group.sort((a, b) => a.transform[4] - b.transform[4]);
    const left = group[0].transform[4];
    const right = group[group.length - 1].transform[4] + group[group.length - 1].width;
    let value = '';
    let columnGap = false;
    let edge = left;
    for (const item of group) {
      const gap = item.transform[4] - edge;
      if (value && gap > Math.max(1.3, item.height * 0.13) && !value.endsWith(' ')) value += ' ';
      value += item.str;
      edge = item.transform[4] + item.width;
      columnGap ||= gap > 36;
    }
    return {
      value: value.trim(), y, height: Math.max(...group.map(item => item.height)), left,
      centered: Math.abs((left + right) / 2 - width / 2) < 20 && right - left < width * 0.82,
      bold: group.every(item => /bold/i.test(fonts[item.fontName]?.fontFamily ?? '')),
      columnGap,
    };
  });
}

function paragraphsFrom(lines: Line[]): Paragraph[] {
  const sizes = lines.map(line => line.height).sort((a, b) => a - b);
  const ordinary = sizes[Math.floor(sizes.length / 2)] || 12;
  const paragraphs: Paragraph[] = [];
  let previous: Line | undefined;
  for (const line of lines) {
    const numbering = line.value.match(/^(\d{1,2}(?:\.\d{1,2})*)\.\s+\p{L}/u);
    const heading = numbering && (line.bold || line.centered) ? Math.min(3, numbering[1].split('.').length)
      : line.bold && line.height > ordinary * 1.18 && line.value.length < 110 ? 1 : 0;
    const last = paragraphs.at(-1);
    if (last && previous && !heading && !last.heading && !line.centered && !previous.centered &&
        previous.y - line.y < ordinary * 1.7 && line.left < previous.left + 9) {
      last.label += ' ' + line.value;
    } else {
      paragraphs.push({ label: line.value, heading, centered: line.centered, bold: line.bold });
    }
    previous = line;
  }
  return paragraphs;
}

function xml(value: string) {
  return value.replace(/[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]/g, '')
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
}

function imageXml(imageId: number, page: Page, pageBreak: boolean) {
  const scale = Math.min(6_120_000 / page.width, 8_228_000 / page.height, page.afterImage ? 6000 : Infinity);
  const cx = Math.floor(page.width * scale), cy = Math.floor(page.height * scale);
  return `<w:p><w:pPr><w:jc w:val="center"/>${pageBreak ? '<w:pageBreakBefore/>' : ''}</w:pPr><w:r><w:drawing>
<wp:inline><wp:extent cx="${cx}" cy="${cy}"/><wp:docPr id="${imageId}" name="PDF ${page.afterImage ? 'figure' : 'page'} ${imageId}"/>
<a:graphic><a:graphicData uri="${drawing}picture"><pic:pic>
<pic:nvPicPr><pic:cNvPr id="${imageId}" name="PDF page"/><pic:cNvPicPr/></pic:nvPicPr>
<pic:blipFill><a:blip r:embed="rId${imageId}"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill>
<pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="${cx}" cy="${cy}"/></a:xfrm>
<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr>
</pic:pic></a:graphicData></a:graphic></wp:inline></w:drawing></w:r></w:p>`;
}

async function makeWord(name: string, pages: Page[]) {
  const archive = new JSZip();
  const content = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml';
  const relationships = (body: string) => `<Relationships xmlns="${pkg}relationships">${body}</Relationships>`;
  archive.file('[Content_Types].xml', `<Types xmlns="${pkg}content-types">
<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
<Default Extension="jpg" ContentType="image/jpeg"/>
<Override PartName="/word/document.xml" ContentType="${content}"/></Types>`);
  archive.file('_rels/.rels', relationships(`<Relationship Id="rId1" Type="${office}officeDocument" Target="word/document.xml"/>`));
  const images: string[] = [];
  const breaks = '<w:p><w:r><w:br w:type="page"/></w:r></w:p>';
  const blocks = pages.flatMap((page, index) => {
    let image: string | undefined;
    if (page.jpeg) {
      const id = images.length + 1;
      archive.file(`word/media/pdf-page-${id}.jpg`, page.jpeg.arrayBuffer());
      images.push(`<Relationship Id="rId${id}" Type="${office}image" Target="media/pdf-page-${id}.jpg"/>`);
      image = imageXml(id, page, index > 0 && !page.paragraphs.length);
      if (!page.afterImage) return image;
    }
    const renderParagraph = ({ label, heading, centered, bold }: Paragraph) => {
      const properties = [
        heading ? `<w:pStyle w:val="Heading${heading}"/>` : '',
        (heading || centered) ? '<w:jc w:val="center"/>' : '',
      ].join('');
      return `<w:p><w:pPr>${properties}</w:pPr><w:r>${heading || bold ? '<w:rPr><w:b/></w:rPr>' : ''}<w:t xml:space="preserve">${xml(label)}</w:t></w:r></w:p>`;
    };
    const paragraphs = page.paragraphs.map(renderParagraph);
    if (image) paragraphs.push(image, ...(page.afterImage ?? []).map(renderParagraph));
    if (page.table) {
      const { widths, rows } = page.table;
      const grid = widths.map(width => `<w:gridCol w:w="${width}"/>`).join('');
      const contents = rows.map(row => '<w:tr>' + row.map((label, index) =>
        `<w:tc><w:tcPr><w:tcW w:w="${widths[index]}" w:type="dxa"/></w:tcPr><w:p><w:r><w:t>${xml(label)}</w:t></w:r></w:p></w:tc>`
      ).join('') + '</w:tr>').join('');
      paragraphs.push(`<w:tbl><w:tblPr/><w:tblGrid>${grid}</w:tblGrid>${contents}</w:tbl>`);
      paragraphs.push(...(page.afterTable ?? []).map(renderParagraph));
    }
    return index === 0 || (image && !page.paragraphs.length) ? paragraphs : [breaks, ...paragraphs];
  });
  if (images.length) archive.file('word/_rels/document.xml.rels', relationships(images.join('')));
  archive.file('word/document.xml', `<w:document xmlns:w="${office.replace('officeDocument/2006/relationships/', 'wordprocessingml/2006/main')}"
xmlns:r="${office.slice(0, -1)}" xmlns:wp="${drawing}wordprocessingDrawing" xmlns:a="${drawing}main" xmlns:pic="${drawing}picture">
<w:body>${blocks.join('')}<w:sectPr/></w:body></w:document>`);
  const data = await archive.generateAsync({ type: 'blob', mimeType: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document' });
  if (data.size > 20 * 1024 * 1024) throw new Error('Копия PDF превышает 20 МБ. Разделите PDF на части.');
  return new File([data], name.replace(/\.pdf$/i, '.docx'), { type: data.type });
}

export async function importPdf(file: File, signal: AbortSignal, progress: (page: number, total: number) => void, preservePages = false) {
  const { document: doc, close } = await openPdf(file, signal);
  const pages: Page[] = [];
  let images = 0;
  let keptContents = false;
  try {
    if (doc.numPages > 60) throw new Error('Сейчас поддерживается до 60 страниц PDF. Разделите файл на части.');
    for (let number = 1; number <= doc.numPages; number++) {
      signal.throwIfAborted();
      const page = await doc.getPage(number);
      const viewport = page.getViewport({ scale: 1 });
      const { items, styles } = await page.getTextContent();
      const textItems = items.filter((item): item is TextItem => 'str' in item);
      const originalLines = linesFrom(textItems, styles, viewport.width);
      // Remove only a centered, standalone physical page number near the bottom.
      const lines = originalLines.filter(line => !(line.y < viewport.height * .075 && line.centered && line.value === String(number))); 
      const operators = await page.getOperatorList();
      const ops = operators.fnArray;
      const string = lines.map(line => line.value).join(' ');
      const contents = lines.slice(0, 4).some(line => /^Содержание\s*$/i.test(line.value))
        && lines.filter(line => /[.·]{3,}|…/.test(line.value)).length >= 2;
      keptContents ||= contents;
      const table = !preservePages && !contents && !page.rotate && !ops.some(op => imageOps.has(op))
        && !/[\ufffd\ue000-\uf8ff∫∑∆√]/u.test(string) ? ruledGrid(operators, textItems) : undefined;
      const complex = preservePages || contents || page.rotate !== 0 || !/\p{L}{2}/u.test(string) || /[\ufffd\ue000-\uf8ff∫∑∆√]/u.test(string)
        || viewport.width > viewport.height || lines.filter(line => line.columnGap).length > 1
        || ops.some(op => imageOps.has(op)) || ops.includes(OPS.constructPath);
      const photo = !preservePages && !contents && !page.rotate && /\p{L}{2}/u.test(string)
        && !/[\ufffd\ue000-\uf8ff∫∑∆√]/u.test(string)
        && ops.filter(op => imageOps.has(op)).length === 1 ? singlePhoto(operators) : undefined;
      const outsidePhoto = photo && textItems.every(item => !item.str.trim() ||
        item.transform[5] > photo.top || item.transform[5] + item.height < photo.bottom);
      if (photo && outsidePhoto && photo.left >= 0 && photo.bottom >= 0 &&
          photo.right <= viewport.width && photo.top <= viewport.height) {
        const rendered = document.createElement('canvas');
        await drawPdf(page, rendered, 1600, signal);
        const scale = 1600 / Math.max(viewport.width, viewport.height);
        const canvas = document.createElement('canvas');
        canvas.width = Math.ceil((photo.right - photo.left) * scale);
        canvas.height = Math.ceil((photo.top - photo.bottom) * scale);
        const context = canvas.getContext('2d');
        if (!context) throw new Error('Не удалось подготовить рисунок PDF.');
        context.drawImage(rendered, photo.left * scale, (viewport.height - photo.top) * scale,
          canvas.width, canvas.height, 0, 0, canvas.width, canvas.height);
        rendered.width = rendered.height = 0;
        const jpeg = await new Promise<Blob | null>(resolve => canvas.toBlob(resolve, 'image/jpeg', 0.96));
        if (!jpeg) throw new Error('Не удалось сохранить рисунок PDF.');
        pages.push({ jpeg, width: canvas.width, height: canvas.height,
          paragraphs: paragraphsFrom(lines.filter(line => line.y > photo.top)),
          afterImage: paragraphsFrom(lines.filter(line => line.y < photo.bottom)) });
        canvas.width = canvas.height = 0;
      } else if (table) {
        pages.push({ table, paragraphs: paragraphsFrom(lines.filter(line => line.y > table.top)),
          afterTable: paragraphsFrom(lines.filter(line => line.y < table.bottom)), width: viewport.width, height: viewport.height });
      } else if (complex) {
        const canvas = document.createElement('canvas');
        await drawPdf(page, canvas, 1600, signal);
        const jpeg = await new Promise<Blob | null>(resolve => canvas.toBlob(resolve, 'image/jpeg', 0.96));
        if (!jpeg) throw new Error('Не удалось сохранить страницу PDF.');
        pages.push({ paragraphs: [], jpeg, width: canvas.width, height: canvas.height });
        canvas.width = canvas.height = 0;
        images++;
      } else {
        pages.push({ paragraphs: paragraphsFrom(lines), width: viewport.width, height: viewport.height });
      }
      page.cleanup();
      progress(number, doc.numPages);
    }
    return { file: await makeWord(file.name, pages), pages: pages.length, images, keptContents, tables: pages.filter(page => page.table).length };
  } finally {
    await close();
  }
}
