import { test, expect } from '@playwright/test';
import { execFileSync } from 'node:child_process';
import { mkdirSync } from 'node:fs';
import { dirname } from 'node:path';
import { PDFDocument, StandardFonts, clipEvenOdd, closePath, degrees, endPath, lineTo, moveTo, rectangle, rgb } from 'pdf-lib';

const enabled = process.env.VITE_ENABLE_PDF_DEMO === '1';
const copyOnly = process.env.VITE_PDF_COPY_ONLY === '1';
const number = '0.012';
const pdfBody = 'Reference pressure ' + number + ' MPa, sample 004217.';
const docxBody = 'Source DOCX control AB-0273 at 3.141 MPa.';
const pdfType='application/pdf';
const docxType='application/vnd.openxmlformats-officedocument.wordprocessingml.document';
const app='/gost/';
const mode = (page,text) => page.getByRole('tab',{name:text,exact:true});
const input = page => page.getByLabel('Исходный документ');
const link = page => page.getByRole('link',{name:'Скачать DOCX'});
const doc = () => execFileSync('python3',['-c',[
  'from docx import Document','from io import BytesIO','import sys',
  'd=Document()','d.add_heading("Measurements",1)',
  'd.add_paragraph('+JSON.stringify(docxBody)+')','b=BytesIO();d.save(b);sys.stdout.buffer.write(b.getvalue())',
].join('\n')]);
async function pdf(unsupported=false) {
  const d=await PDFDocument.create();
  const font=await d.embedFont(StandardFonts.Helvetica);
  d.addPage([595,842]).drawText(pdfBody,{x:60,y:744,size:13,font});
  if(unsupported){
    const p=d.addPage([595,842]);
    p.drawText('An otherwise valid second page',{x:60,y:744,size:13,font});
    p.setRotation(degrees(90));
  }
  return Buffer.from(await d.save({useObjectStreams:false}));
}
async function download(page, info, base, expected) {
  const uploadedAt=performance.now();
  await expect(link(page)).toBeVisible({timeout:60_000});
  const ready=page.waitForEvent('download');
  await link(page).click();
  const saved=await ready; const producedAt=performance.now(); const path=info.outputPath(base+'.docx');
  expect(saved.suggestedFilename()).toMatch(/\.docx$/i);
  mkdirSync(dirname(path),{recursive:true});await saved.saveAs(path);
  execFileSync('python3',['-c',[
    'from docx import Document','from zipfile import ZipFile','import json,sys',
    'p=sys.argv[1]; d=Document(p); expected=sys.argv[2]',
    'with ZipFile(p) as z: assert z.testzip() is None',
    'assert sum(expected in p.text for p in d.paragraphs)==1',
    's=d.sections[0]',
    'expected_margins=json.load(open("profiles/default.json"))["margins_twips"]',
    'for k in ["left","right","top","bottom"]: assert abs(getattr(s,k+"_margin").twips-expected_margins[k]) <= 1',
    'assert s.different_first_page_header_footer',
  ].join('\n'),path,expected]);
  return {awaitDownloadMs:Math.round(producedAt-uploadedAt)};
}
function bytes(name,mimeType,buffer){return {name,mimeType,buffer};}

