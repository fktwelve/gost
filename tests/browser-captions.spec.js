import { test, expect } from '@playwright/test';
import { execFileSync } from 'node:child_process';
import { mkdirSync } from 'node:fs';
import { dirname } from 'node:path';

test('a detached figure caption joins its own image while the explanatory prose is retained', async ({page},info) => {
  const input=info.outputPath('caption-source.docx');
  const output=info.outputPath('caption-result.docx');
  mkdirSync(dirname(input),{recursive:true});
  execFileSync('python3',['-c',[
    'from pathlib import Path',
    'import sys',
    'from tests.test_caption_relocation_evidence import doc_picture_fixture',
    "Path(sys.argv[1]).write_bytes(doc_picture_fixture(['Вводное описание.',(180,20,20),'Порядок измерений описан отдельно.','Рисунок 1 – Схема установки','Отдельное пояснение.']))",
  ].join('\n'),input]);
  await page.goto('/gost/');
  await page.getByLabel('Исходный документ').setInputFiles(input);
  const action=page.getByRole('button',{name:'Оформить документ'});
  await expect(action).toBeEnabled({timeout:30000});
  await action.click();
  const link=page.getByRole('link',{name:'Скачать DOCX'});
  await expect(link).toBeVisible({timeout:30000});
  const ready=page.waitForEvent('download');await link.click();
  await (await ready).saveAs(output);
  execFileSync('python3',['-c',[
    'from pathlib import Path',
    'import sys',
    'from engine_py.fkgost.acceptance import compare,Package,body,visible_text',
    'from engine_py.fkgost.opc import W,children',
    'a,b=[Package(Path(x).read_bytes()) for x in sys.argv[1:3]]',
    'e=compare(a,b); assert e["status"]=="PASS" and e["verified_caption_relocations"]==1, e',
    'lines=[visible_text(n) for n in children(body(b),W,"p")]',
    'assert lines.index("Рисунок 1 – Схема установки") < lines.index("Порядок измерений описан отдельно.")',
    'assert lines.count("Порядок измерений описан отдельно.")==1',
  ].join('\n'),input,output]);
});

test('a comparative table reuses its verified source label in the downloaded DOCX', async ({page},info) => {
  const input=info.outputPath('comparison.docx');
  const output=info.outputPath('comparison-result.docx');
  mkdirSync(dirname(input),{recursive:true});
  execFileSync('python3',['-c',[
    'from pathlib import Path',
    'import sys',
    'from tests.test_comparison_table_caption import make, sample',
    "Path(sys.argv[1]).write_bytes(make(sample('Сравнение нагрева и охлаждения', 'Нагрев', 'Охлаждение')))",
  ].join('\n'),input]);
  await page.goto('/gost/');
  await page.getByLabel('Исходный документ').setInputFiles(input);
  const action=page.getByRole('button',{name:'Оформить документ'});
  await expect(action).toBeEnabled({timeout:30000});
  await action.click();
  const link=page.getByRole('link',{name:'Скачать DOCX'});
  await expect(link).toBeVisible({timeout:30000});
  const ready=page.waitForEvent('download');await link.click();
  await (await ready).saveAs(output);
  execFileSync('python3',['-c',[
    'from pathlib import Path',
    'import sys',
    'from engine_py.fkgost.acceptance import compare, Package, body, tables',
    'from engine_py.fkgost.analyze import text',
    'from engine_py.fkgost.fields import has_field',
    'from tests.test_comparison_table_caption import captions',
    'a,b=[Path(x).read_bytes() for x in sys.argv[1:3]]',
    'assert tables(Package(a))==tables(Package(b))',
    'assert compare(a,b)["status"]=="PASS"',
    'rows=captions(b); assert len(rows)==1 and has_field(rows[0],"SEQ")',
    'assert text(rows[0])=="Таблица 1 – Сравнение нагрева и охлаждения:"',
    'assert text(body(Package(b))).count("Сравнение нагрева и охлаждения:")==1',
  ].join('\n'),input,output]);
});

