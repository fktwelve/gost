/** Global raw identity of one Writer table, never by header similarity. */
import { readWriterClassic, isRef, type Dict, type Ref, type Value } from './writer-classic';
export const LIMITS=Object.freeze({maxPages:8,maxRows:160,maxCols:10,maxCells:1000,maxMCIDsOnPage:512,maxProse:12});
export type Leaf=Readonly<{page:number;mcid:number;leafRef:number;contentId:string}>;
export type RowIdentity=Readonly<{rowRef:number;cells:ReadonlyArray<Leaf & Readonly<{cellRef:number}>>}>;
export type PageIdentity=Readonly<{pageRef:number;content:readonly Leaf[];tableRows:readonly RowIdentity[]}>;
export type Identity=Readonly<{kind:'STRUCTURAL_IDENTITY_ONLY';tableRef:number;parentTreeRef:number;numRows:number;numCols:number;pages:readonly PageIdentity[]}>;
const must:(when:unknown,reason:string)=>asserts when=(when,reason)=>{if(!when)throw Error(reason);};
function ref(v:Value|undefined):Ref{must(isRef(v),'missing uncompressed indirect ref');return v;}
function dict(v:Value|undefined):Dict{must(v instanceof Map,'missing plain dictionary');return v;}
function arr(v:Value|undefined,lo:number,hi:number):readonly Value[]{
  must(Array.isArray(v)&&v.length>=lo&&v.length<=hi,'unexpected array size');return v;
}
function num(v:Value|undefined):number{
  must(typeof v==='number'&&Number.isSafeInteger(v)&&v>=0,'invalid integer');return v;
}
function allowed(d:Dict,keys:readonly string[],message:string){
  must(Array.from(d.keys()).every(k=>keys.includes(k)),message);
}
export function inspectWriterTableIdentity(raw:Uint8Array):Identity{
  const {catalog,lookup,streamIds}=readWriterClassic(raw), of=(x:Value|undefined)=>dict(lookup(ref(x)));
  const pt=ref(catalog.get('Pages')),top=of(pt),
    list=arr(top.get('Kids'),2,LIMITS.maxPages),seenPages=new Set<number>();
  must(top.get('Type')==='/Pages'&&num(top.get('Count'))===list.length,'nonflat root page tree');
  const pages=list.map(x=>{
    const v=ref(x),d=of(v);
    must(d.get('Type')==='/Page'&&!d.has('Kids')&&ref(d.get('Parent')).ref===pt.ref&&!seenPages.has(v.ref),'inconsistent raw physical page tree');
    must(!d.has('Annots')&&!d.has('Group')&&!d.has('Rotate')&&!d.has('UserUnit')
      &&streamIds.has(ref(d.get('Contents')).ref),'nonordinary table page');
    const pageResources=of(d.get('Resources')), fonts=of(pageResources.get('Font'));
    must(fonts.size===1&&fonts.has('F1')&&!pageResources.has('XObject')&&!pageResources.has('ExtGState'),'unverified page resources');
    const font=of(fonts.get('F1')),descriptor=of(font.get('FontDescriptor'));
    must(font.get('Type')==='/Font'&&font.get('Subtype')==='/TrueType'&&streamIds.has(ref(font.get('ToUnicode')).ref)&&streamIds.has(ref(descriptor.get('FontFile2')).ref),'unverified embedded TrueType declaration');
    seenPages.add(v.ref);return {v,d};
  });
  const sr=ref(catalog.get('StructTreeRoot')),root=of(sr),roles=dict(root.get('RoleMap'));
  allowed(root,['Type','RoleMap','K','ParentTree'],'unexpected StructTreeRoot');
  must(root.get('Type')==='/StructTreeRoot'&&roles.size===1&&roles.get('Standard')==='/P'
    &&dict(catalog.get('MarkInfo')).get('Marked')===true,'unverified Writer tag profile');
  const ds=ref(arr(root.get('K'),1,1)[0]),seen=new Set<number>(),pageIndex=new Map(pages.map((p,i)=>[p.v.ref,i]));
  const leaves=pages.map(()=>new Map<number,Leaf>()),projections=pages.map(()=>[] as RowIdentity[]);
  const parse=(v:Value,parent:Ref,role:string):[Dict,number,number]=>{
    const id=ref(v).ref;must(!seen.has(id),'cyclic or reused tag');seen.add(id);
    const d=of(v);
    allowed(d,['Type','S','P','Pg','K','A'],'unsupported structure attributes');
    must(d.get('Type')==='/StructElem'&&d.get('S')==='/'+role&&ref(d.get('P')).ref===parent.ref,'wrong tag role or parent');
    const pr=ref(d.get('Pg')).ref,p=pageIndex.get(pr);
    must(p!==undefined,'tag references an unknown page');return [d,p,pr];
  };
  const leaf=(v:Value,parent:Ref):Leaf=>{
    const [d,p,pr]=parse(v,parent,'Standard'),mcid=num(arr(d.get('K'),1,1)[0]);
    must(mcid<LIMITS.maxMCIDsOnPage&&!leaves[p].has(mcid),'nonunique or large MCID');
    const item=Object.freeze({page:p,mcid,leafRef:ref(v).ref,contentId:`p${pr}R_mc${mcid}`});
    leaves[p].set(mcid,item);return item;
  };
  const [document]=parse(ds,sr,'Document'), children=arr(document.get('K'),2,2+LIMITS.maxProse);
  const kinds=children.map(k=>of(k).get('S'));
  must(kinds.filter(r=>r==='/Table').length===1&&kinds.every(r=>r==='/Table'||r==='/Standard'),'no single global Table');
  const ti=kinds.indexOf('/Table'),tr=ref(children[ti]),[table,start]=parse(tr,ds,'Table');
  const pre=children.slice(0,ti).map(p=>leaf(p,ds)),post=children.slice(ti+1).map(p=>leaf(p,ds));
  must(start===0&&pre.every(v=>v.page===0)&&post.every(v=>v.page===pages.length-1),'prose interleaves cells');
  const rows=arr(table.get('K'),3,LIMITS.maxRows);let numCols=0,last=0;
  for(const [ri,r]of rows.entries()){
    const rr=ref(r),[row,p]=parse(rr,tr,'TR');
    must(p>=last&&p<=last+1,'nonconsecutive or unordered tagged rows');last=p;
    const columns=arr(row.get('K'),2,LIMITS.maxCols);
    numCols ||=columns.length;must(numCols===columns.length&&rows.length*numCols<=LIMITS.maxCells,'table shape/cell limit');
    const cells=columns.map(c=>{
      const cr=ref(c),[cell,cp]=parse(cr,rr,ri===0?'TH':'TD');
      const ats=cell.get('A'),attrs=(Array.isArray(ats)?arr(ats,1,3):[ats]).map(dict);
      must(attrs.every(a=>!a.has('RowSpan')&&!a.has('ColSpan')),'unproved or merged cell');
      const scope=attrs.filter(a=>a.get('O')==='/Table');
      must(ri===0?scope.length===1&&scope[0].get('Scope')==='/Column':scope.length===0,'unproved header scope');
      const v=leaf(arr(cell.get('K'),1,1)[0],cr);
      must(v.page===p&&cp===p,'cell crosses leaves');
      return Object.freeze({...v,cellRef:cr.ref});
    });
    projections[p].push(Object.freeze({rowRef:rr.ref,cells:Object.freeze(cells)}));
  }
  must(last===pages.length-1,'table not proved through every page');
  const pr=ref(root.get('ParentTree')),pTree=of(pr);allowed(pTree,['Nums'],'unsupported ParentTree');
  const nums=arr(pTree.get('Nums'),2*pages.length,2*pages.length);
  const out=pages.map(({d,v},i):PageIdentity=>{
    const slots=arr(nums[2*i+1],leaves[i].size,LIMITS.maxMCIDsOnPage);
    const content=[...pre.filter(x=>x.page===i),...projections[i].flatMap(r=>r.cells),...post.filter(x=>x.page===i)];
    must(num(d.get('StructParents'))===i&&num(nums[2*i])===i&&content.length===slots.length&&projections[i].length>0,'ParentTree page association mismatch');
    for(let n=0;n<slots.length;n++){
      const expected=content[n];
      must(expected.mcid===n&&expected.leafRef===ref(slots[n]).ref&&leaves[i].get(n)?.leafRef===expected.leafRef,'ParentTree MCID-to-leaf association mismatch');
    }
    return Object.freeze({pageRef:v.ref,content:Object.freeze(content),tableRows:Object.freeze(projections[i])});
  });
  return Object.freeze({kind:'STRUCTURAL_IDENTITY_ONLY',tableRef:tr.ref,parentTreeRef:pr.ref,numRows:rows.length,numCols,pages:Object.freeze(out)});
}
export function agreeOnPageContent(identity:Identity,pageIndex:number,pageRef:number,actual:readonly string[]):boolean{
  const expected=identity.pages[pageIndex];
  return !!expected&&expected.pageRef===pageRef&&actual.length===expected.content.length
    &&expected.content.every((leaf,i)=>leaf.contentId===actual[i]);
}
