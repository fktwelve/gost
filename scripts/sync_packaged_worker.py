"""Offline refresh of the supplied Full-16 prebuilt bundle, not a Vite build.

Only update the known embedded Python source map and a few explicit UI strings
in the supplied bundle. Fail if its exact anchors are missing. Rebuild with npm
for a full source-to-bundle guarantee when dependencies are available.
"""
from pathlib import Path
import hashlib,json,re
ROOT=Path(__file__).resolve().parents[1]

def replace_once(text,old,new):
    if old not in text:
        if new in text:return text
        raise RuntimeError('Missing expected packaged anchor: '+old[:100])
    if text.count(old)!=1:raise RuntimeError('Ambiguous packaged anchor: '+old[:100])
    return text.replace(old,new,1)

def main():
    assets=ROOT/'dist/assets';worker=next(assets.glob('worker-*.js'));index=next(assets.glob('index-*.js'));html=ROOT/'dist/index.html'
    bundle=worker.read_text();start=bundle.index('const R=')+len('const R=');end=bundle.index(',I=',start);json.loads(bundle[start:end])
    mods={p.relative_to(ROOT).as_posix():p.read_text() for p in sorted((ROOT/'engine_py/fkgost').glob('*.py'))}
    bundle=bundle[:start]+json.dumps(mods,ensure_ascii=True,separators=(',',':'))+bundle[end:]
    old='        result = format_docx(bytes(source), json.loads(profile), json.loads(options))\n        output = result.pop("bytes")'
    new='        result = format_docx(bytes(source), json.loads(profile), json.loads(options))\n        if result.get("independent_acceptance", {}).get("status") == "FAIL":\n            raise PackageError("Независимая проверка выявила изменение защищённых данных. Выдача файла остановлена; исходник не изменён.")\n        output = result.pop("bytes")'
    bundle=replace_once(bundle,old,new)
    new_worker=assets/('worker-'+hashlib.sha256(bundle.encode()).hexdigest()[:12]+'.js')
    source=index.read_text();source=replace_once(source,worker.name,new_worker.name)
    replacements=[
        (r'\.(docx|pdf)$',r'\.docx$'),
        ('Выберите непустой DOCX или PDF до 20 МБ.','Выберите непустой DOCX до 20 МБ. PDF проверяется отдельно.'),
        ('.docx,.pdf,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document','.docx,application/vnd.openxmlformats-officedocument.wordprocessingml.document'),
        ('Перетащите DOCX или PDF сюда','Перетащите DOCX сюда'),
        ('_fkgost-full-16.docx','_fkgost-full16-next.docx'),
        ('children:"Целостность проверена"','children:D.info.independent_acceptance?.status==="FAIL"?"Обнаружены изменения защищённых данных":D.info.independent_acceptance?.status==="REVIEW"?"Требуется проверка изменений":"Контроль структуры выполнен; вёрстка не подтверждена"'),
    ]
    for old,new in replacements:source=replace_once(source,old,new)
    # Localize all warning codes using the same dictionary as the TypeScript source.
    opts=(ROOT/'src/ui/options.ts').read_text()
    m=re.search(r'export const warningLabels: Record<string, string> = (\{.*?\});',opts,re.S)
    labels=json.loads(m.group(1))
    start_map=source.index('mh={')+3
    end_map=source.index(',vh=',start_map)
    source=source[:start_map]+json.dumps(labels,ensure_ascii=False,separators=(',',':'))+source[end_map:]
    localizer = r'''(code=>{const key=code.replace(/^Контроль:\s*/,"");if(Object.prototype.hasOwnProperty.call(mh,key))return mh[key];if(key.startsWith("unsupported_body_block:"))return "Есть нестандартный блок документа; его размеры требуют проверки.";if(/^Неоднозначные блоки \(ID\): [\d, ]+$/.test(key))return key.replace(" (ID)"," (номера)");console.warn("fkgost: untranslated warning",code);return "Есть дополнительное замечание обработчика. Требуется проверка документа."})(nl)'''
    source=replace_once(source,'mh[nl]??nl',localizer)
    new_index=assets/('index-'+hashlib.sha256(source.encode()).hexdigest()[:12]+'.js')
    h=replace_once(html.read_text(),index.name,new_index.name)
    new_worker.write_text(bundle);new_index.write_text(source);html.write_text(h)
    if worker!=new_worker:worker.unlink()
    if index!=new_index:index.unlink()
    print('Synced',len(mods),'Python modules;',new_worker.name,new_index.name)
if __name__=='__main__':main()
