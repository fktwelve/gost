/** Strict raster-assisted recovery of rectangular, unmerged tables.
 * Coordinates in rendered canvas pixels. Geometry is used only to assign
 * existing PDF text, never to OCR or infer missing values. */
export type Box = { x0: number; y0: number; x1: number; y1: number };
export type TextBox = Box & { text: string; id: number; baselinePt: number };
export type Grid = Box & { xs: number[]; ys: number[] };
type Segment = { fixed: number; start: number; end: number; thickness: number };
const near = (a:number,b:number,t=3) => Math.abs(a-b)<=t;
const inside = (a:Box,b:Box,t=2) => a.x0>=b.x0-t && a.x1<=b.x1+t && a.y0>=b.y0-t && a.y1<=b.y1+t;
const overlaps = (a:Box,b:Box) => a.x0<b.x1 && a.x1>b.x0 && a.y0<b.y1 && a.y1>b.y0;
export function detectGrids(data: Uint8ClampedArray, width:number,height:number,scale:number):Grid[] {
  if(width*height>12_000_000) throw Error('PDF image too large');
  const min=Math.max(24,Math.round(22*scale)); const tol=Math.max(2,Math.ceil(scale*1.5));
  const dark=new Uint8Array(width*height);
  for(let i=0;i<dark.length;i++){const j=i*4;dark[i]=data[j+3]>100 && Math.min(data[j],data[j+1],data[j+2])<125 && (data[j]+data[j+1]+data[j+2])/3<185?1:0;}
  function scan(vertical:boolean):Segment[]{
    const result:Segment[]=[];const major=vertical?width:height,minor=vertical?height:width;
    for(let i=0;i<major;i++){
      let start=-1;
      for(let j=0;j<=minor;j++){
        const on=j<minor && dark[vertical?j*width+i:i*width+j];
        if(on && start<0) start=j;
        if(!on && start>=0){if(j-start>=min){
          const last=result.at(-1);
          if(last && i===last.fixed+last.thickness && near(start,last.start,tol) && near(j-1,last.end,tol))last.thickness++;
          else result.push({fixed:i,start,end:j-1,thickness:1});
        }start=-1;}
      }
      if(result.length>5000)throw Error('Too many line candidates');
    }
    // Merge consecutive equal runs even when a row contains multiple segments.
    const merged:Segment[]=[];
    for(const s of result){const a=merged.find(t=>s.fixed<=t.fixed+t.thickness && s.fixed>=t.fixed && near(s.start,t.start,tol)&&near(s.end,t.end,tol));if(a)a.thickness=Math.max(a.thickness,s.fixed+s.thickness-a.fixed);else merged.push({...s});}
    return merged.filter(s=>s.thickness<=Math.max(3,Math.ceil(scale*2.5))).map(s=>({...s,fixed:s.fixed+(s.thickness-1)/2}));
  }
  const hs=scan(false),vs=scan(true);if(hs.length*vs.length>400_000)throw Error('Too many intersections');
  const parent=Array.from({length:hs.length+vs.length},(_,i)=>i);
  function root(i:number):number{while(parent[i]!==i){parent[i]=parent[parent[i]];i=parent[i];}return i;}
  for(let i=0;i<hs.length;i++)for(let j=0;j<vs.length;j++){
    const h=hs[i],v=vs[j];if(v.fixed>=h.start-tol&&v.fixed<=h.end+tol&&h.fixed>=v.start-tol&&h.fixed<=v.end+tol)parent[root(i)]=root(hs.length+j);
  }
  const groups=new Map<number,{h:Segment[];v:Segment[]}>();
  [...hs,...vs].forEach((s,i)=>{const k=root(i),g=groups.get(k)??{h:[],v:[]};(i<hs.length?g.h:g.v).push(s);groups.set(k,g);});
  const result:Grid[]=[];
  const unique=(list:number[])=>list.sort((a,b)=>a-b).filter((x,i,a)=>i===0||x-a[i-1]>tol);
  for(const g of groups.values()){
    const xs=unique(g.v.map(s=>s.fixed)),ys=unique(g.h.map(s=>s.fixed));
    if(xs.length<2||ys.length<2||(xs.length-1)*(ys.length-1)<2||xs.length>31||ys.length>201)continue;
    const x0=xs[0],x1=xs.at(-1)!,y0=ys[0],y1=ys.at(-1)!;
    if(!xs.every(x=>g.v.some(s=>near(x,s.fixed,tol)&&s.start<=y0+tol&&s.end>=y1-tol))||!ys.every(y=>g.h.some(s=>near(y,s.fixed,tol)&&s.start<=x0+tol&&s.end>=x1-tol)))continue;
    if(xs.some((x,i)=>i>0&&x-xs[i-1]<8*scale)||ys.some((y,i)=>i>0&&y-ys[i-1]<5*scale))continue;
    result.push({x0,x1,y0,y1,xs,ys});
  }
  return result.sort((a,b)=>a.y0-b.y0||a.x0-b.x0);
}
export function assignGrid(grid:Grid, boxes:TextBox[], checkCell?:(cell:readonly TextBox[])=>void):{rows:string[][];ids:number[]} {
  const cells=Array.from({length:grid.ys.length-1},()=>Array.from({length:grid.xs.length-1},()=>[] as TextBox[]));
  const ids:number[]=[];
  for(const box of boxes){if(!overlaps(box,grid))continue;
    let assigned=false;
    for(let r=0;r<cells.length;r++)for(let c=0;c<cells[r].length;c++){
      const area={x0:grid.xs[c],x1:grid.xs[c+1],y0:grid.ys[r],y1:grid.ys[r+1]};
      if(inside(box,area)&&((box.x0+box.x1)/2)>area.x0&&((box.x0+box.x1)/2)<area.x1&&((box.y0+box.y1)/2)>area.y0&&((box.y0+box.y1)/2)<area.y1){cells[r][c].push(box);assigned=true;}
    }
    if(!assigned)throw Error('Text crosses cell boundary');ids.push(box.id);
  }
  const rows=cells.map(row=>row.map(cell=>{
    if (cell.length > 1) checkCell?.(cell);
    // Font size changes move the top of a box, not the baseline of a
    // number. Cluster on the original baseline before sorting each row by
    // x; a pairwise "near enough" sort would not be transitive.
    const lines: TextBox[][]=[];
    for(const box of cell.sort((a,b)=>a.baselinePt-b.baselinePt)){
      if(!Number.isFinite(box.baselinePt))throw Error('Missing PDF text baseline');
      const last=lines.at(-1);
      if(last && box.baselinePt-last[0].baselinePt<=.25)last.push(box);
      else lines.push([box]);
    }
    return lines.map(line=>{
      let value='', previous:TextBox|undefined;
      for(const t of line.sort((a,b)=>a.x0-b.x0)){
        if(previous){
          const glyphWidth=(previous.x1-previous.x0)/Math.max(1,previous.text.length);
          if(/^\s/.test(t.text) || /\s$/.test(previous.text) || t.x0-previous.x1>Math.max(1.3,glyphWidth*.45))value+=' ';
        }
        value+=t.text.trim();previous=t;
      }
      return value;
    }).join(' ');
  }));
  // Graph grids and unidentified empty frames are not tables.
  const count=rows.flat().filter(Boolean).length;
  if(count<Math.max(2,rows.flat().length*.50)||rows.some(row=>row.every(x=>!x))){
    // A fully ruled grid can contain empty rows and columns. Accept sparse
    // measurements only with a textual header and aligned, numeric evidence.
    // The caller must also reject unexplained ink and nonrectangular meshes.
    const filled=rows.filter(row=>row.some(Boolean));
    const header=rows[0];
    const cols=header.flatMap((v,i)=>/\p{L}/u.test(v)?[i]:[]);
    const numeric=/^[+−-]?\d+(?:[.,]\d+)?(?:[eE][+−-]?\d+)?$/;
    if(filled.length<2||cols.length<2||!filled.slice(1).every(row=>
      cols.filter(c=>row[c]).length>=2 && cols.some(c=>numeric.test(row[c]))
    ))throw Error('Ambiguous or empty grid');
  }
  return {rows,ids};
}
/** Check raster ink in each candidate table: no diagonal curve, illustration,
 * or other dark object can be discarded merely because a grid was detected. */
export function gridHasUnexplainedInk(grid:Grid,boxes:TextBox[],data:Uint8ClampedArray,width:number,height:number,scale:number):boolean{
  const tol=Math.ceil(scale*2);const pad=Math.ceil(scale*2.5);let count=0;
  for(let y=Math.max(0,Math.ceil(grid.y0));y<=Math.min(height-1,grid.y1);y++)for(let x=Math.max(0,Math.ceil(grid.x0));x<=Math.min(width-1,grid.x1);x++){
    const k=(y*width+x)*4;if(Math.min(data[k],data[k+1],data[k+2])>=125||(data[k]+data[k+1]+data[k+2])/3>=185||data[k+3]<100)continue;
    if(grid.xs.some(v=>near(v,x,tol))||grid.ys.some(v=>near(v,y,tol)))continue;
    if(boxes.some(b=>x>=b.x0-pad&&x<=b.x1+pad&&y>=b.y0-pad&&y<=b.y1+pad))continue;
    if(++count>Math.max(12,scale*scale*12))return true;
  }
  return false;
}
