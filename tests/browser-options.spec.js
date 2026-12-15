import { test, expect } from '@playwright/test';
import { execFileSync } from 'node:child_process';
import { mkdirSync } from 'node:fs';
import { dirname } from 'node:path';

function fixture(info, withCover=false) {
  const point = info.outputPath(withCover?'with-cover.docx':'options.docx');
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
    'd.add_heading("Список литературы",1)',
    'd.add_paragraph("Проверочный источник. Москва, 2019.")',
    'd.save(sys.argv[1])',
  ].join('\n'), point]);
  return point;
}

for (const existing of [false,true]) test(`only DOCX input and ${existing?'the original cover':'an editable blank cover'} in the actual download`, async ({page},info) => {
  const input=fixture(info,existing);
  await page.goto('/gost/');
  await page.getByText('Титульный лист',{exact:true}).click();
  await expect(page.getByRole('button',{name:/Загрузить настройки титульника|Сохранить настройки титульника/})).toHaveCount(0);
  await expect(page.getByLabel('Шаблон титульного листа')).toHaveCount(0);
  await page.getByLabel('Исходный документ').setInputFiles(input);
  const action=page.getByRole('button',{name:'Оформить документ'});
  await expect(action).toBeEnabled({timeout:40000});
  if (existing) await expect(page.getByText('Титульный лист взят из исходного файла.',{exact:true})).toBeVisible();
  else await expect(page.getByText(/добавим шаблон/)).toBeVisible();
  await action.click();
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
    existing ? 'city="Москва, 2019";header=("УЧЕБНЫЙ УНИВЕРСИТЕТ",)'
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

test('settings, heading override and bibliography approval reach a downloaded document', async ({page},info) => {
  const input = fixture(info);
  await page.goto('/gost/');
  await page.getByLabel('Исходный документ').setInputFiles(input);
  const action=page.getByRole('button',{name:'Оформить документ'});
  await expect(action).toBeEnabled({timeout:30000});
  await page.getByText('Что оформить',{exact:true}).click();
  await expect(page.getByLabel('Уровни содержания')).toBeVisible();
  await page.getByLabel('Уровни содержания').selectOption('2');
  await page.getByLabel('Автоматическое содержание').uncheck();
  await expect(page.getByLabel('Уровни содержания')).toHaveCount(0);
  await page.getByText('Проверить заголовки').click();
  await page.getByLabel('Показать обычные абзацы').check();
  const candidate=page.locator('li').filter({hasText:'Проверочный абзац для назначения роли.'});
  await candidate.getByRole('combobox').selectOption('unnumbered_heading');
  await page.getByText('Проверить список литературы').click();
  await page.getByRole('combobox',{name:/Тип источника/}).first().selectOption('book');
  await page.getByLabel('Название',{exact:true}).fill('Проверенная учебная книга');
  await page.getByLabel('Авторы',{exact:true}).fill('Иванов И. И.');
  await page.getByLabel('Издатель',{exact:true}).fill('Учебное издательство');
  const scope=page.locator('.source-entry').first();
  await scope.getByLabel('Город',{exact:true}).fill('Москва');
  await scope.getByLabel('Год',{exact:true}).fill('2026');
  await action.click();
  const link=page.getByRole('link',{name:'Скачать DOCX'});
  await expect(link).toBeVisible({timeout:30000});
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
    await expect(page.getByRole('button',{name:'Оформить документ'})).toBeDisabled();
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
    'from tests.test_protected_cover_font_review import labels, FORM',
    'original,result=[dict(labels(Path(f).read_bytes())) for f in sys.argv[1:]]',
    'assert result[FORM[0]] == original[FORM[0]] and result[FORM[0]][0][0]=="20"',
  ].join('\n'),input,output]);
});

test('editing export settings revokes the stale download and applies the new settings', async ({page},info) => {
  await page.goto('/gost/');
  await page.getByLabel('Исходный документ').setInputFiles(fixture(info));
  const format = page.getByRole('button', {name:'Оформить документ'});
  const link = page.getByRole('link', {name:'Скачать DOCX'});
  await expect(format).toBeEnabled({timeout:40_000});
  await page.getByText('Что оформить',{exact:true}).click();
  const toc = page.getByLabel('Автоматическое содержание');
  await expect(toc).toBeChecked();
  for (const enabled of [true,false]) {
    if (!enabled) {
      await toc.uncheck();
      await expect(link).toHaveCount(0);
      await expect(format).toBeEnabled();
    }
    await format.click();
    await expect(link).toBeVisible({timeout:40_000});
    const ready = page.waitForEvent('download');
    await link.click();
    const out = info.outputPath(enabled ? 'with-toc.docx' : 'without-toc.docx');
    await (await ready).saveAs(out);
    execFileSync('python3',['-c',[
      'from pathlib import Path',
      'from engine_py.fkgost.opc import Package',
      'from engine_py.fkgost.fields import has_field',
      'import sys',
      'doc = Package(Path(sys.argv[1]).read_bytes()).document',
      'assert bool(has_field(doc,"TOC")) == (sys.argv[2] == "true")',
    ].join('\n'),out,String(enabled)]);
  }
});

test('editing settings during export ignores a late worker result', async ({page},info) => {
  await page.goto('/gost/');
  // Hold the first real export reply, not the underlying analysis or output.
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
  await page.getByLabel('Исходный документ').setInputFiles(fixture(info));
  const format = page.getByRole('button', {name:'Оформить документ'});
  const link = page.getByRole('link', {name:'Скачать DOCX'});
  await expect(format).toBeEnabled({timeout:40_000});
  await page.getByText('Что оформить',{exact:true}).click();
  await format.click();
  await page.waitForFunction(() => !!window.releaseExport, null, {timeout:40_000});
  await expect(format).toBeDisabled();
  await page.getByLabel('Автоматическое содержание').uncheck();
  await page.evaluate(() => window.releaseExport());
  await expect(format).toBeEnabled();
  await expect(link).toHaveCount(0);
});
