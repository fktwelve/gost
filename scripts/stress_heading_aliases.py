"""Deterministic heading synonym regression: 50 inputs, two actual calls each."""
import argparse, concurrent.futures, json
from pathlib import Path
from tests.test_r4_hardening import make,p,PROFILE
from engine_py.fkgost.autonomous import format_docx
from engine_py.fkgost.acceptance import contents_inventory,repeat_signature
from engine_py.fkgost.opc import Package,W,children,first
from engine_py.fkgost.analyze import visible_text,text
from engine_py.fkgost.word import value

TOC=['Оглавление','ОГЛАВЛЕНИЕ','Оглавление стр.','Содержание','СОДЕРЖАНИЕ:']
BIB=['Список источников','Список использованных источников','Список литературы','Список использованной литературы','Список используемой литературы','Библиографический список','Список используемых источников','Список источников и литературы','Список использованных источников и литературы','СПИСОК ИСТОЧНИКОВ']

def run(i):
    row={'id':i,'operations':0}
    try:
        toc=TOC[i%5];bib=BIB[i//5];prefix='5. ' if i%2 else '';sep='\t' if i%3==0 else ' .... ';marker=f'В тексте упоминается оглавление и список источников. Значение {i+2100},0007.'
        src=make(p(toc)+p('Введение'+sep+'91')+p('Список источников'+sep+'92')+p('Введение')+p(marker)+p(prefix+bib)+p('1. Учебная книга. 2025.')+p('2. Вторая книга. 2026.'))
        a=format_docx(src,PROFILE);row['operations']+=1;b=format_docx(a['bytes'],PROFILE);row['operations']+=1
        issues=[]
        for r in (a,b):
            pkg=Package(r['bytes']);body=first(pkg.document.documentElement,W,'body');lines=[visible_text(n).strip() for n in children(body,W,'p')];inv=contents_inventory(pkg)
            if lines.count('Содержание')!=1 or lines.count('Список литературы')!=1 or len(inv[2])!=1 or inv[3]:issues.append('label_or_links')
            if marker not in lines:issues.append('ordinary_text_changed')
            if 'Учебная книга. 2025.' not in lines or 'Вторая книга. 2026.' not in lines:issues.append('references_changed')
            if not any(text(x)=='Список литературы' and value(x,'anchor').startswith('fk_toc_') for x in pkg.document.getElementsByTagNameNS(W,'hyperlink')):issues.append('cached_label_wrong')
        row.update(first=a['independent_acceptance']['status'],second=b['independent_acceptance']['status'],stable=repeat_signature(a['bytes'])==repeat_signature(b['bytes']),issues=issues)
        row['pass']=row['first']==row['second']=='PASS' and row['stable'] and not issues
    except Exception as e:row.update(error=repr(e),**{'pass':False})
    return row

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True);p.add_argument('--workers',type=int,default=2);args=p.parse_args()
    with concurrent.futures.ProcessPoolExecutor(max_workers=args.workers) as pool,args.output.open('w') as f:
        for r in pool.map(run,range(50)):f.write(json.dumps(r,ensure_ascii=False)+'\n');f.flush()
    rows=[json.loads(s) for s in args.output.read_text().splitlines()];print(json.dumps({'cases':len(rows),'operations':sum(x['operations'] for x in rows),'pass':sum(x['pass'] for x in rows)}));return int(not all(x['pass'] for x in rows))
if __name__=='__main__':raise SystemExit(main())
