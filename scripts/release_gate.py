"""Conservative release admission from explicit test and audit evidence.

This never uploads or deploys anything. A missing check or REVIEW is not PASS.
Run from project root, after generating evidence on exactly this core hash.
"""
import argparse, hashlib, json, re
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]

def core_hash():
    paths=list((ROOT/'engine_py').rglob('*.py'))+list((ROOT/'src').rglob('*'))+list((ROOT/'profiles').glob('*.json'))+list((ROOT/'scripts').glob('pdf_*.py'))+list((ROOT/'dist').rglob('*'))
    h=hashlib.sha256()
    for p in sorted(x for x in paths if x.is_file()):
        h.update(p.relative_to(ROOT).as_posix().encode());h.update(b'\0');h.update(hashlib.sha256(p.read_bytes()).digest())
    return h.hexdigest()

def evaluate(evidence, actual_core):
    blockers=[]
    if evidence.get('core_sha256')!=actual_core:blockers.append('core_hash_mismatch')
    for key in ('python_full_suite','docx_private_corpus','docx_repeat','docx_render','word_native','safari_browser','production_build','browser_engine','synthetic_matrix'):
        if evidence.get(key)!='PASS':blockers.append(key)
    if evidence.get('pdf_enabled') is not False and evidence.get('pdf_full_acceptance')!='PASS':blockers.append('pdf_full_acceptance')
    if not isinstance(evidence.get('synthetic_operations'),int) or evidence.get('synthetic_operations',0)<500:blockers.append('synthetic_operations')
    if evidence.get('unique_inputs')!=evidence.get('expected_unique_inputs') or not evidence.get('expected_unique_inputs'):blockers.append('incomplete_corpus')
    return {'ready':not blockers,'blockers':blockers,'core_sha256':actual_core,'pdf_ready':evidence.get('pdf_full_acceptance')=='PASS'}

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('evidence',type=Path);a=p.parse_args()
    result=evaluate(json.loads(a.evidence.read_text()),core_hash());print(json.dumps(result,ensure_ascii=False,indent=2));return 0 if result['ready'] else 1
if __name__=='__main__':raise SystemExit(main())
