import { getDocument, GlobalWorkerOptions, OPS } from 'pdfjs-dist/legacy/build/pdf.mjs';
import workerUrl from 'pdfjs-dist/legacy/build/pdf.worker.min.mjs?url';
import type { PDFDocumentProxy, PDFOperatorList, PDFPageProxy, TextItem } from 'pdfjs-dist/types/src/display/api';
import JSZip from 'jszip';
import { isolatedFigures, standaloneWriterGrid, writerSection, type WriterSection, type FigureBlock } from './figures';
import { detectGrids, assignGrid, gridHasUnexplainedInk, type TextBox } from './grid';
import { proveVector, renderVector, type VectorProof } from './vector';

GlobalWorkerOptions.workerSrc = workerUrl;
const office = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships/';
const pkg = 'http://schemas.openxmlformats.org/package/2006/';
const drawing = 'http://schemas.openxmlformats.org/drawingml/2006/';

export async function openPdf(file: Blob, signal?: AbortSignal): Promise<{ document: PDFDocumentProxy; close: () => Promise<void> }> {
  const data = await file.arrayBuffer();
  signal?.throwIfAborted();
  // Current PDF.js removed its dynamic evaluator and this option. Keep the
  // explicit legacy opt-out without casting away checks on supported settings.
  const legacySafety = { isEvalSupported: false } as const;
  const task = getDocument({
    ...legacySafety, data, enableXfa: false, useWasm: false, stopAtErrors: true,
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

type Line = { value: string; y: number; height: number; left: number; right: number; centered: boolean; bold: boolean; columnGap: boolean; overprint: boolean };
type Paragraph = { label: string; heading: number; centered: boolean; bold: boolean };
type TableBlock = { rows: string[][] };
type Page = { paragraphs: (Paragraph | TableBlock | FigureBlock)[]; width: number; height: number };

export class PdfEditUnsupported extends Error {}

const imageOps = new Set<number>([
  OPS.paintImageXObject, OPS.paintInlineImageXObject, OPS.paintImageMaskXObject,
  OPS.paintInlineImageXObjectGroup, OPS.paintImageXObjectRepeat, OPS.paintImageMaskXObjectGroup,
  OPS.paintImageMaskXObjectRepeat, OPS.paintSolidColorImageMask,
]);

// PDF.js extracts invisible text too, but the editable writer would make it
// visible. Check the paint state *at the text operator*, not simply the
// existence of white ink (many ordinary documents have a white background).
/** A PDF clip still applies: exempt only the confirmed near-page rectangle, before text. */
function rectangularPath(style: number, packed: unknown) {
  // PDF.js v6 represents this path as move / three lines / close. Do not accept
  // a matching bounding box if the real path contains an inset, curve or hole.
  if (style !== OPS.endPath || !Array.isArray(packed) || packed.length !== 1
      || !(packed[0] instanceof Float32Array) || packed[0].length !== 13) return;
  const [m, ax, ay, l1, bx, by, l2, cx, cy, l3, dx, dy, close] = packed[0];
  if (m !== 0 || l1 !== 1 || l2 !== 1 || l3 !== 1 || close !== 4
      || ![ax, ay, bx, by, cx, cy, dx, dy].every(Number.isFinite)) return;
  const horizontal = ay === by && cy === dy && ax === dx && bx === cx;
  const vertical = ax === bx && cx === dx && ay === dy && by === cy;
  if (!horizontal && !vertical) return;
  const left = Math.min(ax,bx,cx,dx), right = Math.max(ax,bx,cx,dx);
  const bottom = Math.min(ay,by,cy,dy), top = Math.max(ay,by,cy,dy);
  if (right > left && top > bottom) return [left,bottom,right,top];
}

function writerClip(ops: PDFOperatorList): WriterSection | undefined {
  const section=writerSection(ops);
  if (!section) return;
  const a=ops.argsArray, n=section.clip;
  const bounds=rectangularPath(a[n+1][0],a[n+1][1]);
  if (!bounds) return;
  const [w,b,c,h,x,y]=a[n+3];
  const [,px,py]=a[n+5];
  if (b!==0 || c!==0 || !(w>0 && h>0) || ![w,h,x,y,px,py].every(Number.isFinite)) return;
  const corners=[x,y,x+w,y+h];
  // No more than 0.08 point AND a quarter of a pixel. Every edge must
  // also be pure white in the decoded object and the physical composite.
  if (bounds.every((v,j)=>Math.abs(v-corners[j])<=Math.min(.08,.25*(j%2 ? h/py : w/px)))) return section;
  // A second, stricter proof for one isolated opaque image, not a larger
  // tolerance. No expansion or grid/figure combination is permitted. Every
  // discrepant strip must be inward, strictly subpixel, and corroborated
  // by a measured white pixel ring and the full page composite, below.
  const inset=bounds.map((v,j)=>(v-corners[j])*(j<2 ? 1 : -1));
  if (section.grid || inset.some((v,j)=>v < -.0001 || v >= .25*(j%2 ? h/py : w/px))) return;
  return {...section, whiteInsetClip: bounds};
}

function pageRectangleClip(style: number, packed: unknown, view: readonly number[], text: TextItem[]): boolean {
  const bounds=rectangularPath(style,packed);
  if (!bounds || view.length!==4 || !text.length || !view.every(Number.isFinite)
      || bounds.some((v,j) => Math.abs(v-view[j]) > .10)) return false;
  const [left,bottom,right,top]=bounds;
  return text.every(t => {
    const [, b, c, , x, y] = t.transform;
    return [b,c,x,y,t.width,t.height].every(Number.isFinite) && b === 0 && c === 0
      && t.width > 0 && t.height > 0 && x - t.height >= left && x + t.width + t.height <= right
      && y - t.height >= bottom && y + t.height <= top;
  });
}

function unsafeTextLayer({fnArray, argsArray}: PDFOperatorList, text: TextItem[], view: readonly number[], pageClips: Set<number>, writer?: WriterSection) {
  let paint = {mode:0, whiteFill:false, whiteStroke:false, clipped:false, transformed:false, lineWidth:1};
  let textSeen = false;
  let checksLeft = 1_000_000;
  const stack: (typeof paint)[] = [];
  for (const [i, op] of fnArray.entries()) {
    const a = argsArray[i];
    if (op === OPS.beginAnnotation || (op === OPS.beginMarkedContentProps && a[0] === 'OC')) return true;
    if (op === OPS.save || op === OPS.paintFormXObjectBegin || op === OPS.beginGroup) {
      stack.push({...paint});
      if (op !== OPS.save) paint.transformed = true;
    } else if (op === OPS.restore || op === OPS.paintFormXObjectEnd || op === OPS.endGroup) {
      const previous = stack.pop();
      if (!previous) return true;
      paint = previous;
    } else if (op === OPS.setTextRenderingMode) paint.mode = a[0];
    else if (op === OPS.setFillRGBColor) paint.whiteFill = a[0] === '#ffffff';
    else if (op === OPS.setStrokeRGBColor) paint.whiteStroke = a[0] === '#ffffff';
    else if (op === OPS.setLineWidth) paint.lineWidth = a[0];
    else if (op === OPS.transform) paint.transformed = true;
    else if (op === OPS.constructPath && textSeen) {
      // Text extraction ignores later paint. A blank cell might actually
      // contain a value covered by a filled path or a broad/white stroke.
      // Compare only in untransformed page coordinates. Do not remove text
      // based on this bound: ambiguity must stop the entire download.
      const [style, , bounds] = a;
      const strokeOnly = style === OPS.stroke || style === OPS.closeStroke;
      if (style === OPS.endPath || (strokeOnly && !paint.whiteStroke && paint.lineWidth <= 2.5)) continue;
      if (paint.transformed || !bounds || bounds.length !== 4 || !bounds.every(Number.isFinite)
          || !Number.isFinite(paint.lineWidth) || (checksLeft -= text.length) < 0) return true;
      const [x0, y0, x1, y1] = bounds;
      const pad = (style === OPS.fill || style === OPS.eoFill) ? 0 : paint.lineWidth / 2;
      if (text.some(t => t.transform[4] < x1 + pad && t.transform[4] + t.width > x0 - pad
          && t.transform[5] - .25*t.height < y1 + pad && t.transform[5] + t.height > y0 - pad)) return true;
    }
    else if (op === OPS.clip || op === OPS.eoClip) {
      // Only a fully scoped figure may restore the page rectangle. The
      // image's own clip is never exempted from the text visibility guard.
      const reopened = writer && i===writer.resume && pageClips.size===1 && pageClips.has(writer.start+1);
      if (((!textSeen && pageClips.size === 0) || reopened) && !paint.clipped && !paint.transformed
          && fnArray[i+1] === OPS.constructPath
          && pageRectangleClip(argsArray[i+1][0], argsArray[i+1][1], view, text)) {
        pageClips.add(i+1);
      } else paint.clipped = true;
    }
    else if (op === OPS.setFillTransparent || op === OPS.setStrokeTransparent) return true;
    else if (op === OPS.setGState && a[0].some(([key, v]: [string, unknown]) =>
      ((key === 'ca' || key === 'CA') && v !== 1) || (key === 'SMask' && v !== false)
        || (key === 'BM' && v !== 'source-over'))) return true;
    else if (op === OPS.showText || op === OPS.showSpacedText
      || op === OPS.nextLineShowText || op === OPS.nextLineSetSpacingShowText) {
      textSeen = true;
      // Only plain fill (0), stroke (1) or both (2); other modes hide or clip text.
      if (paint.clipped || ![0, 1, 2].includes(paint.mode)
          || (paint.mode !== 1 && paint.whiteFill) || (paint.mode !== 0 && paint.whiteStroke)) return true;
    }
  }
  return stack.length !== 0;
}

// A separately drawn superscript/subscript cannot be flattened to a single
// baseline. Inspect original coordinates, not rounded line numbers or PDF
// stream order. Only compare within the same text region / table cell.
function hasOffsetRun(items: TextItem[]): boolean {
  if (items.length < 2) return false;
  const columns = new Map<number, TextItem[]>();
  // Index left edges in four-point buckets. Binary search their baselines
  // so aligned columns on a long page do not require a page-wide pair scan.
  for (const item of items) {
    if (!(item.width > 0 && item.height > 0)) continue;
    const key = Math.floor(item.transform[4] / 4);
    const column = columns.get(key) ?? [];
    column.push(item);
    columns.set(key, column);
  }
  for (const column of columns.values()) column.sort((a,b) => a.transform[5] - b.transform[5]);
  for (const base of items) {
    if (!(base.width > 0 && base.height > 0)) continue;
    const em = base.height, edge = base.transform[4] + base.width, y = base.transform[5];
    // An index can be the same size as its base and separated by a little
    // spacing. Only its baseline distinguishes it from plain text. A font
    // change on an aligned baseline must not trigger this check.
    const gap = Math.min(3, 0.23 * em), shift = 0.65 * em;
    const k0 = Math.floor((edge - gap) / 4), k1 = Math.floor((edge + gap) / 4);
    for (const key of new Set([k0, Math.floor(edge/4), k1])) {
      const column = columns.get(key);
      if (!column) continue;
      let low = 0, high = column.length;
      while (low < high) {
        const mid = (low + high) >>> 1;
        if (column[mid].transform[5] < y - shift) low = mid + 1;
        else high = mid;
      }
      for (let i = low; i < column.length; i++) {
        const run = column[i], delta = run.transform[5] - y;
        if (delta > shift) break;
        if (Math.abs(delta) >= Math.min(.25, 0.08 * em)
            && run.transform[4] > base.transform[4] && Math.abs(run.transform[4] - edge) <= gap) return true;
      }
    }
  }
  return false;
}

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
    let columnGap = false, overprint = false;
    let edge = left;
    for (const item of group) {
      const gap = item.transform[4] - edge;
      if (value && gap > Math.max(1.3, item.height * 0.13) && !value.endsWith(' ')) value += ' ';
      value += item.str;
      edge = item.transform[4] + item.width;
      columnGap ||= gap > 36;
      overprint ||= gap < -Math.max(.5, item.width * .35);
    }
    return {
      value: value.trim(), y, height: Math.max(...group.map(item => item.height)), left, right,
      centered: Math.abs((left + right) / 2 - width / 2) < 20 && right - left < width * 0.82,
      bold: group.every(item => /bold/i.test(fonts[item.fontName]?.fontFamily ?? '')),
      columnGap, overprint,
    };
  });
}

