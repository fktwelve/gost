/** Extract isolated embedded RGB images, not rendered page screenshots.
 * Only accept a one-column stack with every source pixel visible. Unsupported
 * commands (including unverified clipping, masks, forms and paths) abort the page. */
import { ImageKind, OPS } from 'pdfjs-dist/legacy/build/pdf.mjs';
import type { PDFOperatorList, PDFPageProxy, TextItem } from 'pdfjs-dist/types/src/display/api';

type Matrix = { x: number; y: number; width: number; height: number };
type Placement = Matrix & { id: string; px: number; py: number };
type Pixels = { width: number; height: number; kind: number; data: Uint8Array | Uint8ClampedArray };
export type FigureBlock = Matrix & { png: Blob; description?: string };

const ordinary = new Set<number>([
  OPS.dependency, OPS.setRenderingIntent, OPS.beginText, OPS.endText, OPS.setCharSpacing,
  OPS.setWordSpacing, OPS.setHScale, OPS.setLeading, OPS.setFont, OPS.moveText,
  OPS.setLeadingMoveText, OPS.setTextMatrix, OPS.nextLine, OPS.showText, OPS.showSpacedText,
  OPS.nextLineShowText, OPS.nextLineSetSpacingShowText, OPS.setFillRGBColor, OPS.setStrokeRGBColor,
]);

function unsupported(): never { throw new Error('Unverified image geometry'); }

type WriterGrid = { first:number; last:number; xs:number[]; ys:number[] };

/** A single Writer table before a separate figure. Accept only the complete
 * black, untransformed ruled grid. The raster and the cell tags must agree
 * with the same lines; a vector chart or an extra stroke is not a table.
 */
function writerGrid(f: number[], a: PDFOperatorList['argsArray'], clip: number): WriterGrid | undefined {
  const last=clip-4;
  if (f[last]!==OPS.endMarkedContent) return;
  const first=f.lastIndexOf(OPS.beginMarkedContent,last);
  if (first<=5 || a[first]?.[0]?.name!=='Artifact'
      || f[first+1]!==OPS.setStrokeRGBColor || a[first+1]?.[0]!=='#000000') return;
  const commands=[OPS.save, OPS.setLineWidth, OPS.setLineCap, OPS.setLineJoin, OPS.constructPath, OPS.restore];
  const count=(last-first-2)/commands.length;
  if (!Number.isInteger(count) || count<6 || count>232) return;
  const hs:number[][]=[], vs:number[][]=[];
  for(let n=first+2;n<last;n+=commands.length) {
    if (!commands.every((op,j)=>f[n+j]===op) || a[n+1]?.[0]!==.5
        || a[n+2]?.[0]!==0 || a[n+3]?.[0]!==1) return;
    const [style,packed]=a[n+4];
    if (style!==OPS.stroke || !Array.isArray(packed) || packed.length!==1
        || !(packed[0] instanceof Float32Array) || packed[0].length!==6) return;
    const [m,x0,y0,l,x1,y1]=packed[0];
    if (m!==0 || l!==1 || ![x0,y0,x1,y1].every(Number.isFinite)) return;
    if (x0===x1 && y0>y1) vs.push([x0,y0,y1]);
    else if (y0===y1 && x0<x1) hs.push([y0,x0,x1]);
    else return;
  }
  const xs=vs.map(v=>v[0]), ys=hs.map(h=>h[0]);
  if(xs.length<3 || xs.length>31 || ys.length<3 || ys.length>201
      || xs.some((x,i)=>i>0 && x-xs[i-1]<8) || ys.some((y,i)=>i>0 && ys[i-1]-y<5)
      || hs.some(([,l,r])=>Math.abs(l-xs[0])>.26 || Math.abs(r-xs.at(-1)!)>.26)
      || vs.some(([,t,b])=>Math.abs(t-ys[0])>.26 || Math.abs(b-ys.at(-1)!)>.26)) return;
  return {first,last,xs,ys};
}

/** Standalone Writer table. Prove the same line geometry used for a
 * table + figure, without allowing other paint, images or transforms. */
