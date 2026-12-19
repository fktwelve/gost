import { test, expect } from '@playwright/test';
import { execFileSync } from 'node:child_process';
import { mkdirSync, readFileSync, readdirSync, writeFileSync } from 'node:fs';
import { dirname } from 'node:path';

function fixture(info, withCover=false, withToc=true) {
  const point = info.outputPath(withCover?'with-cover.docx':withToc?'options.docx':'regular-notes.docx');
  mkdirSync(dirname(point), { recursive: true });
  execFileSync('python3', ['-c', [
    'from docx import Document',
    'import sys',
    'd=Document()',
    ...(withCover ? [
      'd.add_paragraph("УЧЕБНЫЙ УНИВЕРСИТЕТ")',
      'd.add_paragraph("Лабораторная работа № 4")',
      'd.add_paragraph("Проверочная тема отчёта")',
      'd.add_paragraph("Выполнил: Учебный Автор")',
      'd.add_paragraph("Москва, 2019")',
      'd.add_page_break()',
    ] : []),
    'd.add_heading("Измерения",1)',
    'd.add_paragraph("Проверочный абзац для назначения роли.")',
    ...(withToc ? ['d.add_heading("Список литературы",1)'] : [
      'from docx.enum.section import WD_SECTION_START',
      'd.add_section(WD_SECTION_START.NEW_PAGE)',
    ]),
    'd.add_paragraph("Проверочный источник. Москва, 2019.")',
    'd.save(sys.argv[1])',
  ].join('\n'), point]);
  return point;
}

for (const existing of [false,true]) test(`only DOCX input and ${existing?'the original cover':'an editable blank cover'} in the actual download`, async ({page},info) => {
  const input=fixture(info,existing);
  await page.goto('/gost/');
  await expect(page.getByText('Титульный лист',{exact:true})).toHaveCount(0);
  await expect(page.getByRole('button',{name:/Загрузить настройки титульника|Сохранить настройки титульника/})).toHaveCount(0);
  await expect(page.getByLabel('Шаблон титульного листа')).toHaveCount(0);
  await page.getByLabel('Исходный документ').setInputFiles(input);
  const link=page.getByRole('link',{name:'Скачать DOCX'});
  await expect(link).toBeVisible({timeout:40000});
  const ready=page.waitForEvent('download');await link.click();
  const out=info.outputPath('title-out.docx');await (await ready).saveAs(out);
  execFileSync('python3',['-c',[
    'from docx import Document',
    'import sys',
    'from docx.enum.text import WD_ALIGN_PARAGRAPH as Align',
    'doc=Document(sys.argv[1])',
    'p=[x.text for x in doc.paragraphs]',
    existing ? 'city="Москва, 2019";header=("МИНИСТЕРСТВО НАУКИ", "РОССИЙСКОЙ ФЕДЕРАЦИИ", "УЧЕБНЫЙ УНИВЕРСИТЕТ")'
      : 'city="Москва, [год]";header=("МИНИСТЕРСТВО НАУКИ", "РОССИЙСКОЙ ФЕДЕРАЦИИ", "ФЕДЕРАЛЬНОЕ ГОСУДАРСТВЕННОЕ")',
    'cover=doc.paragraphs[:p.index(city)+1]',
    'assert cover[-1].alignment==Align.CENTER',
    'assert doc.sections[0].different_first_page_header_footer',
    'assert all(not f.text.strip() for f in doc.sections[0].first_page_footer.paragraphs)',
    'assert sum(q.text==city for q in cover)==1 and not any(q.text==city for q in doc.sections[0].footer.paragraphs)',
    'seen=set()',
    'for q in cover:',
    ' if not q.text.strip(): continue',
    ' size=16 if any(q.text.startswith(t) for t in header) else 14',
    ' if size==16: seen.add(next(t for t in header if q.text.startswith(t))); assert q.alignment==Align.CENTER',
    ' assert all(r.font.size is not None and r.font.size.pt==size and r.font.name=="Times New Roman" for r in q.runs if r.text.strip()), (q.text,size)',
    'assert seen==set(header)',
    existing ? 'assert p.count("Москва, 2019")==1 and "Москва, [год]" not in p and "Учебный Автор" in p'
      : 'assert p.count("Москва, [год]")==1 and "[Тема работы]" in p and "[ФИО студента]" in p and "Вариант: [номер варианта]" in p and "[Должность и учёная степень]" in p and "[ФИО проверяющего]" in p',
    'assert "Проверочный абзац для назначения роли." in p',
  ].join('\n'),out]);
});