test('demo separates file types, downloads exact editable content in each tab, and resets on browser history',async ({page,baseURL},info)=>{
  test.skip(!enabled,'Only the opt-in PDF demo build');
  const unexpected=[];
  page.on('request',req=>{
    const url=req.url();
    if(!/^https?:/.test(url))return;
    if(req.method()!=='GET'||new URL(url).origin!==new URL(baseURL).origin)unexpected.push(req.method()+' '+url);
  });
  await page.setViewportSize({width:390,height:844});
  await page.goto(app);
  const a=mode(page,'DOCX'); const b=mode(page,'Попробовать PDF');
  const file=input(page);
  await expect(a).toHaveAttribute('aria-selected','true');
  await expect(file).toHaveAttribute('accept',/\.docx/);
  await expect(file).not.toHaveAttribute('accept',/\.pdf/i);
  await file.setInputFiles(bytes('wrong.pdf',pdfType,await pdf()));
  await expect(page.getByRole('status')).toContainText(/DOCX/i);
  await expect(link(page)).toHaveCount(0);
  const sourceBytes=doc();
  const startDocx=performance.now();
  await file.setInputFiles(bytes('source.docx',docxType,sourceBytes));
  const docxTimed=await download(page,info,'main-docx',docxBody);
  const docxTotalMs=Math.round(performance.now()-startDocx);

  // The keyboard, role semantics and later history navigation operate the
  // same route; old docx analysis/download must not survive the change.
  await a.focus(); await page.keyboard.press('ArrowRight');
  await expect(b).toBeFocused();
  await expect(b).toHaveAttribute('aria-selected','true');
  await expect(page).toHaveURL(/#pdf-demo$/);
  await expect(page.getByRole('tabpanel')).toHaveCount(1);
  await expect(page.getByText('Демо-версия',{exact:false}).first()).toBeVisible();
  await expect(file).toHaveAttribute('accept',/\.pdf/);
  await expect(file).not.toHaveAttribute('accept',/\.docx/i);
  await expect(link(page)).toHaveCount(0);
  await expect(page.getByRole('button',{name:'Оформить документ'})).toHaveCount(0);
  await file.setInputFiles(bytes('wrong.docx',docxType,doc()));
  await expect(page.getByRole('status')).toContainText(/PDF/i);
  await expect(page.getByRole('button',{name:'Оформить документ'})).toHaveCount(0);
  const pdfBytes=await pdf();
  const startPdf=performance.now();
  await file.setInputFiles(bytes('input.pdf',pdfType,pdfBytes));
  const pdfTimed=await download(page,info,'demo-pdf',pdfBody);
  const pdfTotalMs=Math.round(performance.now()-startPdf);
  const benchmark={engine:info.project.name,docx:{bytes:sourceBytes.length,totalMs:docxTotalMs,...docxTimed},
    pdfDemo:{bytes:pdfBytes.length,totalMs:pdfTotalMs,...pdfTimed},
    description:'From setting a one-page fixture to verified local DOCX download; browser cache warm for the second tab'};
  await info.attach('timings',{body:JSON.stringify(benchmark),contentType:'application/json'});
  console.log('DEMO_TIMINGS '+JSON.stringify(benchmark));

  await a.click();
  await expect(a).toHaveAttribute('aria-selected','true');
  await expect(link(page)).toHaveCount(0);
  await expect(page.getByRole('button',{name:'Оформить документ'})).toHaveCount(0);
  await page.goBack();
  await expect(b).toHaveAttribute('aria-selected','true');
  await expect(link(page)).toHaveCount(0);
  await expect(page.getByRole('button',{name:'Оформить документ'})).toHaveCount(0);
  expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(391);
  expect(unexpected).toEqual([]);
});

test('direct link never downloads a partial preview on an unsupported second page',async ({page})=>{
  test.skip(!enabled,'Only the opt-in PDF demo build');
  await page.goto(app+'#pdf-demo');
  await expect(mode(page,'Попробовать PDF')).toHaveAttribute('aria-selected','true');
  await expect(input(page)).toHaveAttribute('accept',/\.pdf/);
  await input(page).setInputFiles(bytes('partial-not-allowed.pdf',pdfType,await pdf(true)));
  await expect(page.getByRole('status')).toContainText(/страница\s+2/i,{timeout:60_000});
  await expect(page.getByRole('button',{name:'Оформить документ'})).toHaveCount(0);
  await expect(link(page)).toHaveCount(0);
});

test('default build cannot turn on PDF via a demo URL fragment',async ({page})=>{
  test.skip(enabled,'Only the ordinary DOCX build');
  await page.goto(app+'#pdf-demo');
  await expect(page.getByRole('tab')).toHaveCount(0);
  await expect(page.getByRole('heading',{name:'Оформление отчётов Word'})).toBeVisible();
  await expect(page.locator('main')).not.toContainText(/PDF/i);
  await expect(input(page)).not.toHaveAttribute('accept',/\.pdf/);
  await input(page).setInputFiles(bytes('report.pdf',pdfType,await pdf()));
  await expect(page.getByRole('status')).toContainText(/только DOCX/i);
  await expect(link(page)).toHaveCount(0);
});

test('a refused editable PDF can be saved as a complete Word page copy', async ({page, baseURL}, info) => {
  test.skip(!enabled, 'Only the opt-in PDF demo build');
  const unexpected = [];
  page.on('request', request => {
    if (/^https?:/.test(request.url()) &&
        (request.method() !== 'GET' || new URL(request.url()).origin !== new URL(baseURL).origin)) {
      unexpected.push(request.url());
    }
  });
  await page.goto(app + '#pdf-demo');
  await input(page).setInputFiles(bytes('rotated.pdf', pdfType, await pdf(true)));
  if (!copyOnly) {
    await expect(page.getByRole('status')).toContainText('Страница 2: сложная структура PDF');
    await expect(link(page)).toHaveCount(0);
    await page.getByRole('button', {name:'Создать копию страниц в Word'}).click();
  }
  await expect(page.getByRole('status')).toContainText('Страницы сохранены как изображения');
  await expect(link(page)).toHaveCount(0);
  const download = page.waitForEvent('download');
  await page.getByRole('link', {name:'Скачать копию DOCX'}).click();
  const result = await download;
  expect(result.suggestedFilename()).toBe('rotated_копия-страниц.docx');
  const output = info.outputPath('page-copy.docx');
  mkdirSync(dirname(output), {recursive:true});
  await result.saveAs(output);
  execFileSync('python3', ['-c', [
    'from docx import Document',
    'from docx.oxml.ns import qn',
    'from zipfile import ZipFile',
    'import sys',
    'doc=Document(sys.argv[1])',
    'with ZipFile(sys.argv[1]) as archive:',
    ' assert archive.testzip() is None',
    ' assert len([n for n in archive.namelist() if n.startswith("word/media/") and n.endswith(".png")]) == 2',
    'anchors = doc._element.xpath(".//wp:anchor")',
    'assert len(anchors) == len(doc.sections) == 2',
    'first, second = doc.sections',
    'assert first.page_width < first.page_height and second.page_width > second.page_height',
    'assert all(not p.text.strip() for p in doc.paragraphs)',
    'for shape, section in zip(anchors, doc.sections):',
    ' for axis in ("H", "V"):',
    '  position, = shape.xpath(f"./wp:position{axis}")',
    '  assert position.get("relativeFrom") == "page"',
    '  assert position.find(qn("wp:posOffset")).text == "0"',
    ' extent, = shape.xpath("./wp:extent")',
    ' assert 0 <= section.page_width - int(extent.get("cx")) < 635',
    ' assert 0 <= section.page_height - int(extent.get("cy")) < 635',
  ].join('\n'), output]);
  expect(unexpected).toEqual([]);
});

// Reset is intentionally an empty hidden live-region, not a visible blank box.
// This covers an error before switching away and returning with browser history.
test('PDF refusal does not reappear after leaving and returning by history', async ({page})=>{
  test.skip(!enabled,'Only the opt-in PDF demo build');
  await page.goto(app+'#pdf-demo');
  await input(page).setInputFiles(bytes('bad-second-page.pdf',pdfType,await pdf(true)));
  const status=page.locator('.status');
  await expect(status).toContainText(/страница\s+2/i,{timeout:60_000});
  await expect(link(page)).toHaveCount(0);
  await mode(page,'DOCX').click();
  await expect(status).toHaveText('');
  await expect(status).toBeHidden();
  await page.goBack();
  await expect(mode(page,'Попробовать PDF')).toHaveAttribute('aria-selected','true');
  await expect(status).toHaveCount(1);
  await expect(status).toHaveText('');
  await expect(status).toBeHidden();
  await expect(page.getByRole('button',{name:'Оформить документ'})).toHaveCount(0);
  await expect(link(page)).toHaveCount(0);
});

test('PDF demo does not concatenate staggered columns on page two', async ({page})=>{
  test.skip(!enabled,'Only the opt-in PDF demo build');
  const source = await PDFDocument.create(), font = await source.embedFont(StandardFonts.Helvetica);
  source.addPage([595,842]).drawText('First page: reference 004217.', {x:55,y:747,size:12,font});
  const p=source.addPage([595,842]);
  const rows=[
    ['Inlet length: 002.850 m','Outlet pressure: 073.250 kPa'],
    ['Inlet pressure: 041.125 kPa','Outlet length: 071.500 m'],
    ['Inlet value: +0.052','Outlet value: -0.001'],
  ];
  for (const [i, pair] of rows.entries()) {
    p.drawText(pair[0], {x:55,y:745-i*28,size:12,font});
    p.drawText(pair[1], {x:322,y:731-i*28,size:12,font});
  }
  await page.goto(app+'#pdf-demo');
  await input(page).setInputFiles(bytes('staggered.pdf',pdfType,Buffer.from(await source.save({useObjectStreams:false}))));
  await expect(page.getByRole('status')).toContainText(/страница\s+2/i,{timeout:60_000});
  await expect(page.getByRole('button',{name:'Оформить документ'})).toHaveCount(0);
  await expect(link(page)).toHaveCount(0);
});

test('whole-page rectangle is accepted, but partial/complex clips and masks still block Word', async ({page},info)=>{
  test.skip(!enabled,'Only the opt-in PDF demo build');
  for(const kind of ['page','inset','hole','self_crossing','later_mask']){
    const doc=await PDFDocument.create(), font=await doc.embedFont(StandardFonts.Helvetica);
    const p=doc.addPage([595,842]);
    const initial=kind==='self_crossing'
      ?[moveTo(0,.03),lineTo(594.97,841.99),lineTo(594.97,.03),lineTo(0,841.99),closePath()]
      :[rectangle(0,.03,594.97,kind==='inset'?682:841.96)];
    if(kind==='hole')initial.push(rectangle(50,720,400,49));
    p.pushOperators(...initial,clipEvenOdd(),endPath());
    p.drawText('Original pressure: 12.345 MPa, sample 004217.',{x:60,y:745,size:12,font});
    p.drawText('Independent control: 073.250 kPa.',{x:60,y:630,size:12,font});
    if(kind==='later_mask')p.drawRectangle({x:56,y:733,width:385,height:31,color:rgb(1,1,1)});
    await page.goto(app+'#pdf-demo');
    await input(page).setInputFiles(bytes(kind+'.pdf',pdfType,Buffer.from(await doc.save({useObjectStreams:false}))));
    if(kind==='page'){
      await download(page,info,'writer-like-page-clip','Original pressure: 12.345 MPa, sample 004217.');
    }else{
      await expect(page.getByRole('status')).toContainText(/страница\s+1/i,{timeout:60_000});
      await expect(page.getByRole('button',{name:'Оформить документ'})).toHaveCount(0);
      await expect(link(page)).toHaveCount(0);
    }
  }
});
