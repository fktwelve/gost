import { test, expect } from '@playwright/test';
import { execFileSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { mkdirSync, readFileSync } from 'node:fs';
import { dirname } from 'node:path';
import { setTimeout as delay } from 'node:timers/promises';
import { PDFDocument, StandardFonts } from 'pdf-lib';

const enabled = process.env.VITE_ENABLE_PDF_DEMO === '1';

test('independent PDF imports download byte-identical editable DOCX', async ({page, baseURL}, info) => {
  test.skip(!enabled, 'Only the opt-in PDF demo build');
  const pdf = await PDFDocument.create();
  const font = await pdf.embedFont(StandardFonts.Helvetica);
  const p = pdf.addPage([595, 842]);
  const draw = (text,x,y) => p.drawText(text,{x,y,size:12,font});
  draw('Control sample 004217',60,745);
  for (const x of [60,160,260]) p.drawLine({start:{x,y:620},end:{x,y:690},thickness:1});
  for (const y of [620,655,690]) p.drawLine({start:{x:60,y},end:{x:260,y},thickness:1});
  draw('Code',70,668); draw('Value',170,668); draw('004217',70,633); draw('-245.89',170,633);
  const buffer = Buffer.from(await pdf.save({useObjectStreams:false}));
  const external=[], errors=[];
  page.on('pageerror', e => errors.push(String(e)));
  await page.context().route('**/*', route => {
    const req = route.request(), url = new URL(req.url());
    if (url.origin === new URL(baseURL).origin && req.method() === 'GET') return route.continue();
    external.push(req.url()); return route.abort();
  });

  const files=[], started=[];
  for (let i=0; i<2; i++) {
    // JSZip's DOS timestamps have two-second granularity, so ensure fresh
    // imports on opposite ticks. Re-clicking an existing download is not a test.
    if (i) await delay(2200);
    if (i) await page.goto('about:blank');
    await page.goto('/gost/#pdf-demo');
    const input=page.getByLabel('Исходный документ');
    const format=page.getByRole('button',{name:'Оформить документ'});
    const link=page.getByRole('link',{name:'Скачать DOCX'});
    await expect(link).toHaveCount(0);
    started.push(Date.now());
    await input.setInputFiles({name:'zip-repeat.pdf', mimeType:'application/pdf', buffer});
    await expect(page.getByRole('status')).toContainText(/PDF: 1 стр.;.*таблиц: 1/,{timeout:60_000});
    await expect(format).toBeEnabled({timeout:60_000});
    await format.click();
    await expect(link).toBeVisible({timeout:60_000});
    const pending=page.waitForEvent('download');
    await link.click();
    const saved=info.outputPath(`pdf-repeat-${i}.docx`);
    mkdirSync(dirname(saved),{recursive:true});
    await (await pending).saveAs(saved);
    files.push(saved);
  }
  expect(started[1]-started[0]).toBeGreaterThan(2000);
  expect(external).toEqual([]); expect(errors).toEqual([]);
  execFileSync('python3',['-B','-c',[
    'from zipfile import ZipFile',
    'from docx import Document',
    'import sys',
    'a,b=map(ZipFile,sys.argv[1:])',
    'assert a.testzip() is None and b.testzip() is None',
    'assert a.namelist()==b.namelist()',
    'assert all(a.read(n)==b.read(n) for n in a.namelist())',
    'for name in sys.argv[1:]:',
    '  d=Document(name)',
    '  assert sum(p.text=="Control sample 004217" for p in d.paragraphs)==1',
    '  assert len(d.tables)==1',
    '  actual=[[c.text for c in r.cells] for r in d.tables[0].rows]',
    '  assert actual==[["Code","Value"],["004217","-245.89"]],actual',
  ].join('\n'),...files]);
  const bytes=files.map(f=>readFileSync(f));
  const sha=bytes.map(b=>createHash('sha256').update(b).digest('hex'));
  console.log('PDF_REPEAT '+JSON.stringify({inputGapMs:started[1]-started[0],sha256:sha}));
  expect(bytes[0].equals(bytes[1]),'Independent downloads differ despite identical, checked DOCX parts').toBe(true);
});