/** Reject two staggered text lanes when we cannot prove their reading order. */
function hasStaggeredColumns(lines: Line[], width: number): boolean {
  for (let i = 0; i + 3 < lines.length; i++) {
    const rows = lines.slice(i, i + 4);
    if (rows.some((r, j) => r.centered || r.columnGap || r.overprint || !/\p{L}{2}/u.test(r.value)
      || (j > 0 && rows[j - 1].y - r.y > 3 * Math.max(rows[j - 1].height, r.height)))) continue;
    const [a, b, c, d] = rows.sort((x, y) => x.left - y.left);
    if (b.left - a.left > 12 || d.left - c.left > 12 || c.left - b.left < width * .2
      || c.left - Math.max(a.right, b.right) <= 36) continue;
    const top = Math.min(Math.max(a.y, b.y), Math.max(c.y, d.y));
    const bottom = Math.max(Math.min(a.y, b.y), Math.min(c.y, d.y));
    if (top > bottom) return true;
  }
  return false;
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

type TaggedBlock = { paragraph: Paragraph; y: number; singleRun?: number } | { rows: string[][] };

/** Preserve tags on simple pages only if every visible run is represented once. */
async function taggedSimpleBlocks(page: PDFPageProxy, raw: TextItem[], width: number, tableAllowed: boolean,
                                  mixed?: { figure:FigureBlock; section:WriterSection }): Promise<TaggedBlock[] | null> {
  const tree = await page.getStructTree();
  const doc = tree?.children[0];
  if (tree?.role !== 'Root' || tree.children.length !== 1 || !doc || !('role' in doc)
      || doc.role !== 'Document' || doc.children.length < 2 || doc.children.length > 200) return null;
  type Child = typeof doc.children[number];
  const ids = new Set<string>();
  const describe = (p: Child): string | null => {
    if (!('role' in p) || p.role !== 'P' || p.children.length !== 1) return null;
    const leaf = p.children[0];
    if (!('type' in leaf) || leaf.type !== 'content' || !leaf.id || ids.has(leaf.id) || ids.size >= 2000) return null;
    ids.add(leaf.id);
    return leaf.id;
  };
  const skeleton: Array<string | Array<Array<string|null>>> = [];
  let tables = 0, figureId='';
  for (const child of doc.children) {
    if (mixed && 'role' in child && child.role==='P' && child.children.length===1) {
      const node=child.children[0];
      if ('role' in node && node.role==='Figure') {
        // This profile is table-then-image, not an image inside a cell.
        const leaf=node.children[0], f=mixed.figure, box='bbox' in node ? node.bbox : null;
        const actual=[f.x,f.y,f.x+f.width,f.y+f.height];
        if (figureId || !Array.isArray(skeleton.at(-1)) || node.children.length!==1
            || !('type' in leaf) || leaf.type!=='content' || !leaf.id || ids.has(leaf.id)
            || !leaf.id.endsWith('_mc'+mixed.section.mcid)
            || !Array.isArray(box) || box.length!==4 || box.some((v,i)=>!Number.isFinite(v) || Math.abs(v-actual[i])>.10)) return null;
        figureId=leaf.id;
        ids.add(figureId);
        continue;
      }
    }
    if ('role' in child && child.role === 'Table') {
      if (!tableAllowed || ++tables !== 1 || child.children.length < 2 || child.children.length > 200) return null;
      const rows = [];
      for (const row of child.children) {
        if (!('role' in row) || row.role !== 'TR' || row.children.length < 2 || row.children.length > 30
            || (rows.length && rows[0].length !== row.children.length)) return null;
        const cells = [];
        for (const cell of row.children) {
          if (!('role' in cell) || !['TD','TH'].includes(cell.role) || cell.children.length > 1) return null;
          const id = cell.children.length ? describe(cell.children[0]) : null;
          if (cell.children.length && !id) return null;
          cells.push(id);
        }
        rows.push(cells);
      }
      skeleton.push(rows);
    } else {
      const id = describe(child);
      if (!id) return null;
      skeleton.push(id);
    }
  }
  if (tableAllowed !== (tables === 1)) return null;
  if (mixed && (!figureId || typeof skeleton[0]!=='string' || typeof skeleton.at(-1)!=='string')) return null;
  const orderedIds=[...ids];
  const map = new Map([...ids].map(id=>[id,[] as TextItem[]]));
  const stack: Array<string|undefined> = [];
  const seen = new Set<string>();
  const {items, styles} = await page.getTextContent({includeMarkedContent:true});
  let cursor = 0;
  for (const item of items) {
    if ('str' in item) {
      if (!item.str.trim()) continue;
      const old = raw[cursor++];
      const context = stack.filter(id=>id !== undefined);
      if (context.length !== 1 || !old || old.str !== item.str || old.width !== item.width
          || old.height !== item.height || old.fontName !== item.fontName
          || old.transform.length !== item.transform.length
          || !old.transform.every((v,i)=>v===item.transform[i])) return null;
      map.get(context[0]!)!.push(old);
    } else if (item.type === 'beginMarkedContentProps') {
      if (!item.id || !map.has(item.id) || seen.has(item.id)) return null;
      if (mixed && (stack.length || item.id!==orderedIds[seen.size] || !('tag' in item)
          || item.tag!==(item.id===figureId?'Figure':'Standard'))) return null;
      seen.add(item.id);
      stack.push(item.id);
    } else if (item.type === 'beginMarkedContent') {
      if (mixed && (stack.length || !('tag' in item) || item.tag!=='Artifact')) return null;
      stack.push(undefined);
    } else if (item.type === 'endMarkedContent') {
      if (!stack.length) return null;
      stack.pop();
    } else return null;
  }
  if (stack.length || cursor !== raw.length || seen.size !== ids.size) return null;
  if (mixed && map.get(figureId)?.length!==0) return null;
  const singleLine = (id: string) => {
    const run = linesFrom(map.get(id)!,styles,width);
    return run.length === 1 && !run[0].overprint && !run[0].columnGap ? run[0] : null;
  };
  const output: TaggedBlock[] = [];
  let lastY = Infinity;
  for (const element of skeleton) {
    if (typeof element === 'string') {
      const line = singleLine(element);
      if (!line || line.y >= lastY) return null;
      const blocks = paragraphsFrom([line]);
      if (blocks.length !== 1 || blocks[0].heading) return null;
      const group=map.get(element)!;
      const singleRun=tableAllowed && group.length===1 ? raw.indexOf(group[0]) : undefined;
      output.push({paragraph:blocks[0],y:line.y,singleRun});
      lastY = line.y;
    } else {
      const rows: string[][] = [];
      for (const row of element) {
        const cells = [];
        for (const id of row) {
          if (id === null) { cells.push(''); continue; }
          const line = singleLine(id);
          if (!line?.value) return null;
          cells.push(line.value);
        }
        rows.push(cells);
      }
      if (mixed) {
        const grid=mixed.section.grid!;
        if (rows.length!==grid.ys.length-1 || rows[0].length!==grid.xs.length-1) return null;
        for (const [r,row] of element.entries()) for (const [c,id] of row.entries()) {
          if (!id) continue;
          for (const t of map.get(id)!) {
            const x=t.transform[4],y=t.transform[5];
            // Use the tagged font's ascent/descent, not the full em box above
            // its baseline. Cell assignment on the 3x render remains mandatory.
            const face=styles[t.fontName];
            if (!face || face.vertical || !(face.ascent>=.8 && face.ascent<=1.2)
                || !(face.descent<=-.1 && face.descent>=-.4)) return null;
            if (x<=grid.xs[c]+.25 || x+t.width>=grid.xs[c+1]-.25
                || y+face.ascent*t.height>=grid.ys[r]-.25
                || y+face.descent*t.height<=grid.ys[r+1]+.25) return null;
          }
        }
      }
      output.push({rows});
    }
  }
  return output;
}

/** Figure/P order must agree in the tag tree, marked runs and physical geometry.
 * This intentionally covers only one unambiguous raster between plain paragraphs.
 */
async function taggedImageOrder(page: PDFPageProxy, raw: TextItem[], fig: FigureBlock, mcid: number) {
  const tree=await page.getStructTree(), doc=tree?.children[0];
  if (tree?.role!=='Root' || tree.children.length!==1 || !doc || !('role' in doc)
      || doc.role!=='Document' || doc.children.length<3 || doc.children.length>200) return false;
  const expected=new Map<string,boolean>();
  let figureId='';
  for (const p of doc.children) {
    if (!('role' in p) || p.role!=='P' || p.children.length!==1) return false;
    const child=p.children[0], figure='role' in child;
    if (figure && (figureId || child.role!=='Figure' || child.children.length!==1)) return false;
    const leaf=figure?child.children[0]:child;
    if (!('type' in leaf) || leaf.type!=='content' || !leaf.id || expected.has(leaf.id)) return false;
    if (figure) {
      if (!leaf.id.endsWith('_mc'+mcid)) return false;
      const box='bbox' in child ? child.bbox : null;
      const physical=[fig.x,fig.y,fig.x+fig.width,fig.y+fig.height];
      if (!Array.isArray(box) || box.length!==4 || box.some((v,j)=>!Number.isFinite(v) || Math.abs(v-physical[j])>.10)) return false;
      figureId=leaf.id;
    }
    expected.set(leaf.id,figure);
  }
  const ids=[...expected.keys()];
  if (!figureId || ids[0]===figureId || ids.at(-1)===figureId) return false;
  let index=0, cursor=0, y=Infinity;
  let current:string|undefined;
  const runs:TextItem[]=[];
  for (const item of (await page.getTextContent({includeMarkedContent:true})).items) {
    if ('str' in item) {
      if (!item.str.trim()) continue;
      const old=raw[cursor++];
      if (!current || current===figureId || !old || item.str!==old.str || item.width!==old.width
          || item.height!==old.height || item.fontName!==old.fontName || item.transform.length!==old.transform.length
          || !item.transform.every((v,i)=>v===old.transform[i])) return false;
      runs.push(item);
    } else if (item.type==='beginMarkedContentProps') {
      if (current!==undefined || !item.id || item.id!==ids[index++]
          || !('tag' in item) || item.tag!==(item.id===figureId?'Figure':'Standard')) return false;
      current=item.id;
    } else if (item.type==='beginMarkedContent') {
      if (current!==undefined || !('tag' in item) || item.tag!=='Artifact') return false;
      current='';
    } else if (item.type==='endMarkedContent') {
      if (current===undefined) return false;
      if (current===figureId) {
        if (fig.y+fig.height>=y) return false;
        y=fig.y;
      } else if (current) {
        const first=runs[0];
        if (!first || first.transform[5]>=y-2 || runs.some(r=>r.transform[5]!==first.transform[5])) return false;
        y=first.transform[5];
      }
      runs.length=0;current=undefined;
    } else return false;
  }
  return current===undefined && cursor===raw.length && index===ids.length;
}

function xml(value: string) {
  return value.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
}

function imageXml(imageId: number, page: FigureBlock, width = 6_120_000, height = 8_228_000,
                  properties = '<w:jc w:val="center"/>', fullPage = false) {
  const scale = Math.min(12_700, width / page.width, height / page.height);
  const cx = Math.floor(page.width * scale), cy = Math.floor(page.height * scale);
  const desc = typeof page.description==='string'
    ? ' descr="'+xml(page.description).replace(/"/g,'&quot;')+'"' : '';
  const frame = fullPage ? 'anchor' : 'inline';
  const position = fullPage ? ` simplePos="0" relativeHeight="0" behindDoc="0" locked="0" layoutInCell="1" allowOverlap="1">
<wp:simplePos x="0" y="0"/><wp:positionH relativeFrom="page"><wp:posOffset>0</wp:posOffset></wp:positionH>
<wp:positionV relativeFrom="page"><wp:posOffset>0</wp:posOffset></wp:positionV>` : '>';
  return `<w:p><w:pPr>${properties}</w:pPr><w:r><w:drawing>
<wp:${frame} distT="0" distB="0" distL="0" distR="0"${position}<wp:extent cx="${cx}" cy="${cy}"/>${fullPage ? '<wp:wrapNone/>' : ''}
<wp:docPr id="${imageId}" name="PDF figure ${imageId}"${desc}/>
<a:graphic><a:graphicData uri="${drawing}picture"><pic:pic>
<pic:nvPicPr><pic:cNvPr id="${imageId}" name="PDF figure"/><pic:cNvPicPr/></pic:nvPicPr>
<pic:blipFill><a:blip r:embed="rId${imageId}"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill>
<pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="${cx}" cy="${cy}"/></a:xfrm>
<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr>
</pic:pic></a:graphicData></a:graphic></wp:${frame}></w:drawing></w:r></w:p>`;
}

async function makeWord(name: string, pages: Page[], visual = false) {
  const archive = new JSZip();
  const content = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml';
  const relationships = (body: string) => `<Relationships xmlns="${pkg}relationships">${body}</Relationships>`;
  archive.file('[Content_Types].xml', `<Types xmlns="${pkg}content-types">
<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
<Default Extension="png" ContentType="image/png"/>
<Override PartName="/word/document.xml" ContentType="${content}"/></Types>`);
  archive.file('_rels/.rels', relationships(`<Relationship Id="rId1" Type="${office}officeDocument" Target="word/document.xml"/>`));
  const images: string[] = [];
  const breaks = '<w:p><w:r><w:br w:type="page"/></w:r></w:p>';
  let finalSection = '<w:sectPr/>';
  const blocks = pages.flatMap((page, index) => {
    const paragraphs = page.paragraphs.map(block => {
      if ('png' in block) {
        const id = images.length + 1;
        const name = `media/pdf-figure-${id}.png`;
        archive.file(`word/${name}`, block.png.arrayBuffer());
        images.push(`<Relationship Id="rId${id}" Type="${office}image" Target="${name}"/>`);
        if (visual) {
          // Word supports at most 22 inches per side. Fit oversized pages
          // proportionally and anchor the raster at the page origin.
          const scale = Math.min(20, 31680 / Math.max(page.width, page.height));
          const w = Math.round(page.width * scale), h = Math.round(page.height * scale);
          const orientation = w > h ? ' w:orient="landscape"' : '';
          const section = `<w:sectPr><w:type w:val="nextPage"/><w:pgSz w:w="${w}" w:h="${h}"${orientation}/><w:pgMar w:top="0" w:right="0" w:bottom="0" w:left="0" w:header="0" w:footer="0" w:gutter="0"/></w:sectPr>`;
          const last = index === pages.length - 1;
          if (last) finalSection = section;
          const spacing = '<w:spacing w:before="0" w:after="0" w:line="20" w:lineRule="exact"/>';
          return imageXml(id, block, w * 635, h * 635, spacing + (last ? '' : section), true);
        }
        return imageXml(id,block);
      }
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
    return index === 0 || visual ? paragraphs : [breaks, ...paragraphs];
  });
  if (images.length) archive.file('word/_rels/document.xml.rels', relationships(images.join('')));
  archive.file('word/document.xml', `<w:document xmlns:w="${office.replace('officeDocument/2006/relationships/', 'wordprocessingml/2006/main')}"
xmlns:r="${office.slice(0, -1)}" xmlns:wp="${drawing}wordprocessingDrawing" xmlns:a="${drawing}main" xmlns:pic="${drawing}picture">
<w:body>${blocks.join('')}${finalSection}</w:body></w:document>`);
  // These entries are synthesized from a PDF. Fix their ZIP timestamps,
  // including implicitly created directories, without touching any XML.
  const zipEpoch = new Date(Date.UTC(1980, 0, 1));
  archive.forEach((_, entry) => { entry.date = zipEpoch; });
  const data = await archive.generateAsync({ type: 'blob', mimeType: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document' });
  if (data.size > 20 * 1024 * 1024) throw new Error('Копия PDF превышает 20 МБ. Разделите PDF на части.');
  return new File([data], name.replace(/\.pdf$/i, '.docx'), { type: data.type });
}

export async function copyPdfPages(file: File, signal: AbortSignal, progress: (page: number, total: number) => void) {
  const { document: doc, close } = await openPdf(file, signal);
  const canvas = window.document.createElement('canvas');
  const pages: Page[] = [];
  let bytes = 0;
  try {
    if (doc.numPages > 60) throw new Error('Сейчас поддерживается до 60 страниц PDF. Разделите файл на части.');
    for (let number = 1; number <= doc.numPages; number++) {
      signal.throwIfAborted();
      const page = await doc.getPage(number);
      try {
        const { width, height } = page.getViewport({ scale: 1 });
        if (Math.min(width, height) * Math.min(20, 31680 / Math.max(width, height)) < 60) {
          throw new Error(`Страница ${number}: размеры страницы нельзя перенести в Word.`);
        }
        await drawPdf(page, canvas, 1600, signal);
        const png = await new Promise<Blob | null>(resolve => canvas.toBlob(resolve, 'image/png'));
        signal.throwIfAborted();
        if (!png) throw new Error(`Не удалось сохранить страницу ${number}.`);
        bytes += png.size;
        if (bytes > 20 * 1024 * 1024) throw new Error('Копия PDF превышает 20 МБ. Разделите PDF на части.');
        pages.push({ width, height, paragraphs: [{ width, height, x: 0, y: 0, png,
          description: `Страница ${number} исходного PDF` }] });
        progress(number, doc.numPages);
      } finally {
        page.cleanup();
      }
    }
    const output = await makeWord(file.name.replace(/\.pdf$/i, '_копия-страниц.pdf'), pages, true);
    signal.throwIfAborted();
    return output;
  } finally {
    canvas.width = canvas.height = 0;
    await close();
  }
}

export async function importPdf(file: File, signal: AbortSignal, progress: (page: number, total: number) => void, preservePages = false) {
  const { document: doc, close } = await openPdf(file, signal);
  const pages: Page[] = [];
  let images = 0;
  let imageBytesLeft = 20 * 1024 * 1024;
  let tables = 0;
  let keptContents = false;
  let firstPageProjectionMismatch=false;
  try {
    if (doc.numPages > 60) throw new Error('Сейчас поддерживается до 60 страниц PDF. Разделите файл на части.');
    // The catalog can contain files even when every page has zero annotations.
    // The browser writer does not copy them. Read metadata, not their payloads.
    if ((await doc.getAttachments())?.size) {
      throw new PdfEditUnsupported('В PDF есть вложенные файлы. Демо не перенесёт их в редактируемый Word. Сохраните исходный PDF.');
    }
    for (let number = 1; number <= doc.numPages; number++) {
      signal.throwIfAborted();
      const page = await doc.getPage(number);
      const viewport = page.getViewport({ scale: 1 });
      const { items, styles } = await page.getTextContent();
      // A missing glyph can be a sign or index, not disposable whitespace.
      // Abort before filtering items or writing XML; never guess its value.
      if (items.some(t => 'str' in t && /[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\ud800-\udfff\ufffd-\uffff]/u.test(t.str))) {
        throw new PdfEditUnsupported(`Страница ${number}: не удалось распознать символ для редактирования.`);
      }
      const raw=items.filter((item): item is TextItem => 'str' in item && !!item.str.trim());
      // Geometry and a match with the physical page index do not prove this
      // is a footer: a page-end control number can look identical. Preserve
      // untagged source text instead of risking silent data loss.
      const lines = linesFrom(raw, styles, viewport.width);
      const operators = await page.getOperatorList();
      const ops = operators.fnArray;
      const string = lines.map(line => line.value).join(' ');
      const contents = lines.slice(0, 4).some(line => /^Содерж[ае]ние\s*$/i.test(line.value))
        && lines.filter(line => /[.·]{3,}|…/.test(line.value)).length >= 2;
      keptContents ||= contents;
      const reject=()=>new PdfEditUnsupported(`Страница ${number}: сложная структура PDF. Не удалось подтвердить перенос всех элементов в редактируемый Word.`);
      // A URI link can have no drawing operator at all. The browser writer
      // does not preserve PDF actions or annotations; never silently strip them.
      if (lines.some(line=>line.overprint)) throw reject();
      const pageClips = new Set<number>();
      const writer=writerClip(operators);
      let vector:VectorProof|null=null;
      if (!preservePages && !writer && !ops.some(op=>imageOps.has(op))
          && ops.some(op=>op===OPS.constructPath)) {
        try {vector=await proveVector(page,operators,raw,signal);}
        catch {signal.throwIfAborted();throw reject();}
      }
      // Only omit paths with individually verified Figure ownership, geometry,
      // opaque paint and no text collision. The existing guard is otherwise unchanged.
      const visibleOperators=vector ? {
        ...operators,
        fnArray:ops.filter((_,i)=>!vector!.checkedPaint.has(i)),
        argsArray:operators.argsArray.filter((_,i)=>!vector!.checkedPaint.has(i)),
      } : operators;
      if (unsafeTextLayer(visibleOperators,raw,page.view,pageClips,writer) || (await page.getAnnotations()).length) {
        throw new PdfEditUnsupported(`Страница ${number}: сложная структура PDF. Возможны перекрытия текста, слои, ссылки или аннотации, которые нельзя безопасно перенести в редактируемый Word.`);
      }
      if(preservePages || page.rotate!==0 || !/\p{L}{2}/u.test(string) || /[\ufffd\ue000-\uf8ff∫∑∆√]/u.test(string) || raw.some(t=>Math.abs(t.transform[1])>0.1||Math.abs(t.transform[2])>0.1))throw reject();
      const offsetError = new PdfEditUnsupported(`Страница ${number}: сложная структура PDF. Нельзя надёжно перенести верхний или нижний индекс. Выберите исходный DOCX.`);
      const checkRuns = (runs: TextItem[]) => { if (hasOffsetRun(runs)) throw offsetError; };
      if (vector) {
        try {
          if (pageClips.size) throw reject();
          const figure=await renderVector(page,vector.box,signal,imageBytesLeft);
          const blocks:(Paragraph|FigureBlock)[]=[];
          for (const group of vector.groups) {
            if (group.role==='Figure') {blocks.push(figure);continue;}
            checkRuns(group.runs);
            const rows=linesFrom(group.runs,styles,viewport.width);
            if (rows.length!==1 || rows[0].overprint || rows[0].columnGap) throw reject();
            blocks.push(...paragraphsFrom(rows));
          }
          images++;
          imageBytesLeft-=figure.png.size;
          pages.push({paragraphs:blocks,width:viewport.width,height:viewport.height});
        } catch {signal.throwIfAborted();throw reject();}
        page.cleanup();
        progress(number,doc.numPages);
        continue;
      }
      const withImages = ops.some(op => imageOps.has(op));
      const withPaths = ops.some((op,i) => op === OPS.constructPath && !pageClips.has(i));
      // Grid pages are checked cell by cell below: two nearby values on
      // opposite sides of a ruled border are not a base and an index.
      if ((withImages && !writer?.grid) || !withPaths) checkRuns(raw);
      if (withImages && !writer?.grid) {
        try {
          if (lines.some(line => line.columnGap) || hasStaggeredColumns(lines, viewport.width)) throw reject();
          if (writer && pageClips.size!==2) throw reject();
          const figures = await isolatedFigures(page, operators, raw, signal, imageBytesLeft, writer);
          if (writer && (figures.length!==1 || !await taggedImageOrder(page,raw,figures[0],writer.mcid))) throw reject();
          const blocks: (Paragraph | FigureBlock)[] = [];
          let next = 0;
          for (const line of lines) {
            while (next < figures.length && figures[next].y > line.y) blocks.push(figures[next++]);
            // Without a paragraph boundary in the PDF, keep each physical line
            // separate so a caption cannot absorb values from adjacent prose.
            blocks.push(...paragraphsFrom([line]));
          }
          blocks.push(...figures.slice(next));
          imageBytesLeft -= figures.reduce((total, f) => total + f.png.size, 0);
          images += figures.length;
          pages.push({paragraphs:blocks,width:viewport.width,height:viewport.height});
        } catch {signal.throwIfAborted(); throw reject();}
      } else if(withPaths) {
        const canvas=window.document.createElement('canvas');
        try {
          let mixed:{figure:FigureBlock; section:WriterSection}|undefined;
          if (writer?.grid) {
            if (pageClips.size!==2) throw reject();
            const images=await isolatedFigures(page, operators, raw, signal, imageBytesLeft, writer);
            if (images.length!==1 || images[0].y+images[0].height+3>=writer.grid.ys.at(-1)!) throw reject();
            mixed={figure:images[0],section:writer};
          }
          const tagged = pageClips.size ? await taggedSimpleBlocks(page,raw,viewport.width,true,mixed) : null;
          if (mixed && !tagged) throw reject();
          const size = Math.max(viewport.width,viewport.height);
          await drawPdf(page,canvas,tagged ? Math.min(2600,size*3) : Math.min(1800,size*2),signal);
          const ctx=canvas.getContext('2d');if(!ctx)throw reject();
          const scale=canvas.width/viewport.width, raster=ctx.getImageData(0,0,canvas.width,canvas.height);
          const boxes:TextBox[]=raw.map((t,id)=>({
            id, text:t.str, baselinePt:viewport.height-t.transform[5],
            x0:t.transform[4]*scale, x1:(t.transform[4]+t.width)*scale,
            y0:(viewport.height-t.transform[5]-t.height)*scale, y1:(viewport.height-t.transform[5]+t.height*.24)*scale,
          }));
          const grids=detectGrids(raster.data,canvas.width,canvas.height,scale);
          if(!grids.length)throw reject();
          if (mixed) {
            const bars=mixed.section.grid!, grid=grids[0];
            if(grids.length!==1 || bars.xs.length!==grid.xs.length || bars.ys.length!==grid.ys.length
                || bars.xs.some((v,i)=>Math.abs(v-grid.xs[i]/scale)>1)
                || bars.ys.some((v,i)=>Math.abs(viewport.height-v-grid.ys[i]/scale)>1)) throw reject();
          }
          // Writer's full em square for the first paragraph after a table
          // can overlap the last rule even though the glyphs are below it.
          // Only refine that one tagged, single-run paragraph. Never loosen
          // any cell assignment, or exempt a path from the ink checks.
          if (tagged && !mixed && grids.length===1 && pageClips.size===1) {
            const next=tagged[tagged.findIndex(t=>'rows' in t)+1], grid=grids[0];
            const id=next && 'paragraph' in next ? next.singleRun : undefined;
            const box=id===undefined ? undefined : boxes[id];
            if (box && box.y0<grid.y1 && grid.y1-box.y0<=.75*scale && box.x0>grid.x0 && box.x1<grid.x1) {
              const bars=standaloneWriterGrid(operators);
              const run=raw[box.id], face=styles[run.fontName];
              if (bars && bars.xs.length===grid.xs.length && bars.ys.length===grid.ys.length
                  && bars.xs.every((v,i)=>Math.abs(v-grid.xs[i]/scale)<=.5)
                  && bars.ys.every((v,i)=>Math.abs(viewport.height-v-grid.ys[i]/scale)<=.5)
                  && face && !face.vertical && face.ascent>=.8 && face.ascent<=1 &&
                  face.descent<=-.1 && face.descent>=-.4 && run.transform[1]===0 && run.transform[2]===0) {
                const top=(box.baselinePt-face.ascent*run.height)*scale;
                const y=Math.ceil(grid.y1+1.5);
                // Two fully blank rows on the actual PDF canvas must separate
                // the entire bottom rule from this paragraph's visible ink.
                let blank=top>grid.y1+.5*scale && y+2<box.baselinePt*scale && y+2<canvas.height;
                for(let row=y; blank && row<y+2; row++)for(let x=Math.floor(grid.x0); x<=grid.x1; x++){
                  const j=4*(row*canvas.width+x), d=raster.data;
                  if (d[j]!==255 || d[j+1]!==255 || d[j+2]!==255 || d[j+3]!==255) { blank=false;break; }
                }
                if (blank) box.y0=top;
              }
            }
          }
          const used=new Set<number>();const ordered:{y:number;x:number;block:TableBlock}[]=[];
          for(const g of grids){
            const recovered=assignGrid(g,boxes,cell=>checkRuns(cell.map(b=>raw[b.id])));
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
          if (mixed) {
            // Exclude only the already verified physical RGB placement, not
            // an inferred figure band or an area that could include cells.
            const f=mixed.figure;
            const x0=Math.floor(f.x*scale), x1=Math.min(canvas.width,Math.ceil((f.x+f.width)*scale));
            const y0=Math.floor((viewport.height-f.y-f.height)*scale);
            const y1=Math.min(canvas.height,Math.ceil((viewport.height-f.y)*scale));
            if (y0<=grids[0].y1+2*scale) throw reject();
            for(let y=y0;y<y1;y++) covered.fill(1,y*canvas.width+x0,y*canvas.width+x1);
          }
          let unknown=0;for(let i=0;i<covered.length;i++){if(covered[i])continue;const j=i*4,d=raster.data;if(d[j+3]>100&&Math.min(d[j],d[j+1],d[j+2])<125&&(d[j]+d[j+1]+d[j+2])/3<185&&++unknown>Math.max(20,scale*scale*12))throw reject();}
          // Re-extract only text not already represented by editable table cells.
          const outside = raw.filter((_,id)=>!used.has(id));
          checkRuns(outside);
          const remaining=linesFrom(outside,styles,viewport.width);
          if ((!contents && remaining.some(line => line.columnGap)) || hasStaggeredColumns(remaining, viewport.width)) throw reject();
          if (tagged) {
            const expected = tagged.find(t=>'rows' in t);
            if (import.meta.env.VITE_ENABLE_PDF_DEMO==='1' && number===1 && !mixed && doc.numPages>1 && doc.numPages<=8 && grids.length===1 && ordered.length===1
                && expected && 'rows' in expected && expected.rows.length>ordered[0].block.rows.length) {
              // Candidate only; a per-leaf PDF.js projection can contain
              // empty placeholders for a single genuinely global table.
              firstPageProjectionMismatch=true;
            }
            if (!expected || !('rows' in expected) || grids.length !== 1 ||
                JSON.stringify(ordered[0].block.rows) !== JSON.stringify(expected.rows)) throw reject();
            const before = tagged.indexOf(expected);
            const grid = grids[0];
            if (tagged.some((t,i) => 'paragraph' in t && (i < before
                ? (viewport.height-t.y)*scale >= grid.y0 : (viewport.height-t.y)*scale <= grid.y1))) throw reject();
            const blocks:(Paragraph|TableBlock|FigureBlock)[]=tagged.map(t=>'rows' in t?ordered[0].block:t.paragraph);
            if (mixed) {
              if (tagged.some((t,i)=>i>before && 'paragraph' in t && t.y>=mixed.figure.y)) throw reject();
              blocks.splice(before+1,0,mixed.figure);
              imageBytesLeft-=mixed.figure.png.size;
              images++;
            }
            pages.push({paragraphs:blocks,width:viewport.width,height:viewport.height});
            tables++;
            page.cleanup();
            progress(number, doc.numPages);
            continue;
          }
          const blocks:(Paragraph|TableBlock)[]=[];let pending:Line[]=[];let next=0;
          const flush=()=>{blocks.push(...paragraphsFrom(pending));pending=[];};
          for(const line of remaining){while(next<ordered.length&&ordered[next].y<viewport.height-line.y){flush();blocks.push(ordered[next++].block);}pending.push(line);}
          flush();while(next<ordered.length)blocks.push(ordered[next++].block);
          pages.push({paragraphs:blocks,width:viewport.width,height:viewport.height});tables+=grids.length;
        } catch(e) {signal.throwIfAborted();if(e===offsetError)throw e;throw reject();} finally {canvas.width=canvas.height=0;}
      } else {
        if ((!contents && lines.some(line => line.columnGap)) || hasStaggeredColumns(lines, viewport.width)) throw reject();
        const tagged = pageClips.size ? await taggedSimpleBlocks(page,raw,viewport.width,false) : null;
        pages.push({paragraphs:tagged?.flatMap(t=>'paragraph' in t?[t.paragraph]:[]) ?? paragraphsFrom(lines),width:viewport.width,height:viewport.height});
      }
      page.cleanup();
      progress(number, doc.numPages);
    }
    return { file: await makeWord(file.name, pages), pages: pages.length, images, tables, keptContents };
  } catch (original) {
    if (import.meta.env.VITE_ENABLE_PDF_DEMO==='1' && firstPageProjectionMismatch && !preservePages && file.size<=512*1024) {
      signal.throwIfAborted();
      try {
        const {proveLongWriterTable}=await import('./long-writer-table');
        const p=await proveLongWriterTable(doc,signal,progress);
        const para=(label:string):Paragraph=>({label,heading:0,centered:false,bold:false});
        const logical:Page={paragraphs:[...p.before.map(para),{rows:p.rows},...p.after.map(para)],width:p.width,height:p.height};
        return {file:await makeWord(file.name,[logical]),pages:doc.numPages,images:0,tables:1,keptContents:false};
      } catch (proofError) {
        // No partial document and no weaker retry on ambiguous input.
        signal.throwIfAborted();
        if(import.meta.env.VITE_FKGOST_WRITER_QA==='1')console.warn('WRITER_MULTI_HOLD',String(proofError));
      }
    }
    throw original;
  } finally {
    await close();
  }
}
