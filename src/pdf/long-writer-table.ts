import { OPS } from 'pdfjs-dist/legacy/build/pdf.mjs';
import type { PDFDocumentProxy, PDFOperatorList, PDFPageProxy, TextItem } from 'pdfjs-dist/types/src/display/api';
import { detectGrids, type Grid } from './grid';
import { agreeOnPageContent, inspectWriterTableIdentity, type PageIdentity } from './writer-table-identity';

type Stroke=[number,number,number]; // x or y, then start and stop
type Glyph={unicode:string;width:number;isInFont:boolean;isRotated:boolean;accent:unknown};
type Painted={mcid:number|null;x:number;y:number;font:string;text:string;advance:number;glyphs:Array<{start:number;end:number;space:boolean}>};
type Visible=Painted & {left:number;right:number;top:number;bottom:number};
export type LongWriterProof={before:string[];rows:string[][];after:string[];width:number;height:number};
const check:(test:unknown,why:string)=>asserts test=(test,why)=>{if(!test)throw new Error(why);};
const near=(x:number,y:number,d=.025)=>Number.isFinite(x)&&Number.isFinite(y)&&Math.abs(x-y)<=d;
const writerQa=import.meta.env?.VITE_FKGOST_WRITER_QA==='1';
const diagnostic=(message:string,detail:unknown)=>writerQa?`${message} ${JSON.stringify(detail)}`:message;

function pagePaint(ops:PDFOperatorList, box:readonly number[], repeat:number):{text:Painted[],horizontal:Stroke[],vertical:Stroke[]} {
  const {fnArray:f,argsArray:a}=ops;let i=0;
  check(f.length>0&&f.length<8000,'too many page operators');
  const op=(want:number)=>{ check(f[i]===want,'unexpected paint operator');return a[i++]; };
  const artifact=()=>check(op(OPS.beginMarkedContent)[0]?.name==='Artifact','missing explicit Artifact');
  const cover=(got:unknown,expected:readonly number[],epsilon=0)=>{
    check(Array.isArray(got)&&got.length===expected.length&&got.every((x,j)=>typeof x==='number'&&near(x,expected[j],epsilon)),'unsupported numeric paint operands');
  };
  cover(op(OPS.setLineWidth),[.1]);
  artifact();op(OPS.save);op(OPS.eoClip);
  const [style,bounds]=op(OPS.constructPath);const xy=bounds?.[0];
  check(style===OPS.endPath&&bounds.length===1&&xy instanceof Float32Array&&xy.length===13,'not a plain rectangular page clip');
  cover(Array.from(xy),[0,box[0],box[1],1,box[2],box[1],1,box[2],box[3],1,box[0],box[3],4],.035);
  op(OPS.endMarkedContent);
  const text:Painted[]=[];const horizontal:Stroke[]=[];const vertical:Stroke[]=[];
  let fontName:string|undefined;
  const run=(mcid:number|null)=>{
    op(OPS.save);check(op(OPS.setFillRGBColor)?.[0]==='#000000','not opaque black text');op(OPS.beginText);
    const pos=op(OPS.moveText);
    check(Array.isArray(pos)&&pos.length===2&&pos.every(Number.isFinite),'unproved text origin');
    const dep=f[i]===OPS.dependency?op(OPS.dependency):null;
    const [font,em]=op(OPS.setFont);
    check(typeof font==='string'&&em===14&&(!fontName||fontName===font)&&(!dep||dep.includes(font)),'unproved font/size');
    fontName=font;
    const gg:unknown=op(OPS.showText)?.[0];
    check(Array.isArray(gg)&&gg.length>0&&gg.length<=400,'unexpected glyph count');
    const glyphs:Painted['glyphs']=[];let value='', advance=0, previousSpace=false;
    for(const g of gg as Array<Glyph|number>){
      if(typeof g==='number'){
        check(Number.isFinite(g)&&Math.abs(g)<50,'large numeric positioning adjustment');
        advance-=g*.014;continue;
      }
      check(typeof g.unicode==='string'&&/^[-+−–—\p{L}\p{N}\p{P}°% ]$/u.test(g.unicode)
        &&typeof g.width==='number'&&g.width>=200&&g.width<=1100&&!g.isRotated&&!g.accent,'unconfirmed glyph metrics');
      const space=g.unicode===' ';
      check(space||g.isInFont,'visible glyph missing from font');
      check(!(space&&previousSpace),'multiple painted spaces unproved');
      previousSpace=space;value+=g.unicode;
      const end=advance+g.width*.014;
      glyphs.push({start:advance,end,space});
      advance=end;
    }
    check(glyphs.some(g=>!g.space)&&advance>0&&value.trim()===value,'empty or ambiguous text run');
    op(OPS.endText);op(OPS.restore);text.push({mcid,x:pos[0],y:pos[1],font,text:value,advance,glyphs});
  };
  if(repeat){artifact();for(let j=0;j<repeat;j++)run(null);op(OPS.endMarkedContent);}
  const marked=()=>{
    while(f[i]===OPS.beginMarkedContentProps){
      const [tag,mcid]=op(OPS.beginMarkedContentProps);
      check(tag==='Standard'&&Number.isSafeInteger(mcid)&&mcid>=0&&mcid<512,'unproved MCID');
      run(mcid);op(OPS.endMarkedContent);
    }
  };
  marked();artifact();check(op(OPS.setStrokeRGBColor)?.[0]==='#000000','unproved grid color');
  while(f[i]===OPS.save){
    op(OPS.save);cover(op(OPS.setLineWidth),[.5]);cover(op(OPS.setLineCap),[0]);cover(op(OPS.setLineJoin),[1]);
    const [kind,p]=op(OPS.constructPath);const l=p?.[0];
    check(kind===OPS.stroke&&p.length===1&&l instanceof Float32Array&&l.length===6
      &&l[0]===0&&l[3]===1&&Array.from(l).every(Number.isFinite),'unexpected grid stroke');
    if(l[2]===l[5]&&l[1]<l[4])horizontal.push([l[2],l[1],l[4]]);
    else if(l[1]===l[4]&&l[2]>l[5])vertical.push([l[1],l[5],l[2]]);
    else throw new Error('nonaxis or duplicate grid stroke');
    op(OPS.restore);
  }
  op(OPS.endMarkedContent);marked();op(OPS.restore);
  check(i===f.length,'trailing or unexplained paint');
  return {text,horizontal,vertical};
}