export function standaloneWriterGrid({fnArray:f,argsArray:a}: PDFOperatorList) {
  if (f[0]!==OPS.setLineWidth || f[1]!==OPS.beginMarkedContent || a[1]?.[0]?.name!=='Artifact'
      || f[2]!==OPS.save || f[3]!==OPS.eoClip || f[4]!==OPS.constructPath
      || f[5]!==OPS.endMarkedContent || f.at(-1)!==OPS.restore) return;
  const first=f.indexOf(OPS.beginMarkedContent,6), end=f.indexOf(OPS.endMarkedContent,first);
  if (first<6 || end<first) return;
  const grid=writerGrid(f,a,end+4);
  if (!grid || grid.first!==first) return;
  for (let i=6; i<f.length; i++) {
    if (i>=grid.first && i<=grid.last) continue;
    if (f[i]===OPS.beginMarkedContentProps && a[i]?.[0]==='Standard') continue;
    if (f[i]===OPS.save || f[i]===OPS.restore || f[i]===OPS.endMarkedContent || ordinary.has(f[i])) continue;
    return;
  }
  return grid;
}

export type WriterSection = { start:number; clip:number; resume:number; mcid:number; grid?:WriterGrid; whiteInsetClip?:readonly number[] };

/** Recognize only the fully scoped Writer sequence; the second page clip
 * cannot be skipped on ordinary pages. Its shape is checked by the caller.
 */
export function writerSection({fnArray:f,argsArray:a}: PDFOperatorList): WriterSection | undefined {
  const clip = f.indexOf(OPS.paintImageXObject) - 5;
  const start = f.indexOf(OPS.eoClip), resume = clip + 11;
  const sequence = [
    OPS.beginMarkedContentProps, OPS.restore, OPS.save, OPS.eoClip, OPS.constructPath, OPS.save, OPS.transform,
    OPS.dependency, OPS.paintImageXObject, OPS.restore, OPS.endMarkedContent, OPS.beginMarkedContentProps,
    OPS.restore, OPS.save, OPS.eoClip, OPS.constructPath,
  ];
  if (start !== 3 || clip <= start+5 || f[0] !== OPS.setLineWidth || f[1] !== OPS.beginMarkedContent
      || a[1]?.[0]?.name !== 'Artifact' || f[2] !== OPS.save || f[4] !== OPS.constructPath
      || f[5] !== OPS.endMarkedContent || f.at(-1) !== OPS.restore
      || !sequence.every((op,j) => f[clip-3+j] === op)
      || a[clip-3]?.[0] !== 'Figure' || a[clip+8]?.[0] !== 'Standard'
      || f.filter(op=>op===OPS.paintImageXObject).length !== 1
      || f.filter(op=>op===OPS.transform).length !== 1
      || f.filter(op=>op===OPS.eoClip || op===OPS.clip).length !== 3) return;
  const paths=f.filter(op=>op===OPS.constructPath).length;
  const grid=paths>3 ? writerGrid(f,a,clip) : undefined;
  if (paths!==3+(grid ? grid.xs.length+grid.ys.length : 0)) return;
  const mcid = a[clip-3][1];
  if (!Number.isSafeInteger(mcid) || mcid < 0) return;
  return {start,clip,resume,mcid,grid};
}

/** Fit one image precisely to the canvas. PDF.js paints the entire real
 * page, with clipping, compositing and masks still active, not an XObject
 * detached from the page. A differing channel is a refusal, not tolerance.
 */
