"""Build and format public stress and holdout DOCX; save diagnostics for local rendering."""
import argparse,json
from pathlib import Path
from tests.test_next_contract import stress, holdout, PROFILE
from engine_py.fkgost.autonomous import format_docx
from engine_py.fkgost.acceptance import repeat_signature

def main():
    p=argparse.ArgumentParser();p.add_argument('out',type=Path);a=p.parse_args();a.out.mkdir(parents=True,exist_ok=True)
    for name,f in [('stress',stress),('holdout',holdout)]:
        data=f();(a.out/(name+'-source.docx')).write_bytes(data)
        r=format_docx(data,PROFILE);out=r.pop('bytes');(a.out/(name+'-formatted.docx')).write_bytes(out)
        r2=format_docx(out,PROFILE);r['repeat_signature_equal']=repeat_signature(out)==repeat_signature(r2['bytes']);r['repeat_independent_acceptance']=r2['independent_acceptance'];(a.out/(name+'-diagnostics.json')).write_text(json.dumps(r,ensure_ascii=False,indent=2));print(name,r['independent_acceptance']['status'],r['repeat_signature_equal'],flush=True)
if __name__=='__main__':main()
