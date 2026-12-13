"""Private corpus audit; use only outside the public repository.
Usage: python -m scripts.corpus_audit /path/to/private-inputs /path/to/private-results --measure
"""
import argparse, contextlib, io, json, re, time, zipfile
from pathlib import Path
from engine_py.fkgost.autonomous import format_docx
from engine_py.fkgost.opc import Package, W, M
from engine_py.fkgost.analyze import text
from engine_py.fkgost.integrity import table_semantics
from scripts.word_pages import generated_fields, cached_page_number
ROOT=Path(__file__).resolve().parents[1]

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('inputs',type=Path);p.add_argument('outputs',type=Path);p.add_argument('--measure',action='store_true');a=p.parse_args()
    src,out=a.inputs.resolve(),a.outputs.resolve()
    if not src.is_dir():p.error('Input directory not found')
    if out==ROOT or ROOT in out.parents or out==src or src in out.parents:p.error('Results must be in a separate private directory, outside the project and input directory')
    out.mkdir(parents=True,exist_ok=True)
    files=sorted(f for f in src.iterdir() if f.is_file() and f.suffix.lower() in ('.docx','.pdf'))
    if not files:p.error('No DOCX/PDF input files')
    profile=json.loads((ROOT/'profiles/default.json').read_text(encoding='utf-8'));rows=[]
    if a.measure:
        from scripts.layout_backend import LibreOffice
        context=LibreOffice()
    else:context=contextlib.nullcontext()
    with context as office:
        for i,path in enumerate(files,1):
            record={'id':i,'input_type':path.suffix.lower()};start=time.monotonic()
            try:
                raw=path.read_bytes();reports=[]
                if path.suffix.lower()=='.pdf':
                    from scripts.pdf_import import convert
                    raw,reports=convert(raw)
                result=format_docx(raw,profile);data=result['bytes'];pkg=Package(data)
                if zipfile.ZipFile(io.BytesIO(data)).testzip() is not None:raise ValueError('bad ZIP')
                (out/f'{i:03}.docx').write_bytes(data)
                record.update(integrity=result['audit']['status'],estimated_pages=result['layout']['pages_estimated'],tables=len(table_semantics(pkg.document)),formula_count=len(pkg.document.getElementsByTagNameNS(M,'oMath')),full_raster_pages=sum(x['kind']=='raster' for x in reports))
                if office is not None:
                    actual=office.measure(pkg); fields=[]
                    for _,run,name in generated_fields(pkg.document):
                        cached=cached_page_number(run);fields.append(bool(cached and cached==actual.get(name)))
                    record.update(actual_pages=actual.total,toc_entries=len(fields),toc_matching=sum(fields))
                    record['layout_review_required']=actual.total!=record['estimated_pages'] or not all(fields)
                else:record['layout_review_required']=True
            except Exception as e:record.update(integrity='FAIL',error=type(e).__name__)
            record['seconds']=round(time.monotonic()-start,2);rows.append(record)
            (out/'audit.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf-8')
            print(json.dumps(record,ensure_ascii=False),flush=True)
    return int(any(r['integrity']!='PASS' or r.get('full_raster_pages') or r.get('layout_review_required') for r in rows))
if __name__=='__main__':raise SystemExit(main())
