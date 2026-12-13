"""Reproducible, fail-closed pre-release checks. Private inputs stay off GitHub."""
import argparse, json, os, re, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]

def run_group(path):
    module='tests.'+path.stem
    start=time.monotonic()
    try:
        r=subprocess.run([sys.executable,'-m','unittest',module,'-v'],cwd=ROOT,text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=600)
        log=r.stdout; total=re.search(r'Ran (\d+) tests? in',log); skipped=re.search(r'\bskipped=(\d+)\b',log)
        result={'module':module,'total':int(total[1]) if total else 0,'skipped':int(skipped[1]) if skipped else 0,'exit':r.returncode,'seconds':round(time.monotonic()-start,2)}
        if not total or r.returncode:result['failed']=True
    except subprocess.TimeoutExpired:
        result={'module':module,'total':0,'skipped':0,'exit':124,'seconds':round(time.monotonic()-start,2),'failed':True};log='TIMEOUT'
    return result,log

def run_tests(output, require_all, jobs=1):
    paths=sorted((ROOT/'tests').glob('test_*.py')); groups=[]
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        for future in as_completed([pool.submit(run_group,p) for p in paths]):
            result,log=future.result();groups.append(result);print(json.dumps(result),flush=True)
            if output:
                # Atomic checkpoint: useful even after a hard interruption.
                tmp=output.with_suffix(output.suffix+'.tmp');tmp.write_text(json.dumps(sorted(groups,key=lambda g:g['module']),indent=2),encoding='utf-8');tmp.replace(output)
            if result.get('failed'):print(log,file=sys.stderr,flush=True)
    total=sum(x['total'] for x in groups);skipped=sum(x['skipped'] for x in groups)
    print(f'{total} tests, {skipped} skipped, {sum(bool(x.get("failed")) for x in groups)} failed groups')
    return int(any(x.get('failed') for x in groups) or (require_all and skipped>0) or len(groups)!=len(paths) or not total)

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--json',type=Path);p.add_argument('--require-all',action='store_true');p.add_argument('--jobs',type=int,default=1);a=p.parse_args()
    if not 1<=a.jobs<=4:p.error('--jobs must be 1..4')
    if a.json:a.json.parent.mkdir(parents=True,exist_ok=True)
    return run_tests(a.json,a.require_all,a.jobs)
if __name__=='__main__':raise SystemExit(main())