test('one-click preserves original text and has no editorial controls', async ({page},info) => {
  const input = fixture(info);
  await page.goto('/gost/');
  const controls = async () => {
    for (const text of ['Оформить документ','Что оформить','Проверить заголовки','Проверить список литературы','Титульный лист']) {
      await expect(page.getByText(text,{exact:true})).toHaveCount(0);
    }
    await expect(page.getByRole('combobox')).toHaveCount(0);
    await expect(page.getByRole('checkbox')).toHaveCount(0);
  };
  await controls();
  await page.getByLabel('Исходный документ').setInputFiles(input);
  const link=page.getByRole('link',{name:'Скачать DOCX'});
  await expect(link).toBeVisible({timeout:40_000});
  await controls();
  const saved=page.waitForEvent('download');
  await link.click();
  const output=info.outputPath('options-out.docx');
  await (await saved).saveAs(output);
  execFileSync('python3',['-c',[
    'from pathlib import Path',
    'import sys',
    'from engine_py.fkgost.acceptance import Package, body, contents_inventory',
    'from engine_py.fkgost.analyze import visible_text, paragraph_style',
    'from engine_py.fkgost.opc import W,children',
    'p=Package(Path(sys.argv[1]).read_bytes())',
    'lines={visible_text(n):paragraph_style(n) for n in children(body(p), W, "p")}',
    'assert lines["Проверочный абзац для назначения роли."]=="Normal"',
    'assert any("Проверочный источник." in line and "2019" in line for line in lines)',
    'assert contents_inventory(p)[2], "expected generated contents for this authored report"',
  ].join('\n'),output]);
});

// The public interface cannot send manual overrides. Keep the removed UI
// control's genuine worker contract covered without adding controls to Pages.
test('legacy heading and bibliography overrides are honored by the actual worker protocol', async ({page},info) => {
  const input=fixture(info);
  const workers=readdirSync(new URL('../dist/assets',import.meta.url)).filter(n=>/^worker-.*\.js$/.test(n));
  expect(workers).toHaveLength(1);
  await page.goto('/gost/');
  const data=await page.evaluate(async ({source,url})=>{
    const worker=new Worker(url,{type:'module'});
    let jobId=0;
    async function job(type,options={}) {
      const current=++jobId;
      return new Promise((resolve,reject)=>{
        const error=()=>reject(new Error('Actual formatter worker failed'));
        const receive=({data})=>{
          if (data.jobId!==current || data.type==='progress') return;
          worker.removeEventListener('message',receive);
          worker.removeEventListener('error',error);
          if (data.type==='error') reject(new Error(data.message));
          else resolve(data);
        };
        worker.addEventListener('message',receive);
        worker.addEventListener('error',error,{once:true});
        const bytes=Uint8Array.from(source).buffer;
        worker.postMessage({jobId:current,type,bytes,options},[bytes]);
      });
    }
    try {
      const {analysis}=await job('analyze');
      const block=analysis.blocks.find(b=>b.preview==='Проверочный абзац для назначения роли.');
      const entry=analysis.bibliography.find(e=>e.raw.includes('Проверочный источник.'));
      if (!block || !entry) throw new Error('Expected editable heading and source found by the worker');
      const result=await job('format',{
        toc:false,toc_depth:2,source_digest:analysis.source_digest,
        overrides:{[block.id]:{kind:'unnumbered_heading',level:1}},
        bibliography_approvals:{[entry.id]:{kind:'book',title:'Проверенная учебная книга',
          authors:'Иванов И. И.',place:'Москва',publisher:'Учебное издательство',year:'2026'}},
      });
      if (result.type!=='export') throw new Error('Expected a real DOCX payload');
      return Array.from(new Uint8Array(result.bytes));
    } finally { worker.terminate(); }
  },{source:[...readFileSync(input)],url:'/gost/assets/'+workers[0]});
  const output=info.outputPath('legacy-worker.docx');
  writeFileSync(output,Buffer.from(data));
  execFileSync('python3',['-c',[
    'from pathlib import Path',
    'import sys',
    'from engine_py.fkgost.acceptance import Package, body, contents_inventory',
    'from engine_py.fkgost.analyze import visible_text, paragraph_style',
    'from engine_py.fkgost.opc import W,children',
    'p=Package(Path(sys.argv[1]).read_bytes())',
    'lines={visible_text(n):paragraph_style(n) for n in children(body(p), W, "p")}',
    'assert lines["Проверочный абзац для назначения роли."].endswith("FKUnnumbered")',
    'assert any("Проверенная учебная книга" in line for line in lines)',
    'assert contents_inventory(p)[2]==[]',
  ].join('\n'),output]);
});

test('empty, unsupported and oversized files are rejected before formatting starts', async ({page}) => {
  await page.goto('/gost/');
  const picker=page.getByLabel('Исходный документ');
  for (const [name,n] of [['zero.docx',0], ['readme.txt',12], ['large.docx',20*1024*1024+1]]) {
    await picker.setInputFiles({name,mimeType:'application/octet-stream',buffer:Buffer.alloc(n)});
    await expect(page.getByRole('status')).toContainText('Выберите непустой DOCX до 20 МБ.');
    await expect(page.getByRole('button',{name:'Оформить документ'})).toHaveCount(0);
    await expect(page.locator('.status .progress')).toHaveCount(0);
    await expect(page.getByRole('link',{name:'Скачать DOCX'})).toHaveCount(0);
  }
});