for (const bare of [false,true]) test((bare ? 'number-only table caption' : 'placeholder table caption') + ' remains REVIEW after re-upload',async ({page},info)=>{
  const input=info.outputPath('numbers.docx');
  execFileSync('python3',['-c',[
    'from pathlib import Path','import sys',
    'from tests.test_comparison_table_caption import make, p, table',
    "Path(sys.argv[1]).write_bytes(make(p('Материалы.')+(p('Таблица 1') if sys.argv[2]=='bare' else '')+table([['Код'],['004217']])))",
  ].join('\n'),input,bare?'bare':'placeholder']);
  let source=input;
  for (const n of [1,2]) {
    const output=info.outputPath('copy'+n+'.docx');
    await page.goto('/gost/');
    await page.getByLabel('Исходный документ').setInputFiles(source);
    const action=page.getByRole('button',{name:'Оформить документ'});
    await expect(action).toBeEnabled({timeout:60000});await action.click();
    const link=page.getByRole('link',{name:'Скачать DOCX'});
    await expect(link).toBeVisible({timeout:60000});
    await expect(page.getByText(/Таблицы № 1: добавьте/).first()).toBeAttached();
    const ready=page.waitForEvent('download');await link.click();
    await (await ready).saveAs(output);
    execFileSync('python3',['-c',[
      'from pathlib import Path','import sys',
      'from tests.test_comparison_table_caption import captions,text,compare,tables,Package',
      'a,b=[Path(x).read_bytes() for x in sys.argv[1:3]]',
      'assert tables(Package(a))==tables(Package(b))',
      'assert [text(n) for n in captions(b)]==[sys.argv[3]]',
      'assert compare(a,b)["status"]=="REVIEW"',
    ].join('\n'),source,output,bare?'Таблица 1':'Таблица 1 – [Название таблицы]']);
    source=output;
  }
});

test('a missing table target cannot become a generated REF on re-upload', async ({page},info) => {
  let source = info.outputPath('missing-target.docx');
  mkdirSync(dirname(source), { recursive: true });
  execFileSync('python3', ['-c', [
    'from pathlib import Path',
    'import sys',
    'from tests.test_comparison_table_caption import make,p,table',
    "Path(sys.argv[1]).write_bytes(make(p('См. таблицу 1.')+table([['Время'],['60']])))",
  ].join('\n'), source]);
  for (const n of [1,2]) {
    const output = info.outputPath('round'+n+'.docx');
    await page.goto('/gost/');
    await page.getByLabel('Исходный документ').setInputFiles(source);
    const action = page.getByRole('button', {name:'Оформить документ'});
    await expect(action).toBeEnabled({timeout:30000});
    await action.click();
    const link = page.getByRole('link', {name:'Скачать DOCX'});
    await expect(link).toBeVisible({timeout:30000});
    await expect(page.getByText(/Таблицы № 2: добавьте/).first()).toBeAttached();
    await expect(page.getByText(/Неоднозначные номера и ссылки сохранены/).first()).toBeAttached();
    const ready = page.waitForEvent('download');
    await link.click();
    await (await ready).saveAs(output);
    execFileSync('python3', ['-c', [
      'from pathlib import Path',
      'import sys',
      'from tests.test_comparison_table_caption import captions,text,compare,tables,Package',
      'from engine_py.fkgost.fields import field_instructions',
      'a,b=[Path(x).read_bytes() for x in sys.argv[1:3]]',
      'assert tables(Package(a))==tables(Package(b))',
      'assert [text(n) for n in captions(b)]==["Таблица 2 – [Название таблицы]"]',
      'assert compare(a,b)["status"]=="REVIEW"',
      'assert "См. таблицу 1." in text(Package(b).document)',
      'assert not any(c.strip().startswith("REF ") for c in field_instructions(Package(b).document))',
    ].join('\n'), source, output]);
    source = output;
  }
});

