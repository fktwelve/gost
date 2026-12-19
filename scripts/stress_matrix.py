"""Deterministic public stress matrix; actual format_docx calls, not cached results.
Run: python -m scripts.stress_matrix --cases 250 --workers 2 --output /tmp/matrix.jsonl
"""
import argparse, concurrent.futures, json, time, traceback
from collections import Counter
from pathlib import Path
from xml.sax.saxutils import escape
from tests.synthetic import package, W, M
from engine_py.fkgost.autonomous import format_docx
from engine_py.fkgost.acceptance import compare,repeat_signature,contents_inventory,tables
from engine_py.fkgost.opc import Package,children,first
from engine_py.fkgost.analyze import visible_text
from engine_py.fkgost.word import value
PROFILE=json.loads((Path(__file__).resolve().parents[1]/'profiles/default.json').read_text())
MIME='application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml'

def p(text, props='', rp=''):
    runs=[]
    for i,part in enumerate(text.split('\t')):
        if i:runs.append('<w:r><w:tab/></w:r>')
        runs.append(f'<w:r>{"<w:rPr>"+rp+"</w:rPr>" if rp else ""}<w:t xml:space="preserve">{escape(part)}</w:t></w:r>')
    return '<w:p>'+('<w:pPr>'+props+'</w:pPr>' if props else '')+''.join(runs)+'</w:p>'

def table(rows):
    cols=len(rows[0]);return '<w:tbl><w:tblPr/><w:tblGrid>'+('<w:gridCol w:w="2000"/>'*cols)+'</w:tblGrid>'+''.join('<w:tr>'+''.join('<w:tc>'+p(c)+'</w:tc>' for c in row)+'</w:tr>' for row in rows)+'</w:tbl>'

def fixture(i):
    case=i%8;marker=f'Контрольное значение {i+10001},007';v=f'{i+3},000123';h='<w:outlineLvl w:val="0"/>';bold='<w:b/><w:sz w:val="18"/>';center='<w:jc w:val="center"/>';body='';extra={}
    if case==0:body=p(marker)+p(f'Отдельный абзац с отрицательным числом -{i+1},005.')
    elif case==1:body=p(marker)+p('Обычная выделенная мысль',center,bold)+p('1. Пункт без уровня.')
    elif case==2:
        body=p('Содержание')+p('1. Первый раздел\t91')+p('')+p('2. Второй раздел\t92')+p('1. Первый раздел',h)+p(marker)+p('2. Второй раздел',h)+p('Конец опыта.');extra['toc']='auto'
    elif case==3:body=p(marker)+p('Таблица 1 – Измерения')+table([['Параметр','Число','Примечание'],['Давление',v,''],['Расход','0,000001','Контроль']]);extra['table']=True
    elif case==4:body=p(marker)+f'<w:p><m:oMath><m:r><m:t>x={i+1}.125</m:t></m:r></m:oMath></w:p>'+p('Значение после формулы.');extra['math']=True
    elif case==5:
        body=''.join(p(x) for x in ['УЧЕБНЫЙ ИНСТИТУТ СИСТЕМ','Кафедра моделей','Отчёт','Проверка точности','Выполнил:\tстудент группы ТЕСТ-42\tУчебный Автор А.А.','Проверил: Б.Б. Учебный','Москва\t2026'])+p('Введение',h)+p(marker);extra['cover']=True
    elif case==6:
        body=p('Содержение')+p('1. Первый раздел .... 4')+p('')+p('2. Второй раздел .... 9')+p(marker)+p('Текст без доступных заголовков.');extra['toc']='manual'
    else:
        body=p('1. Эксперимент',h)+p(marker)+p('Результаты','<w:outlineLvl w:val="1"/>')+p('2. Эксперимент',h)+p('Результаты','<w:outlineLvl w:val="1"/>')+p('Заключительная запись.');extra['toc']='auto'
    xml=f'<w:document xmlns:w="{W}" xmlns:m="{M}"><w:body>{body}<w:sectPr/></w:body></w:document>'
    return package({'word/document.xml':(xml,MIME)},{'_rels/.rels':[('officeDocument','word/document.xml')]}),case,marker,extra

def run(i):
    row={'case_id':i,'completed_operations':0};start=time.monotonic()
    try:
        source,case,marker,extra=fixture(i);row['category']=case
        a=format_docx(source,PROFILE);row['completed_operations']+=1
        b=format_docx(a['bytes'],PROFILE);row['completed_operations']+=1
        pa,pb=Package(a['bytes']),Package(b['bytes']);issues=[]
        for pkg in (pa,pb):
            if marker not in visible_text(pkg.document):issues.append('marker_lost')
            inv=contents_inventory(pkg)
            if extra.get('toc')=='auto' and (len(inv[0])!=1 or len(inv[2])!=1 or inv[3]):issues.append('auto_toc_invalid')
            if extra.get('toc')=='manual' and (len(inv[0])!=1 or not inv[1] or inv[2]):issues.append('manual_toc_duplicated_or_lost')
            if extra.get('cover'):
                rows=[visible_text(n).strip() for n in children(first(pkg.document.documentElement,W,'body'),W,'p')]
                if 'студент группы ТЕСТ-42' not in rows or 'Учебный Автор А.А.' not in rows or any('(укажи ' in s.casefold() for s in rows):issues.append('cover_lines_invalid')
            if extra.get('table') and tables(Package(source))!=tables(pkg):issues.append('table_mutated')
            if extra.get('math') and len(pkg.document.getElementsByTagNameNS(M,'oMath'))!=1:issues.append('math_lost')
        stable=repeat_signature(a['bytes'])==repeat_signature(b['bytes']);row.update(first=a['independent_acceptance']['status'],second=b['independent_acceptance']['status'],stable=stable,issues=sorted(set(issues)),first_codes=[x['code'] for x in a['independent_acceptance']['issues']],second_codes=[x['code'] for x in b['independent_acceptance']['issues']]);row['passed']=pair_grade(row)=='PASS'
    except Exception as e:row.update(passed=False,error=type(e).__name__+': '+str(e))
    row['seconds']=round(time.monotonic()-start,3);return row

def pair_grade(row):
    states=(row.get('first'),row.get('second'))
    if row.get('error') or row.get('issues') or row.get('stable') is not True:
        return 'FAIL'
    if states==('PASS','PASS'):return 'PASS'
    if all(s in {'PASS','REVIEW'} for s in states):return 'REVIEW'
    return 'FAIL'

def main():
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--cases',type=int,default=250);ap.add_argument('--workers',type=int,default=2);ap.add_argument('--output',type=Path,required=True);a=ap.parse_args()
    if not 1<=a.cases<=1000 or not 1<=a.workers<=8:ap.error('invalid range')
    with concurrent.futures.ProcessPoolExecutor(max_workers=a.workers) as pool,a.output.open('w') as log:
        for row in pool.map(run,range(a.cases),chunksize=1):
            log.write(json.dumps(row,ensure_ascii=False)+'\n');log.flush()
    rows=[json.loads(s) for s in a.output.read_text().splitlines()];grades=Counter(pair_grade(r) for r in rows);print(json.dumps({'cases':len(rows),'operations':sum(r['completed_operations'] for r in rows),'passed_cases':grades['PASS'],'review_cases':grades['REVIEW'],'failed_cases':grades['FAIL']},ensure_ascii=False));return int(grades['PASS']!=len(rows))
if __name__=='__main__':raise SystemExit(main())
