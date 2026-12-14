
/** Limited digital PDF Figure path. It does not infer a figure or recover editable chart data. */
import { OPS } from 'pdfjs-dist/legacy/build/pdf.mjs';
import type { PDFOperatorList, PDFPageProxy, StructTreeNode, TextItem } from 'pdfjs-dist/types/src/display/api';

type Box = [number, number, number, number];
type Group = { role: 'P' | 'Caption' | 'Figure'; id: string; mcid: number; runs: TextItem[] };
export type VectorProof = { box: Box; groups: Group[]; checkedPaint: Set<number> };
const allowed = new Set<number>([
  OPS.dependency, OPS.beginText, OPS.endText, OPS.setFont, OPS.setLeading, OPS.setTextMatrix,
  OPS.showText, OPS.nextLine, OPS.setFillRGBColor, OPS.setStrokeRGBColor,
]);
const paintKinds = new Set<number>([OPS.stroke, OPS.fill, OPS.eoFill, OPS.fillStroke, OPS.eoFillStroke]);
const scale = 300 / 72;
const fail = (): never => { throw new Error('Unverified tagged vector figure'); };

function bounds(values: unknown): Box {
  if (!Array.isArray(values) && !ArrayBuffer.isView(values)) return fail();
  const a = Array.from(values as ArrayLike<number>);
  if (a.length !== 4 || !a.every(Number.isFinite) || a[2] < a[0] || a[3] < a[1]) return fail();
  return a as Box;
}

function inside(a: Box, b: Box, pad = 0) {
  return a[0] >= b[0]+pad && a[1] >= b[1]+pad && a[2] <= b[2]-pad && a[3] <= b[3]-pad;
}
function crosses(a: Box, b: Box) {
  return a[0] < b[2] && b[0] < a[2] && a[1] < b[3] && b[1] < a[3];
}
function inkBox(t: TextItem): Box {
  const [h1,b,c,h2,x,y] = t.transform;
  if (t.dir !== 'ltr' || b || c || ![h1,h2,x,y,t.width,t.height].every(Number.isFinite)
      || Math.min(h1,h2,t.width,t.height) <= 0 || t.height > 40) return fail();
  return [x - .1*t.height, y - .27*t.height, x+t.width+.1*t.height, y+.87*t.height];
}
function matches(a: TextItem, b?: TextItem) {
  return b && a.str===b.str && a.width===b.width && a.height===b.height && a.fontName===b.fontName
    && a.transform.length===b.transform.length && a.transform.every((v,i)=>v===b.transform[i]);
}
function treeGroup(n: StructTreeNode): Group {
  const role = n.role;
  if (role!=='P' && role!=='Caption' && role!=='Figure') return fail();
  const leaf=n.children[0];
  if (n.children.length!==1 || !leaf || !('type' in leaf) || leaf.type!=='content') return fail();
  const id=leaf.id, m=id.match(/^p[^_]+_mc(\d{1,3})$/);
  if (!m) return fail();
  return {role,id,mcid:Number(m[1]),runs:[]};
}

/** Three to twelve single-line author blocks and one directly owned Figure.
 * Every painted path must be inside the Figure MCID and its declared box.
 * This deliberately does not handle images, forms, masks, transforms or clips. */
