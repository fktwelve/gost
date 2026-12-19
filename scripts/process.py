"""One native Python processing pipeline; no Node or browser-side formatter."""
import argparse,json,sys,time
from pathlib import Path
from engine_py.fkgost.opc import Package
from .word_pages import fill_pages,measure,generated_fields
from .layout_backend import LibreOffice
ROOT=Path(__file__).resolve().parents[1]

def process(source,backend='estimate',progress=None,*,blank_title=False):
    progress=progress or (lambda msg:None)
    profile=json.loads((ROOT/'profiles/default.json').read_text(encoding='utf-8'))
    progress('Форматирование DOCX')
    if blank_title:
        from engine_py.fkgost.web_export import format_site_docx as formatter
    else:
        from engine_py.fkgost.autonomous import format_docx as formatter
    result=formatter(source,profile)
    if result['independent_acceptance']['status']=='FAIL':raise ValueError('Независимая проверка выявила изменение защищённых данных. Выдача остановлена.')
    if backend=='estimate':
        return result['bytes'],result['warnings']
    progress('Проверка фактической вёрстки и содержания')
    backend=('word' if sys.platform=='darwin' else 'lo') if backend=='auto' else backend
    if backend=='word': output=fill_pages(result['bytes'],measure_pages=lambda p:measure(p))
    elif backend=='lo':
        with LibreOffice() as office: output=fill_pages(result['bytes'],measure_pages=office.measure)
    else: raise ValueError('Unknown layout backend')
    progress('Готово')
    return output, measured_layout_warnings(output,result['warnings'])

def measured_layout_warnings(output,warnings):
    """Only after measured pagination, built-in PAGEREF caches are no longer estimates."""
    if next(generated_fields(Package(output).document),None) is None:
        return warnings
    return [warning for warning in warnings if warning != 'page_numbers_estimated']

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('input',type=Path)
    parser.add_argument('output',type=Path)
    parser.add_argument('--backend',choices=['estimate','auto','word','lo'],default='estimate')
    parser.add_argument('--blank-title',action='store_true',help='Use the same automatic blank title as the website')
    args=parser.parse_args()
    start=time.monotonic()
    data,warnings=process(args.input.read_bytes(),args.backend,lambda msg:print(msg,flush=True),blank_title=args.blank_title)
    with args.output.open('xb') as f:f.write(data)
    print(json.dumps({'seconds':round(time.monotonic()-start,1),'warnings':warnings},ensure_ascii=False))
if __name__=='__main__':main()