async function visibleWriterPixels(page: PDFPageProxy, p: Placement, source: Pixels, signal: AbortSignal,
                                   whiteInsetClip?:readonly number[]) {
  const {px,py,x,y,width,height}=p;
  if (source.kind !== ImageKind.RGB_24BPP || px < 8 || py < 8 || px*py > 1_800_000
      || Math.max(px,py) > 4096 || source.width !== px || source.height !== py
      || source.data?.length !== px*py*3 || Math.abs(width*py/px-height) > .01) unsupported();
  if (whiteInsetClip) {
    // At least the complete two-pixel perimeter is opaque source white.
    // Model pixel areas, not sample centres, so the first coloured pixel is
    // at least one full source pixel inside the active rectangular clip.
    const [l,b,r,t]=whiteInsetClip, dx=width/px, dy=height/py;
    if (l > x+dx || b > y+dy || r < x+width-dx || t < y+height-dy) unsupported();
    let ink=false;
    for (let j=0; j<py; j++) for (let i=0; i<px; i++) {
      const k=(j*px+i)*3;
      if (source.data[k]===255 && source.data[k+1]===255 && source.data[k+2]===255) continue;
      if (j<2 || j>=py-2 || i<2 || i>=px-2) unsupported();
      ink=true;
    }
    if (!ink) unsupported();
  }
  const canvas=document.createElement('canvas');
  canvas.width=px;canvas.height=py;
  try {
    const sx=px/width, sy=py/height;
    const job=page.render({canvas,viewport:page.getViewport({scale:1}),intent:'print',background:'#ffffff',
      transform:[sx,0,0,sy,-x*sx,-(page.view[3]-y-height)*sy]});
    const stop=()=>job.cancel();
    signal.addEventListener('abort',stop,{once:true});
    try { await job.promise; } finally { signal.removeEventListener('abort',stop); }
    signal.throwIfAborted();
    const data=canvas.getContext('2d')?.getImageData(0,0,px,py).data;
    if (!data) unsupported();
    for(let i=0;i<px*py;i++){
      const edge=i<px || i>=px*(py-1) || i%px===0 || i%px===px-1;
      if(data[4*i+3]!==255) unsupported();
      for(let j=0;j<3;j++){
        const channel=data[4*i+j];
        if(channel!==source.data[3*i+j] || (edge && channel!==255)) unsupported();
      }
    }
    return {width:px,height:py,kind:ImageKind.RGBA_32BPP,data};
  } finally { canvas.width=canvas.height=0; }
}

function placements(ops: PDFOperatorList, pageWidth: number, pageHeight: number, items: TextItem[], writer?: WriterSection) {
  let m: Matrix = { x: 0, y: 0, width: 1, height: 1 };
  const stack: Matrix[] = [];
  const found: Placement[] = [];
  for (const [i, op] of ops.fnArray.entries()) {
    const a = ops.argsArray[i];
    if (ordinary.has(op)) continue;
    if (writer?.grid && i>=writer.grid.first && i<=writer.grid.last) continue;
    if (writer && (i===0 || i===1 || op===OPS.endMarkedContent ||
        (op===OPS.beginMarkedContentProps && (a[0]==='Standard' || (i===writer.clip-3 && a[0]==='Figure')))
        || [writer.start,writer.clip,writer.resume].some(n=>i===n || i===n+1))) continue;
    if (op === OPS.save) stack.push(m);
    else if (op === OPS.restore) m = stack.pop() ?? unsupported();
    else if (op === OPS.transform) {
      // The image operator maps a unit square by the current PDF matrix.
      // Only compositions of positive, axis-aligned scales and shifts qualify.
      const [sx, b, c, sy, dx, dy] = a;
      if (b !== 0 || c !== 0 || sx <= 0 || sy <= 0 || !a.every(Number.isFinite)) unsupported();
      m = { x: m.x + m.width * dx, y: m.y + m.height * dy, width: m.width * sx, height: m.height * sy };
    } else if (op === OPS.setGState) {
      // PDF.js can explicitly turn off soft masking around an ordinary image.
      if (a.length !== 1 || !a[0].every(([key, value]: [string, unknown]) =>
        (key === 'SMask' && value === false) || (key === 'BM' && value === 'source-over')
          || ((key === 'ca' || key === 'CA') && value === 1))) unsupported();
    } else if (op === OPS.paintImageXObject) {
      const [id, px, py] = a;
      const {x, y, width, height} = m;
      if (typeof id !== 'string' || !Number.isInteger(px) || !Number.isInteger(py)
          || px < 1 || py < 1 || px > 8192 || py > 8192 || px * py > 8_000_000
          || !Object.values(m).every(Number.isFinite) || width < 10 || height < 10
          || x < 0 || y < 0 || x + width > pageWidth || y + height > pageHeight
          || height > pageHeight * .5 || found.length >= 12) unsupported();
      // No overlap, even at the side of a figure: we cannot certify its reading order.
      if (items.some(t => {
        const baseline = t.transform[5];
        return baseline - .4 * t.height < y + height + 1 && baseline + 1.2 * t.height > y - 1;
      })) unsupported();
      found.push({...m, id, px, py});
    } else unsupported();
  }
  found.sort((a,b) => b.y - a.y);
  if (!found.length || stack.length || found.some((r,i) => i && r.y + r.height + 1 >= found[i-1].y)
      || found.reduce((n,r) => n + r.width*r.height, 0) > .55 * pageWidth * pageHeight) unsupported();
  return found;
}