function within(t:Visible,left:number,top:number,right:number,bottom:number) {
  return t.left>left+.25&&t.right<right-.25&&t.top>top+.25&&t.bottom<bottom-.25;
}
function geometryMatches(g:Grid,s:number,xs:number[],ys:number[]) {
  return g.xs.length===xs.length&&g.ys.length===ys.length
    &&g.xs.every((v,i)=>near(v/s,xs[i],.5))&&g.ys.every((v,i)=>near(v/s,ys[i],.5));
}

async function visiblePage(page:PDFPageProxy,pin:PageIdentity,identity:ReturnType<typeof inspectWriterTableIdentity>,
                           j:number,signal:AbortSignal,header?:readonly string[]) {
  const view=page.view;
  check(page.ref?.num===pin.pageRef&&page.ref.gen===0&&page.rotate===0&&page.userUnit===1
    &&view[0]===0&&view[1]===0&&near(view[2],595.304,.05)&&near(view[3],841.89,.05)
    &&!(await page.getAnnotations()).length,'page rotation, annotation or dimensions outside safe Writer profile');
  const viewport=page.getViewport({scale:1});
  signal.throwIfAborted();
  const proof=pagePaint(await page.getOperatorList(),view,j?identity.numCols:0);
  const marked=await page.getTextContent({includeMarkedContent:true,disableNormalization:true});
  const plain=await page.getTextContent({disableNormalization:true});
  const tree=await page.getStructTree();const treeIds:string[]=[];
  let tableCount=0;let nodeBudget=3200;
  const collect=(n:unknown,d:number)=>{
    check(n&&typeof n==='object'&&d<=8&&--nodeBudget>0,'unproved PDF.js structure');
    const p=n as {role?:string;type?:string;id?:string;children?:unknown[];alt?:unknown;colSpan?:unknown;rowSpan?:unknown};
    check(!p.alt&&!p.rowSpan&&!p.colSpan,'unproved structure override');
    if(p.role==='Table')tableCount++;
    if(p.type){check(p.type==='content'&&typeof p.id==='string'&&!p.children,'unknown content type');treeIds.push(p.id);}
    else if(p.children){check(p.children.length<=180,'too many children');for(const c of p.children)collect(c,d+1);}
  };
  collect(tree,0);
  check(tableCount===1&&agreeOnPageContent(identity,j,page.ref.num,treeIds),'PDF.js structure and raw refs disagree');
  const text:Visible[]=[];const textIds:string[]=[];
  let scope:undefined|null|string=undefined, cursor=0;
  const getLex=(a:TextItem,b:TextItem)=>{
    return a.str===b.str&&a.width===b.width&&a.height===b.height&&a.fontName===b.fontName
      &&a.transform.every((v,k)=>v===b.transform[k]);
  };
  const raw=plain.items.filter((t):t is TextItem=>'str'in t&&!!t.str.trim());
  for(const item of marked.items){
    if('str'in item){
      if(!item.str.trim())continue;
      const pos=proof.text[cursor],p=raw[cursor++];check(pos&&p&&getLex(item,p),'marked extraction and ordinary text differ');
      const id=pos.mcid===null?null:`p${pin.pageRef}R_mc${pos.mcid}`;
      check(scope===id&&item.str===pos.text&&item.dir==='ltr'&&item.fontName===pos.font,'structural text does not match painted glyphs');
      if(id)textIds.push(id);
      const [sx,a,b,sy,x,y]=item.transform;
      check(a===0&&b===0&&near(sx,14)&&near(sy,14)&&near(item.height,14)
        &&near(x,pos.x)&&near(y,pos.y)&&near(item.width,pos.advance,.045),'ambiguous physical glyph advance');
      const face=marked.styles[item.fontName];
      check(face&&!face.vertical&&face.ascent>=.85&&face.ascent<=.97&&face.descent<=-.14&&face.descent>=-.28,'unproved embedded font metrics');
      const t={...pos,left:x,right:x+pos.advance,top:view[3]-y-14*face.ascent,bottom:view[3]-y-14*face.descent};
      check(within(t,view[0]+2,2,view[2]-2,view[3]-2),'possible text clipping');
      text.push(t);
    }else if(item.type==='beginMarkedContent'){
      check(scope===undefined&&'tag'in item&&item.tag==='Artifact','unproved artifact tag');
      scope=null;
    }else if(item.type==='beginMarkedContentProps'){
      check(scope===undefined&&typeof item.id==='string'&&'tag'in item&&item.tag==='Standard','unproved text tag');
      scope=item.id;
    }else if(item.type==='endMarkedContent'){
      check(scope!==undefined,'unbalanced marks');
      scope=undefined;
    }else throw new Error('unknown text operation');
  }
  check(scope===undefined&&text.length===proof.text.length&&text.length===raw.length
     &&agreeOnPageContent(identity,j,page.ref.num,textIds),'missing or duplicated marked text');
  const xs=proof.vertical.map(l=>l[0]),ys=proof.horizontal.map(l=>view[3]-l[0]);
  const rowsExpected=pin.tableRows.length+(j?1:0);
  check(xs.length===identity.numCols+1&&ys.length===rowsExpected+1
    &&xs.every((v,i)=>i===0||v-xs[i-1]>16)&&ys.every((v,i)=>i===0||v-ys[i-1]>19)
    &&proof.horizontal.every(([,l,r])=>near(l,xs[0],.26)&&near(r,xs.at(-1)!,.26))
    &&proof.vertical.every(([,low,top])=>near(view[3]-top,ys[0],.26)&&near(view[3]-low,ys.at(-1)!,.26)),'incomplete stroke mesh or merged cells');
  const assigned=new Map<string,Visible>(),prose:Visible[]=[];
  for(const t of text){
    const c=xs.findIndex((v,i)=>i<xs.length-1&&t.left>v+.25&&t.right<xs[i+1]-.25);
    const r=ys.findIndex((v,i)=>i<ys.length-1&&t.top>v+.25&&t.bottom<ys[i+1]-.25);
    if(c>=0&&r>=0){
      const k=r+':'+c;check(!assigned.has(k),'overlapping or multiple runs in a cell');assigned.set(k,t);
    }else{
      check(t.mcid!==null&&(t.bottom<ys[0]-.25||t.top>ys.at(-1)!+.25),'unexplained or crossing text');
      prose.push(t);
    }
  }
  check(assigned.size===rowsExpected*identity.numCols,'a physical cell is unproved');
  const rows:string[][]=[];
  for(let r=0;r<rowsExpected;r++){
    const row:string[]=[];
    for(let c=0;c<identity.numCols;c++){
      const t=assigned.get(r+':'+c)!;
      if(j&&r===0)check(t.mcid===null&&header?.[c]===t.text,'changed or merged repeated header');
      else check(t.mcid===pin.tableRows[r-(j?1:0)].cells[c].mcid,'physical cell and MCID order conflict');
      row.push(t.text);
    }
    if(!j||r>0)rows.push(row);
  }
  const expectedCells=new Set(pin.tableRows.flatMap(r=>r.cells.map(c=>c.mcid)));
  const expectedProse=pin.content.filter(id=>!expectedCells.has(id.mcid));
  check(prose.length===expectedProse.length&&prose.every((t,i)=>t.mcid===expectedProse[i].mcid
    &&(j===0?t.bottom<ys[0]-.25:t.top>ys.at(-1)!+.25)
    &&(!i||t.top>prose[i-1].bottom+.25)),'prose physically interleaves cells');
  await visibleInk(page,viewport.width,xs,ys,proof,text,signal);
  return {rows,prose:prose.map(t=>t.text),xs,width:viewport.width,height:viewport.height};
}