test('a tab before a fixed signature does not hide a missing font size', async ({page},info) => {
  const input = info.outputPath('protected-signature.docx');
  const output = info.outputPath('protected-result.docx');
  mkdirSync(dirname(input), {recursive:true});
  execFileSync('python3',['-c',[
    'from pathlib import Path',
    'from io import BytesIO',
    'from docx import Document',
    'import sys',
    'from tests.test_protected_cover_font_review import fixture, ASSESSMENT',
    'd=Document(BytesIO(fixture()))',
    'p=next(p for p in d.paragraphs if p.text==ASSESSMENT)',
    'p.insert_paragraph_before().add_run("\\t"+"_"*54)',
    'd.save(sys.argv[1])',
  ].join('\n'),input]);
  await page.goto('/gost/');
  await page.getByLabel('Исходный документ').setInputFiles(input);
  const action=page.getByRole('button',{name:'Оформить документ'});
  await expect(action).toBeEnabled({timeout:40000});
  await action.click();
  const link=page.getByRole('link',{name:'Скачать DOCX'});
  await expect(link).toBeVisible({timeout:40000});
  await expect(page.locator('.output')).toContainText('Требуется проверка изменений');
  await expect(page.locator('.output')).toContainText('Титульный лист требует проверки');
  const ready=page.waitForEvent('download');await link.click();
  await (await ready).saveAs(output);
  execFileSync('python3',['-c',[
    'from pathlib import Path',
    'import sys',
    'from tests.test_protected_cover_font_review import labels, CODE, compare',
    'a,b=[Path(f).read_bytes() for f in sys.argv[1:]]',
    'line="\\t"+"_"*54',
    'assert dict(labels(b))[line] == dict(labels(a))[line]',
    'assert [x["code"] for x in compare(a,b)["issues"]]==[CODE]',
  ].join('\n'),input,output]);
});

test('the full chapter number survives download, diagnostics and re-upload', async ({page},info) => {
  let source = info.outputPath('chapter.docx');
  mkdirSync(dirname(source), {recursive:true});
  execFileSync('python3', ['-c', [
    'from pathlib import Path',
    'import sys',
    'from tests.test_unresolved_table_reference import make, p, grid',
    "Path(sys.argv[1]).write_bytes(make(p('См. таблицу 7.2.') + p('Таблица 7.2 – Давление') + grid() + p('Проверка.') + p('Таблица 7.3') + grid()))",
  ].join('\n'), source]);
  for (const n of [1,2]) {
    const output = info.outputPath('chapter-result' + n + '.docx');
    await page.goto('/gost/');
    await page.getByLabel('Исходный документ').setInputFiles(source);
    const action = page.getByRole('button', {name:'Оформить документ'});
    await expect(action).toBeEnabled({timeout:30000});
    await action.click();
    const link = page.getByRole('link', {name:'Скачать DOCX'});
    await expect(link).toBeVisible({timeout:30000});
    await expect(page.locator('.output')).toContainText('Составные номера таблиц и рисунков сохранены');
    await expect(page.locator('.output')).toContainText('Таблицы № 7.3: добавьте названия');
    const ready = page.waitForEvent('download');
    await link.click();
    await (await ready).saveAs(output);
    execFileSync('python3', ['-c', [
      'from pathlib import Path',
      'import sys',
      'from tests.test_compound_caption_ids import lines, compare, tables, Package, field_instructions',
      'a,b = [Path(x).read_bytes() for x in sys.argv[1:3]]',
      'assert tables(Package(a)) == tables(Package(b))',
      'assert compare(a,b)["status"] == "REVIEW"',
      'assert lines(b).count("Таблица 7.2 – Давление") == 1',
      'assert all(lines(b).count(t) == 1 for t in ("См. таблицу 7.2.", "Таблица 7.3"))',
      'assert not any("FKTable" in code for code in field_instructions(Package(b).document))',
    ].join('\n'), source, output]);
    source = output;
  }
});