function readPixels(page: PDFPageProxy, id: string, signal: AbortSignal) {
  const objs = id.startsWith('g_') ? page.commonObjs : page.objs;
  signal.throwIfAborted();
  return new Promise<Pixels>((resolve, reject) => {
    const stop = () => reject(new Error('Image unavailable'));
    const timer = setTimeout(() => abort(), 12_000);
    const cleanup = () => { clearTimeout(timer); signal.removeEventListener('abort', abort); };
    const abort = () => { cleanup(); stop(); };
    signal.addEventListener('abort', abort, {once:true});
    objs.get(id, (pixels: Pixels) => { cleanup(); resolve(pixels); }, abort);
  });
}

async function encode(source: Pixels, {px,py}: Placement) {
  const {data, kind, width, height} = source;
  const channels = kind === ImageKind.RGB_24BPP ? 3 : kind === ImageKind.RGBA_32BPP ? 4 : 0;
  if (!channels || width !== px || height !== py || data?.length !== width * height * channels) unsupported();
  const canvas = document.createElement('canvas');
  canvas.width = width; canvas.height = height;
  try {
    const ctx = canvas.getContext('2d');
    if (!ctx) unsupported();
    const image = ctx.createImageData(width, height);
    for (let i=0, j=0; i<data.length; i+=channels,j+=4) {
      if (channels === 4 && data[i+3] !== 255) unsupported();
      image.data[j] = data[i]; image.data[j+1] = data[i+1]; image.data[j+2] = data[i+2]; image.data[j+3] = 255;
    }
    ctx.putImageData(image, 0, 0);
    const png = await new Promise<Blob | null>(resolve => canvas.toBlob(resolve, 'image/png'));
    if (!png || png.type !== 'image/png' || !png.size) unsupported();
    return png;
  } finally { canvas.width = canvas.height = 0; }
}

export async function isolatedFigures(page: PDFPageProxy, ops: PDFOperatorList, items: TextItem[],
                                      signal: AbortSignal, bytesLeft: number, writer?: WriterSection): Promise<FigureBlock[]> {
  const [left,bottom,w,h] = page.view;
  if (page.rotate !== 0 || page.userUnit !== 1 || left !== 0 || bottom !== 0
      || (await page.getAnnotations()).length || items.some(t =>
        t.dir !== 'ltr' || t.height <= 0 || t.transform[0] <= 0 || t.transform[3] <= 0
        || t.transform[1] !== 0 || t.transform[2] !== 0)) unsupported();
  const figures: FigureBlock[] = [];
  for (const p of placements(ops, w, h, items, writer)) {
    const pixels = await readPixels(page, p.id, signal);
    signal.throwIfAborted();
    const png = await encode(writer ? await visibleWriterPixels(page,p,pixels,signal,writer.whiteInsetClip) : pixels,p);
    signal.throwIfAborted();
    bytesLeft -= png.size;
    if (bytesLeft < 0) unsupported();
    figures.push({x:p.x, y:p.y, width:p.width, height:p.height, png});
  }
  return figures;
}
