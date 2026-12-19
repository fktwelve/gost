"""Checkpointed real-document corpus audit, isolated from the release ZIP.

Each unique file is processed independently and exactly twice on the same core
hash. Interrupted runs can resume only against identical code and source bytes.
The JSON summary contains hashes/statuses, never source text or names.
"""
import argparse, concurrent.futures, hashlib, json, os, time
from pathlib import Path
from scripts.release_gate import ROOT, core_hash


def atomic_json(path, value):
    tmp=path.with_suffix('.tmp');tmp.write_text(json.dumps(value,ensure_ascii=False,indent=2));os.replace(tmp,path)


def full_pass(record):
    if not record.get('complete') or len(record.get('operations',[]))!=2:
        return False
    if not all(op.get('status')==op.get('step_status')=='PASS' for op in record['operations']):
        return False
    if record['operations'][1].get('stable') is not True:
        return False
    if record.get('type')=='.docx':return True
    evidence=record.get('pdf_import',{})
    return (record.get('type')=='.pdf' and evidence.get('status')=='PASS'
        and evidence.get('layout_verified') is True and evidence.get('pages',0)>0
        and evidence.get('raster_pages')==[] and evidence.get('review_pages')==[]
        and evidence.get('native_review_pages')==[] and evidence.get('independent_review_pages')==[])


def run(job):
    source_path,out_path,sha,core,blank_title=job
    if blank_title:
        from engine_py.fkgost.web_export import format_site_docx as format_docx
    else:
        from engine_py.fkgost.autonomous import format_docx
    from engine_py.fkgost.acceptance import compare,repeat_signature
    source=Path(source_path).read_bytes();out=Path(out_path);out.mkdir(parents=True,exist_ok=True)
    record={'sha256':sha,'core_sha256':core,'type':Path(source_path).suffix.lower(),'operations':[],'blank_title':blank_title};start=time.monotonic()
    try:
        if hashlib.sha256(source).hexdigest()!=sha or core_hash()!=core:raise RuntimeError('source_or_core_changed')
        if record['type']=='.pdf':
            from scripts.pdf_import import convert
            from scripts.pdf_audit_next import import_evidence
            original,report=convert(source)
            record['pdf_import']=import_evidence(source,original,report)
            (out/'imported.docx').write_bytes(original)
        else:original=source
        current=original;profile=json.loads((ROOT/'profiles/default.json').read_text())
        for i in (1,2):
            result=format_docx(current,profile);new=result['bytes'];audit=compare(original,new);step=compare(current,new)
            stable=None if i==1 else repeat_signature(current)==repeat_signature(new)
            (out/f'pass{i}.docx').write_bytes(new)
            record['operations'].append({'iteration':i,'status':audit['status'],'step_status':step['status'],'stable':stable,'codes':[x['code'] for x in audit['issues']],'step_codes':[x['code'] for x in step['issues']],'seconds':round(time.monotonic()-start,2)})
            atomic_json(out/'partial.json',record);current=new
            if audit['status']=='FAIL' or step['status']=='FAIL':break
        if core_hash()!=core:raise RuntimeError('core_changed_during_run')
        record['complete']=len(record['operations'])==2
    except Exception as e:record['complete']=False;record['exception']=type(e).__name__
    atomic_json(out/'result.json',record);return record


def main():
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('inputs',type=Path);ap.add_argument('outputs',type=Path);ap.add_argument('--workers',type=int,default=3);ap.add_argument('--blank-title',action='store_true',help='Use the released website title behavior');a=ap.parse_args()
    inputs=a.inputs.resolve();outputs=a.outputs.resolve()
    if not inputs.is_dir() or outputs==ROOT or ROOT in outputs.parents or outputs==inputs or inputs in outputs.parents or not 1<=a.workers<=8:ap.error('invalid input/output or workers')
    files={}
    for p in sorted(inputs.rglob('*')):
        if p.is_file() and p.suffix.lower() in ('.pdf','.docx'):files.setdefault(hashlib.sha256(p.read_bytes()).hexdigest(),p)
    if not files:ap.error('no documents')
    core=core_hash();outputs.mkdir(parents=True,exist_ok=True);records=[];jobs=[]
    for sha,p in files.items():
        folder=outputs/sha;previous=folder/'result.json'
        if previous.exists():
            r=json.loads(previous.read_text())
            if r.get('core_sha256')==core and r.get('sha256')==sha and r.get('blank_title',False)==a.blank_title and r.get('complete') and all((folder/f'pass{i}.docx').exists() for i in (1,2)):
                records.append(r);continue
        jobs.append((str(p),str(folder),sha,core,a.blank_title))
    def summary():
        ops=[op for r in records for op in r['operations']];complete=sum(r.get('complete',False) for r in records)
        s={'core_sha256':core,'expected_unique_inputs':len(files),'blank_title':a.blank_title,'unique_inputs_finished':len(records),'complete_double_runs':complete,'operations':len(ops),'full_pass_pairs':sum(full_pass(r) for r in records),'stable_pairs':sum(r.get('complete',False) and r['operations'][-1]['stable'] is True for r in records),'records':sorted(records,key=lambda r:r['sha256'])};atomic_json(outputs/'summary.json',s);return s
    summary()
    with concurrent.futures.ProcessPoolExecutor(max_workers=a.workers) as pool:
        futures=[pool.submit(run,job) for job in jobs]
        for f in concurrent.futures.as_completed(futures):
            r=f.result();records.append(r);s=summary();print(json.dumps({'sha256':r['sha256'],'type':r['type'],'completed':s['complete_double_runs'],'operations':s['operations'],'expected':len(files),'status':[op['status'] for op in r['operations']]},ensure_ascii=False),flush=True)
    s=summary();return int(s['full_pass_pairs']!=len(files))
if __name__=='__main__':raise SystemExit(main())
