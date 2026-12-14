"""Private corpus repeat gate. Run from repository root; outputs stay private."""
import argparse, hashlib, json, time
from pathlib import Path
from engine_py.fkgost.autonomous import format_docx
from engine_py.fkgost.acceptance import compare, repeat_signature
ROOT=Path(__file__).resolve().parents[1]

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('inputs',type=Path);p.add_argument('outputs',type=Path)
    p.add_argument('--iterations',type=int,default=2)
    a=p.parse_args();src=a.inputs.resolve();out=a.outputs.resolve()
    if not src.is_dir() or not 1<=a.iterations<=500:p.error('Need input directory and 1–500 iterations')
    if out==ROOT or ROOT in out.parents or out==src or src in out.parents:p.error('Results must be outside project and inputs')
    files=sorted(f for f in src.rglob('*') if f.is_file() and f.suffix.lower() in ('.docx','.pdf'))
    if not files:p.error('No documents')
    out.mkdir(parents=True,exist_ok=True);profile=json.loads((ROOT/'profiles/default.json').read_text());seen=set();failed=False;count=0
    with (out/'results.jsonl').open('w',encoding='utf-8') as log:
        def emit(row):
            s=json.dumps(row,ensure_ascii=False);print(s,flush=True);log.write(s+'\n');log.flush()
        for path in files:
            raw=path.read_bytes();sha=hashlib.sha256(raw).hexdigest()
            if sha in seen:continue
            seen.add(sha);base={'sha256':sha,'type':path.suffix.lower()};t=time.monotonic()
            try:
                if path.suffix.lower()=='.pdf':
                    from scripts.pdf_import import convert
                    from scripts.pdf_audit_next import independent_pdf_audit
                    original,report=convert(raw);audit=independent_pdf_audit(raw,original)
                    review=[x['page'] for x in audit['pages'] if x['review_required']];raster=[x['page'] for x in report if x['kind']=='raster']
                    failed|=bool(review or raster);emit(dict(base,stage='pdf_import',review_pages=review,raster_pages=raster))
                else:original=raw
                current=original
                for i in range(1,a.iterations+1):
                    result=format_docx(current,profile);new=result['bytes'];audit=compare(original,new);step=compare(current,new)
                    stable=None if i==1 else repeat_signature(current)==repeat_signature(new)
                    count+=1;failed|=audit['status']!='PASS' or step['status']!='PASS' or stable is False
                    emit(dict(base,iteration=i,status=audit['status'],step_status=step['status'],stable=stable,codes=[x['code'] for x in audit['issues']],seconds=round(time.monotonic()-t,2)))
                    (out/(sha+'.docx')).write_bytes(new);current=new
                    if audit['status']=='FAIL' or step['status']=='FAIL':break
            except Exception as e:
                failed=True;emit(dict(base,status='EXCEPTION',error=type(e).__name__))
        emit({'unique_inputs':len(seen),'completed_format_operations':count,'passed':not failed,'visual_layout':'UNVERIFIED'})
    return int(failed)
if __name__=='__main__':raise SystemExit(main())
