"""One native Python processing pipeline; no Node or browser-side formatter."""
import argparse,json,sys,time
from pathlib import Path
from engine_py.fkgost.pipeline import format_docx
from .word_pages import fill_pages,measure
from .layout_backend import LibreOffice
ROOT=Path(__file__).resolve().parents[1]

def process(source,backend='estimate',progress=None):
    progress=progress or (lambda msg:None)
    profile=json.loads((ROOT/'profiles/default.json').read_text(encoding='utf-8'))
    progress('Форматирование DOCX')
    if backend=='estimate':
        from engine_py.fkgost.autonomous import format_docx as autonomous
        result=autonomous(source,profile)
        if result['independent_acceptance']['status']=='FAIL':raise ValueError('Независимая проверка выявила изменение защищённых данных. Выдача остановлена.')
        return result['bytes'],result['warnings']
    from engine_py.fkgost.autonomous import format_docx as autonomous
    result=autonomous(source,profile)
    if result['independent_acceptance']['status']=='FAIL':raise ValueError('Независимая проверка выявила изменение защищённых данных. Выдача остановлена.')
    progress('Проверка фактической вёрстки и содержания')
    backend=('word' if sys.platform=='darwin' else 'lo') if backend=='auto' else backend
    if backend=='word': output=fill_pages(result['bytes'],measure_pages=lambda p:measure(p))
    elif backend=='lo':
        with LibreOffice() as office: output=fill_pages(result['bytes'],measure_pages=office.measure)
    else: raise ValueError('Unknown layout backend')
    progress('Готово')
    return output,result['warnings']

def main():
    p=argparse.ArgumentParser();p.add_argument('input',type=Path);p.add_argument('output',type=Path);p.add_argument('--backend',choices=['estimate','auto','word','lo'],default='estimate');a=p.parse_args()
    start=time.monotonic(); data,warnings=process(a.input.read_bytes(),a.backend,lambda msg:print(msg,flush=True));
    with a.output.open('xb') as f:f.write(data)
    print(json.dumps({'seconds':round(time.monotonic()-start,1),'warnings':warnings},ensure_ascii=False))
if __name__=='__main__':main()