test('protected cover size warning is visible and the original form is not resized', async ({page},info) => {
  const input=info.outputPath('protected-label.docx');
  const output=info.outputPath('protected-result.docx');
  mkdirSync(dirname(input),{recursive:true});
  execFileSync('python3',['-c',[
    'from pathlib import Path',
    'import sys',
    'from tests.test_protected_cover_font_review import fixture,FORM',
    'Path(sys.argv[1]).write_bytes(fixture(FORM[0],10))',
  ].join('\n'),input]);
  await page.goto('/gost/');
  await page.getByLabel('Исходный документ').setInputFiles(input);
  const link=page.getByRole('link',{name:'Скачать DOCX'});
  await expect(link).toBeVisible({timeout:40000});
  await expect(page.locator('.output')).toContainText('Сложная вёрстка исходного титульного листа сохранена.');
  const ready=page.waitForEvent('download');await link.click();
  await (await ready).saveAs(output);
  execFileSync('python3',['-c',[
    'from pathlib import Path',
    'import sys',
    'from tests.test_protected_cover_font_review import labels, FORM',
    'original,result=[dict(labels(Path(f).read_bytes())) for f in sys.argv[1:]]',
    'assert result[FORM[0]] == original[FORM[0]] and result[FORM[0]][0][0]=="20"',
  ].join('\n'),input,output]);
});

test('replacing a file revokes the stale download and recalculates automatic contents', async ({page},info) => {
  await page.goto('/gost/');
  await page.evaluate(() => {
    const revoke=URL.revokeObjectURL;
    globalThis.revokedURLs=[];
    URL.revokeObjectURL = (url) => {
      globalThis.revokedURLs.push(url);
      return revoke.call(URL,url);
    };
  });
  const input=page.getByLabel('Исходный документ');
  const link=page.getByRole('link',{name:'Скачать DOCX'});
  let last;
  for (const enabled of [true,false]) {
    const source=fixture(info,false,enabled);
    await input.setInputFiles(source);
    if (last) {
      await expect.poll(() => page.evaluate(url => globalThis.revokedURLs.includes(url),last)).toBe(true);
    }
    await expect(link).toBeVisible({timeout:40_000});
    const href=await link.getAttribute('href');
    expect(href).not.toBe(last);
    last=href;
    const ready=page.waitForEvent('download');
    await link.click();
    const out=info.outputPath(enabled ? 'with-sources-heading.docx' : 'regular-notes.docx');
    const actual=await ready;
    expect(actual.suggestedFilename()).toBe((enabled?'options':'regular-notes')+'_fkgost-full16-next.docx');
    await actual.saveAs(out);
    execFileSync('python3',['-c',[
      'from pathlib import Path',
      'from engine_py.fkgost.opc import Package, W',
      'from engine_py.fkgost.fields import has_field',
      'from engine_py.fkgost.analyze import text',
      'import sys',
      'doc = Package(Path(sys.argv[1]).read_bytes()).document',
      'assert has_field(doc,"TOC")',
      'links = [text(h) for h in doc.getElementsByTagNameNS(W,"hyperlink")]',
      'assert ("Список литературы" in links) == (sys.argv[2] == "true"), links',
    ].join('\n'),out,String(enabled)]);
  }
});

test('replacing an input during export ignores a late worker result', async ({page},info) => {
  await page.goto('/gost/');
  // Hold a real export reply; the replacement uses the real worker and core.
  await page.evaluate(() => {
    window.Worker = class extends window.Worker {
      constructor(...args) {
        super(...args);
        this.addEventListener('message', event => {
          if (event.data.type !== 'export' || window.releaseExport) return;
          event.stopImmediatePropagation();
          window.releaseExport = () => this.dispatchEvent(new MessageEvent('message', {data:event.data}));
        }, true);
      }
    };
  });
  const input=page.getByLabel('Исходный документ');
  const link=page.getByRole('link',{name:'Скачать DOCX'});
  await input.setInputFiles(fixture(info));
  await page.waitForFunction(() => !!window.releaseExport, null, {timeout:40_000});
  await expect(link).toHaveCount(0);
  await input.setInputFiles(fixture(info,false,false));
  await page.evaluate(() => window.releaseExport());
  await expect(link).toHaveAttribute('download','regular-notes_fkgost-full16-next.docx',{timeout:40_000});
  const ready=page.waitForEvent('download');
  await link.click();
  const out=info.outputPath('after-replacement.docx');
  await (await ready).saveAs(out);
  execFileSync('python3',['-c',[
    'from pathlib import Path',
    'from engine_py.fkgost.opc import Package, W',
    'from engine_py.fkgost.fields import has_field',
    'from engine_py.fkgost.analyze import text',
    'import sys',
    'doc=Package(Path(sys.argv[1]).read_bytes()).document',
    'assert has_field(doc,"TOC")',
    'assert all(text(h) != "Список литературы" for h in doc.getElementsByTagNameNS(W,"hyperlink")), "stale report with the sources heading was delivered"',
  ].join('\n'),out]);
});