export async function proveVector(
  page: PDFPageProxy, list: PDFOperatorList, raw: TextItem[], signal: AbortSignal,
): Promise<VectorProof | null> {
  const tree=await page.getStructTree();
  signal.throwIfAborted();
  const doc=tree?.children[0];
  if (!tree || tree.children.length!==1 || !doc || !('role' in doc) || doc.role!=='Document'
    || !doc.children.some(n=>'role' in n && n.role==='Figure')) return null;
  const vh=page.view;
  if (page.rotate || page.userUnit!==1 || vh.length!==4 || vh[0]!==0 || vh[1]!==0
      || list.fnArray.length>1400 || raw.length>160 || doc.children.length<3 || doc.children.length>12) return fail();
  const nodes=doc.children.map(n=>'role' in n?n:fail());
  const groups=nodes.map(treeGroup), allF=nodes.filter(n=>n.role==='Figure');
  if (allF.length!==1 || groups[0].role!=='P' || groups.at(-1)?.role==='Figure'
      || new Set(groups.map(g=>g.mcid)).size!==groups.length) return fail();
  const f=groups.find(g=>g.role==='Figure')!;
  // The next actual node is the human-readable caption, not a guessed figure label.
  if (groups[groups.indexOf(f)+1]?.role!=='Caption') return fail();
  const box=bounds('bbox' in allF[0] ? allF[0].bbox : undefined);
  const [x0,y0,x1,y1]=box, w=x1-x0, h=y1-y0;
  if (!inside(box,[0,0,vh[2],vh[3]],8) || w<36 || h<36 || w*h>vh[2]*vh[3]*.35) return fail();

  const checkedPaint=new Set<number>();
  const ink: {b:Box;index:number}[]=[];
  let group:Group|undefined, k=0, join=0, cap=0, lw=1, fill='#000000', stroke='#000000';
  for (const [i,op] of list.fnArray.entries()) {
    const a=list.argsArray[i];
    if (op===OPS.beginMarkedContentProps) {
      const next=groups[k++];
      if (group || !next || a[0]!==next.role || a[1]!==next.mcid) return fail();
      group=next;
    } else if (op===OPS.endMarkedContent) {
      if (!group) return fail();
      group=undefined;
    } else if (op===OPS.transform) {
      if (i!==0 || Array.from(a).join(',')!=='1,0,0,1,0,0') return fail();
    } else if (op===OPS.setLineJoin) join=a[0];
    else if (op===OPS.setLineCap) cap=a[0];
    else if (op===OPS.setLineWidth) {
      lw=a[0];
      if (!Number.isFinite(lw) || lw<=0 || lw>3) return fail();
    } else if (op===OPS.setFillRGBColor || op===OPS.setStrokeRGBColor) {
      if (typeof a[0] !== 'string' || !/^#[\da-f]{6}$/i.test(a[0])) return fail();
      if (op===OPS.setFillRGBColor) fill=a[0].toLowerCase();else stroke=a[0].toLowerCase();
    } else if (op===OPS.constructPath) {
      if (group!==f) return fail();
      if (a[0]===OPS.endPath) continue;
      if (!paintKinds.has(a[0]) || join!==1 || cap!==1 || ink.length>=96) return fail();
      const b=bounds(a[2]);
      if (!inside(b,box,lw/2+1) || stroke==='#ffffff') return fail();
      // Filled paths are limited to compact non-white markers, never an overpaint surface.
      if (a[0]!==OPS.stroke && (fill==='#ffffff' || fill!==stroke || b[2]-b[0]>12 || b[3]-b[1]>12)) return fail();
      ink.push({b:[b[0]-lw/2,b[1]-lw/2,b[2]+lw/2,b[3]+lw/2],index:i});
      checkedPaint.add(i);
    } else {
      if (!allowed.has(op)) return fail();
      if (op===OPS.showText && !group) return fail();
    }
  }
  if (group || k!==groups.length || ink.length<3) return fail();

  const rich=await page.getTextContent({includeMarkedContent:true});
  signal.throwIfAborted();
  let cursor=0;
  k=0;
  for (const t of rich.items) {
    if ('str' in t) {
      if (!t.str.trim()) continue;
      if (!group || !matches(t,raw[cursor++])) return fail();
      const b=inkBox(t);
      if (group===f) {
        if (!inside(b,box,1) || ink.some(p=>crosses(p.b,b))) return fail();
      } else if (crosses(b,box)) return fail();
      group.runs.push(t);
    } else if (t.type==='beginMarkedContentProps') {
      const next=groups[k++];
      if (group || !next || t.id!==next.id || !('tag' in t) || t.tag!==next.role) return fail();
      group=next;
    } else if (t.type==='endMarkedContent') {
      if (!group?.runs.length) return fail();
      group=undefined;
    } else return fail();
  }
  if (group || k!==groups.length || cursor!==raw.length) return fail();
  let previousY=Infinity;
  for (const g of groups) {
    if (g===f) {
      if (box[3]>=previousY-2) return fail();
      previousY=box[1];
      continue;
    }
    const a=g.runs[0].transform[5];
    if (a>=previousY-2 || g.runs.some(t=>t.transform[5]!==a)) return fail();
    previousY=a;
  }
  return {box,groups,checkedPaint};
}

async function render(page: PDFPageProxy, canvas: HTMLCanvasElement, signal: AbortSignal) {
  signal.throwIfAborted();
  const viewport=page.getViewport({scale});
  const job=page.render({canvas,viewport,background:'#ffffff',intent:'print'});
  const stop=()=>job.cancel();
  signal.addEventListener('abort',stop,{once:true});
  try {await job.promise;} finally {signal.removeEventListener('abort',stop);}
  signal.throwIfAborted();
}

/** The delivered pixels are extracted from the original full-page rendering.
 * Repeat the full-page render with identical viewport and verify the independent
 * region read. A translated viewport can change WebKit's antialiasing. */
export async function renderVector(page:PDFPageProxy, box:Box, signal:AbortSignal, bytesLeft:number) {
  const vp=page.getViewport({scale});
  // proveVector has already required a zero-origin, unrotated page with unit=1.
  const coords=[box[0]*scale,vp.height-box[3]*scale,box[2]*scale,vp.height-box[1]*scale];
  if (!coords.every(v=>Math.abs(v-Math.round(v))<.001)) return fail();
  const [x,y,r,b]=coords.map(Math.round), w=r-x,h=b-y;
  const fw=Math.ceil(vp.width), fh=Math.ceil(vp.height);
  if (fw*fh>9_000_000 || w*h>2_000_000 || x<4 || y<4 || r+4>fw || b+4>fh) return fail();
  const full=document.createElement('canvas'), crop=document.createElement('canvas');
  try {
    full.width=fw;full.height=fh;
    await render(page,full,signal);
    const fullCtx=full.getContext('2d');if(!fullCtx) return fail();
    const m=4, bordered=fullCtx.getImageData(x-m,y-m,w+2*m,h+2*m).data, pitch=(w+2*m)*4;
    full.width=full.height=0;
    full.width=fw;full.height=fh;
    await render(page,full,signal);
    const repeat=full.getContext('2d');if(!repeat) return fail();
    const roi=repeat.getImageData(x,y,w,h).data;
    full.width=full.height=0;
    crop.width=w;crop.height=h;
    const cropCtx=crop.getContext('2d');if(!cropCtx) return fail();
    const delivered=cropCtx.createImageData(w,h);
    let foreground=false;
    for (let j=0;j<h+2*m;j++) {
      for (let i=0;i<w+2*m;i++) {
        const a=j*pitch+i*4, border=i<m||i>=w+m||j<m||j>=h+m;
        if (border) {
          if (bordered[a]!==255||bordered[a+1]!==255||bordered[a+2]!==255||bordered[a+3]!==255) return fail();
        } else {
          const c=((j-m)*w+i-m)*4;
          if (bordered[a]!==roi[c]||bordered[a+1]!==roi[c+1]||bordered[a+2]!==roi[c+2]||bordered[a+3]!==255||roi[c+3]!==255) return fail();
          delivered.data[c]=bordered[a]; delivered.data[c+1]=bordered[a+1];
          delivered.data[c+2]=bordered[a+2]; delivered.data[c+3]=255;
          foreground ||= bordered[a]!==255||bordered[a+1]!==255||bordered[a+2]!==255;
        }
      }
    }
    if (!foreground) return fail();
    cropCtx.putImageData(delivered,0,0);
    const png=await new Promise<Blob|null>(resolve=>crop.toBlob(resolve,'image/png'));
    signal.throwIfAborted();
    if (!png || png.type!=='image/png' || png.size<=0 || png.size>bytesLeft) return fail();
    return {x:box[0],y:box[1],width:box[2]-box[0],height:box[3]-box[1],png,
      description:'Диаграмма из PDF. Изображение; данные графика не редактируются.'};
  } finally {full.width=full.height=crop.width=crop.height=0;}
}
