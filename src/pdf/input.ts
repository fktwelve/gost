import { getDocument, GlobalWorkerOptions, OPS } from 'pdfjs-dist/legacy/build/pdf.mjs';
import workerUrl from 'pdfjs-dist/legacy/build/pdf.worker.min.mjs?url';
import type { PDFDocumentProxy, PDFPageProxy, TextItem } from 'pdfjs-dist/types/src/display/api';
import JSZip from 'jszip';
import { detectGrids, assignGrid, gridHasUnexplainedInk, type TextBox } from './grid';

GlobalWorkerOptions.workerSrc = workerUrl;
const office = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships/';
const pkg = 'http://schemas.openxmlformats.org/package/2006/';
const drawing = 'http://schemas.openxmlformats.org/drawingml/2006/';

export async function openPdf(file: Blob, signal?: AbortSignal): Promise<{ document: PDFDocumentProxy; close: () => Promise<void> }> {
  const data = await file.arrayBuffer();
  signal?.throwIfAborted();
  const task = getDocument({
    data, enableXfa: false, isEvalSupported: false, useWasm: false,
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
type TableBlock = { rows: string[][] };
type Page = { paragraphs: (Paragraph | TableBlock)[]; jpeg?: Blob; width: number; height: number };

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
  const scale = Math.min(6_120_000 / page.width, 8_228_000 / page.height);
  const cx = Math.floor(page.width * scale), cy = Math.floor(page.height * scale);
  return `<w:p><w:pPr><w:jc w:val="center"/>${pageBreak ? '<w:pageBreakBefore/>' : ''}</w:pPr><w:r><w:drawing>
<wp:inline><wp:extent cx="${cx}" cy="${cy}"/><wp:docPr id="${imageId}" name="PDF page ${imageId}"/>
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
    if (page.jpeg) {
      const id = images.length + 1;
      archive.file(`word/media/pdf-page-${id}.jpg`, page.jpeg.arrayBuffer());
      images.push(`<Relationship Id="rId${id}" Type="${office}image" Target="media/pdf-page-${id}.jpg"/>`);
      return imageXml(id, page, index > 0);
    }
    const paragraphs = page.paragraphs.map(block => {
      if ('rows' in block) {
        const cols=block.rows[0].length, w=Math.floor(9639/cols);
        const rows=block.rows.map((row,i)=>`<w:tr>${i===0&&block.rows.length>1?'<w:trPr><w:tblHeader/></w:trPr>':''}${row.map(cell=>`<w:tc><w:tcPr><w:tcW w:w="${w}" w:type="dxa"/></w:tcPr><w:p><w:r><w:t xml:space="preserve">${xml(cell)}</w:t></w:r></w:p></w:tc>`).join('')}</w:tr>`).join('');
        return `<w:tbl><w:tblPr><w:tblW w:w="9639" w:type="dxa"/></w:tblPr><w:tblGrid>${Array.from({length:cols},()=>`<w:gridCol w:w="${w}"/>`).join('')}</w:tblGrid>${rows}</w:tbl>`;
      }
      const {label,heading,centered,bold}=block;
      const properties = [
        heading ? `<w:pStyle w:val="Heading${heading}"/>` : '',
        (heading || centered) ? '<w:jc w:val="center"/>' : '',
      ].join('');
      return `<w:p><w:pPr>${properties}</w:pPr><w:r>${heading || bold ? '<w:rPr><w:b/></w:rPr>' : ''}<w:t xml:space="preserve">${xml(label)}</w:t></w:r></w:p>`;
    });
    return index === 0 ? paragraphs : [breaks, ...paragraphs];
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
  let tables = 0;
  let keptContents = false;
  try {
    if (doc.numPages > 60) throw new Error('Сейчас поддерживается до 60 страниц PDF. Разделите файл на части.');
    for (let number = 1; number <= doc.numPages; number++) {
      signal.throwIfAborted();
      const page = await doc.getPage(number);
      const viewport = page.getViewport({ scale: 1 });
      const { items, styles } = await page.getTextContent();
      const raw=items.filter((item): item is TextItem => 'str' in item && !!item.str.trim());
      const originalLines = linesFrom(raw, styles, viewport.width);
      // Remove only a centered, standalone physical page number near the bottom.
      const lines = originalLines.filter(line => !(line.y < viewport.height * .075 && line.centered && line.value === String(number)));
      const ops = (await page.getOperatorList()).fnArray;
      const string = lines.map(line => line.value).join(' ');
      const contents = lines.slice(0, 4).some(line => /^Содерж[ае]ние\s*$/i.test(line.value))
        && lines.filter(line => /[.·]{3,}|…/.test(line.value)).length >= 2;
      keptContents ||= contents;
      const reject=()=>new Error(`Страница ${number}: сложная структура PDF. Онлайн-импорт экспериментальный: поддерживает текст и простые прямоугольные таблицы. Загрузите DOCX или используйте локальный расширенный импорт.`);
      if(preservePages || page.rotate!==0 || !/\p{L}{2}/u.test(string) || /[\ufffd\ue000-\uf8ff∫∑∆√]/u.test(string) || raw.some(t=>Math.abs(t.transform[1])>0.1||Math.abs(t.transform[2])>0.1) || ops.some(op=>imageOps.has(op)))throw reject();
      if(ops.some(op=>op===OPS.constructPath)) {
        const canvas=window.document.createElement('canvas');
        try {
          await drawPdf(page,canvas,Math.min(1800,Math.max(viewport.width,viewport.height)*2),signal);
          const ctx=canvas.getContext('2d');if(!ctx)throw reject();
          const scale=canvas.width/viewport.width, raster=ctx.getImageData(0,0,canvas.width,canvas.height);
          const boxes:TextBox[]=raw.map((t,id)=>({id,text:t.str,x0:t.transform[4]*scale,x1:(t.transform[4]+t.width)*scale,y0:(viewport.height-t.transform[5]-t.height)*scale,y1:(viewport.height-t.transform[5]+t.height*.24)*scale}));
          const grids=detectGrids(raster.data,canvas.width,canvas.height,scale);
          if(!grids.length)throw reject();
          const used=new Set<number>();const ordered:{y:number;x:number;block:TableBlock}[]=[];
          for(const g of grids){
            const recovered=assignGrid(g,boxes);
            if(recovered.ids.some(id=>used.has(id))||gridHasUnexplainedInk(g,boxes.filter(b=>recovered.ids.includes(b.id)),raster.data,canvas.width,canvas.height,scale))throw reject();
            recovered.ids.forEach(id=>used.add(id));ordered.push({y:g.y0/scale,x:g.x0/scale,block:{rows:recovered.rows}});
          }
          // Verify that nothing dark outside the recognized text/table bounds
          // is discarded (figures, lines, formulas). Ambiguous pages fail closed.
          const covered=new Uint8Array(canvas.width*canvas.height);
          for(const b of [...boxes,...grids]){
            const pad=Math.ceil(scale*3),x0=Math.max(0,Math.floor(b.x0-pad)),x1=Math.min(canvas.width,Math.ceil(b.x1+pad));
            for(let y=Math.max(0,Math.floor(b.y0-pad));y<Math.min(canvas.height,Math.ceil(b.y1+pad));y++)covered.fill(1,y*canvas.width+x0,y*canvas.width+x1);
          }
          let unknown=0;for(let i=0;i<covered.length;i++){if(covered[i])continue;const j=i*4,d=raster.data;if(d[j+3]>100&&Math.min(d[j],d[j+1],d[j+2])<125&&(d[j]+d[j+1]+d[j+2])/3<185&&++unknown>Math.max(20,scale*scale*12))throw reject();}
          const remaining=linesFrom(raw.filter((_,id)=>!used.has(id)),styles,viewport.width).filter(line=>!(line.y<viewport.height*.075&&line.centered&&line.value===String(number)));
          if(!contents&&remaining.filter(line=>line.columnGap).length>1)throw reject();
          const blocks:(Paragraph|TableBlock)[]=[];let pending:Line[]=[];let next=0;
          const flush=()=>{blocks.push(...paragraphsFrom(pending));pending=[];};
          for(const line of remaining){while(next<ordered.length&&ordered[next].y<viewport.height-line.y){flush();blocks.push(ordered[next++].block);}pending.push(line);}
          flush();while(next<ordered.length)blocks.push(ordered[next++].block);
          pages.push({paragraphs:blocks,width:viewport.width,height:viewport.height});tables+=grids.length;
        } catch(e) {signal.throwIfAborted();throw reject();} finally {canvas.width=canvas.height=0;}
      } else {
        if(!contents&&lines.filter(line=>line.columnGap).length>1)throw reject();
        pages.push({paragraphs:paragraphsFrom(lines),width:viewport.width,height:viewport.height});
      }
      page.cleanup();
      progress(number, doc.numPages);
    }
    return { file: await makeWord(file.name, pages), pages: pages.length, images, tables, keptContents };
  } finally {
    await close();
  }
}