async function visibleInk(page:PDFPageProxy,width:number,xs:number[],ys:number[],
                          proof:ReturnType<typeof pagePaint>,text:Visible[],signal:AbortSignal){
  const scale=3;
  const vp=page.getViewport({scale}), c=document.createElement('canvas');
  c.width=Math.ceil(vp.width);c.height=Math.ceil(vp.height);
  check(c.width*c.height<=4_600_000&&c.width===Math.ceil(width*scale),
    diagnostic('raster budget/width',{width:c.width,height:c.height,expectedWidth:Math.ceil(width*scale)}));
  const context=c.getContext('2d');check(context,'no raster context');
  // Make the whole backing store opaque white before PDF.js paints it. Some
  // engines otherwise leave fractional edge rows/columns transparent because
  // the PDF viewport dimensions are not integer canvas pixels.
  context.save();context.fillStyle='#ffffff';context.fillRect(0,0,c.width,c.height);context.restore();
  const job=page.render({canvas:c,viewport:vp,background:'#ffffff',intent:'print'});
  const stop=()=>job.cancel();signal.addEventListener('abort',stop,{once:true});
  const w=c.width,h=c.height;
  try {
    await job.promise;signal.throwIfAborted();
    const d=c.getContext('2d')?.getImageData(0,0,w,h).data;check(d,'no raster evidence');
    const grid=detectGrids(d,w,h,scale);
    check(grid.length===1&&geometryMatches(grid[0],scale,xs,ys),
      diagnostic('independent raster grid disagrees',{
        found:grid.map(g=>({x0:g.x0,x1:g.x1,y0:g.y0,y1:g.y1,xs:g.xs,ys:g.ys})),
        expected:{xs:xs.map(v=>v*scale),ys:ys.map(v=>v*scale)},
      }));
    const cover=new Uint8Array(w*h),limit=Math.floor(h);
    // Browser font rasterizers differ by roughly one hinting/antialiasing
    // pixel. Bound that allowance to the already-proved text and strokes;
    // every ink pixel beyond this narrow envelope still fails the proof.
    const pad=Math.max(1,Math.ceil(scale/2));
    const box=(l:number,t:number,r:number,b:number)=>{
      const x0=Math.max(0,Math.floor(l*scale)-pad),x1=Math.min(w,Math.ceil(r*scale)+pad);
      const top=Math.max(0,Math.floor(t*scale)-pad),bottom=Math.min(limit,Math.ceil(b*scale)+pad);
      for(let j=top;j<bottom;j++)cover.fill(1,j*w+x0,j*w+x1);
    };
    for(const [y,l,r]of proof.horizontal){const y0=vp.height/scale-y;box(l-.25,y0-.25,r+.25,y0+.25);}
    for(const [x,low,top]of proof.vertical)box(x-.25,vp.height/scale-top-.25,x+.25,vp.height/scale-low+.25);
    for(const t of text)box(t.left,t.top,t.right,t.bottom);
    for(let i=0;i<cover.length;i++){
      const k=4*i;
      const white=d[k]===255&&d[k+1]===255&&d[k+2]===255&&d[k+3]===255;
      // PDF operators prove that the page contains only opaque black text and
      // black rules on white. Subpixel/LCD antialiasing inside a proved text
      // or rule box is therefore a rasterizer artefact; any non-white pixel
      // outside that box is still unexplained source content.
      if(d[k+3]!==255||(!white&&!cover[i]))throw new Error(
        diagnostic('unexplained raster pixel or color',{
          x:i%w,y:Math.floor(i/w),rgba:Array.from(d.slice(k,k+4)),covered:!!cover[i],
        }));
    }
    // A black run alone cannot prove its final sign or decimal point. Each
    // declared visible glyph has to contribute dark ink in its own advance.
    for(const t of text)for(const bounds of t.glyphs){
      // Verify the middle half of each declared space is genuinely blank.
      // Keep side-bearing tolerance for glyphs whose serif extends slightly.
      const inset=bounds.space?(bounds.end-bounds.start)*.25:0;
      let visible=false;const l=Math.ceil((t.x+bounds.start+inset)*scale),r=Math.floor((t.x+bounds.end-inset)*scale);
      for(let y=Math.ceil(t.top*scale);!visible&&y<=Math.floor(t.bottom*scale);y++){
        for(let x=l;x<=r;x++){
          const k=(y*w+x)*4,luma=(d[k]+d[k+1]+d[k+2])/3;
          if(luma<200){visible=true;break;}
        }
      }
      if(bounds.space?visible:!visible)throw new Error(diagnostic(
        bounds.space?'ink in a protected space':'no independent visible ink for a declared glyph',
        {text:t.text,bounds,left:l,right:r,top:t.top,bottom:t.bottom}));
    }
  }finally{signal.removeEventListener('abort',stop);c.width=c.height=0;}
}

export async function proveLongWriterTable(doc:PDFDocumentProxy,signal:AbortSignal,
                                           progress:(page:number,total:number)=>void):Promise<LongWriterProof>{
  signal.throwIfAborted();
  const data=await doc.getData();signal.throwIfAborted();
  const identity=inspectWriterTableIdentity(data);
  check(doc.numPages===identity.pages.length,'structural page count mismatch');
  const result:LongWriterProof={before:[],after:[],rows:[],width:0,height:0};
  let columns:number[]=[];
  for(let j=0;j<doc.numPages;j++){
    const page=await doc.getPage(j+1);
    const p=await visiblePage(page,identity.pages[j],identity,j,signal,result.rows[0]);
    if(j){
      check(columns.length===p.xs.length&&columns.every((x,i)=>near(x,p.xs[i],.15)),'columns do not align across leaves');
      if(j!==doc.numPages-1)check(!p.prose.length,'intervening prose between continuation pages');
      result.after.push(...p.prose);
    }else{columns=p.xs;result.before.push(...p.prose);result.width=p.width;result.height=p.height;}
    result.rows.push(...p.rows);
    page.cleanup();
    progress(j+1,doc.numPages);
  }
  check(result.rows.length===identity.numRows,'missing protected rows');
  return result;
}
