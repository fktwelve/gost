/** A small, non-inflating raw path for proven classic Writer xref files.
 * This only constructs bounded uncompressed objects; it never invokes a
 * PDF parser, follows a stream, inflates Flate, or executes PDF actions. */
export const RAW_BUDGET=Object.freeze({bytes:512*1024, objects:2200, objectBytes:24576, tokens:80000, depth:8});
export type Ref=Readonly<{ref:number}>;
export type Dict=Map<string,Value>;
export type Value=Dict|Ref|readonly Value[]|string|number|boolean;
export const isRef=(v:unknown):v is Ref=>v!==null&&typeof v==='object'&&'ref'in v;
const need: (ok:unknown, why?:string)=>asserts ok = (ok,why='unsupported classic Writer structure') => {if(!ok)throw new Error(why);};
type Parsed = {lookup:(ref:Ref)=>Value|undefined;catalog:Dict;streamIds:ReadonlySet<number>};
const decode = new TextDecoder('latin1'); // one UTF-16 code unit per input byte

export function readWriterClassic(raw:Uint8Array): Parsed {
  need(raw.byteLength>0&&raw.byteLength<=RAW_BUDGET.bytes);
  const s=decode.decode(raw);
  need(s.startsWith('%PDF-1.7\n%')&&s.length===raw.byteLength);
  const end=/(?:^|\n)startxref\n([1-9][0-9]{0,8})\n%%EOF\n?$/.exec(s.slice(-90));
  need(end);
  const xref=Number(end[1]);need(xref>10&&xref<s.length-45);
  const h=/^xref\n0 ([1-9][0-9]{0,3})\n/.exec(s.slice(xref,xref+25));need(h);
  const count=Number(h[1]);need(count>=2&&count<=RAW_BUDGET.objects);
  const context=new Map<number,Value>();let tokens=0;
  // This whitelist also rejects duplicate dictionary keys and escaped PDF
  // names, making our AST and the pinned PDF.js interpretation unambiguous.
  const plain=(body:string):Value=>{
    need(body.length<=RAW_BUDGET.objectBytes);
    const tok=/<{2}|>{2}|\[|\]|\/[A-Za-z0-9_.+-]{1,63}|<[0-9A-Fa-f\t\n\r ]{0,1024}>|\([A-Za-z0-9 /:._+'-]{0,128}\)|[+-]?(?:[0-9]{1,10}(?:\.[0-9]{1,16})?|\.[0-9]{1,16})|true|false|R/y;
    let j=0;
    const skip=()=>{ while(j<body.length&&/[ \t\r\n]/.test(body[j]))j++; };
    const next=()=>{
      skip();tok.lastIndex=j;const m=tok.exec(body);need(m&&++tokens<=RAW_BUDGET.tokens);j=tok.lastIndex;
      if(/^[\/+0-9A-Za-z.-]/.test(m[0]))need(j===body.length||/[ \t\n\r\[\]<>\/()]/.test(body[j]));
      return m[0];
    };
    const peek=()=>{skip();return body.slice(j,j+2);};
    const obj=(d:number):Value=>{
      need(d<=RAW_BUDGET.depth);
      const t=next();
      if(t==='<<'){
        const target=new Map<string,Value>();let k=0;
        while(peek()!=='>>'){
          const name=next();need(name.startsWith('/')&&k++<45);
          const key=name.slice(1);need(!target.has(key));target.set(key,obj(d+1));
        }
        next();return target;
      }
      if(t==='['){
        const arr:Value[]=[];
        while(peek()[0]!==']'){need(arr.length<512);arr.push(obj(d+1));}
        next();return arr;
      }
      if(t.startsWith('/'))return t;
      if(t.startsWith('<'))return t;
      if(t.startsWith('('))return t;
      if(t==='true'||t==='false')return t==='true';
      const number=Number(t);need(Number.isFinite(number));
      if(/^[1-9][0-9]{0,3}$/.test(t)){
        const tail=/^[ \t\n\r]+0[ \t\n\r]+R(?=[ \t\n\r\/\[\]<>]|$)/.exec(body.slice(j,j+24));
        if(tail){j+=tail[0].length;need(number<count);return {ref:number};}
      }
      return number;
    };
    const value=obj(0);skip();need(j===body.length);
    return value;
  };
  let at=xref+h[0].length;const offsets:{i:number;at:number}[]=[];
  need(s.slice(at,at+20)==='0000000000 65535 f \n');
  at+=20;
  for(let i=1;i<count;i++,at+=20){
    const row=/^([0-9]{10}) 00000 n \n$/.exec(s.slice(at,at+20));need(row);
    const p=Number(row[1]);need(p>=10&&p<xref);offsets.push({i,at:p});
  }
  need(s.startsWith('trailer\n',at));
  const tailEnd=s.indexOf('\nstartxref\n',at);need(tailEnd>at&&tailEnd-at<1800&&s.slice(tailEnd).match(/^\nstartxref\n([0-9]+)\n%%EOF\n?$/)?.[1]===String(xref));
  const trailer=plain(s.slice(at+8,tailEnd));
  need(trailer instanceof Map&&Array.from(trailer.keys()).every(k=>['Size','Root','Info','ID','DocChecksum'].includes(k))
    && trailer.get('Size')===count);
  offsets.sort((a,b)=>a.at-b.at);need(offsets[0].at>12&&offsets[0].at<32);
  need(/^%PDF-1\.7\n%[^\r\n]{4,16}\n$/.test(s.slice(0,offsets[0].at)));
  const streams:{dict:Dict;length:number}[]=[];const streamIds=new Set<number>();
  for(let n=0;n<offsets.length;n++){
    const a=offsets[n],stop=offsets[n+1]?.at??xref;
    const head=`${a.i} 0 obj\n`;
    need(stop>a.at+head.length && s.startsWith(head,a.at));
    const body=s.slice(a.at+head.length,stop).replace(/[ \t\r\n]+$/,'');
    need(body.endsWith('\nendobj'));
    const unframed=body.slice(0,-7).replace(/[ \t\r\n]+$/,'');
    const p=unframed.indexOf('\nstream\n');
    if(p>=0){
      const dict=plain(unframed.slice(0,p));need(dict instanceof Map&&unframed.endsWith('\nendstream'));
      const t=dict.get('Type'), f=dict.get('Filter');
      // No ObjStm/XRef and no decompression here, including when a filter
      // exists in ordinary glyph/page streams. Verify framing by raw length.
      need((!t||t==='/Metadata')&&(!f||f==='/FlateDecode')&&!dict.has('DecodeParms'));
      const length=unframed.length-p-8-10;need(length>0&&length<=RAW_BUDGET.bytes);
      streams.push({dict,length});streamIds.add(a.i);
    }else{
      const data=plain(unframed);
      need(data instanceof Map||typeof data==='number');
      context.set(a.i,data);
    }
  }
  for(const {dict,length}of streams){
    const n=dict.get('Length');const l=isRef(n)?context.get(n.ref):n;
    need(typeof l==='number' && Number.isSafeInteger(length)&&l===length);
  }
  const r=trailer.get('Root');need(isRef(r));
  const catalog=context.get(r.ref);
  need(catalog instanceof Map&&catalog.get('Type')==='/Catalog'&&Array.from(catalog.keys()).every(k=>
    ['Type','Pages','PageMode','StructTreeRoot','Lang','MarkInfo','Metadata','ViewerPreferences'].includes(k)));
  return {lookup:r=>context.get(r.ref),catalog,streamIds};
}
