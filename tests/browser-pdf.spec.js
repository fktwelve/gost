import { test, expect } from '@playwright/test';
import { execFileSync } from 'node:child_process';
import { mkdirSync } from 'node:fs';
import { dirname } from 'node:path';
const previewEnabled = process.env.VITE_ENABLE_PDF_PREVIEW === '1';
const previewPath = '/gost/';
function textPdf(complex = false, table = false, standaloneBottomCode = false) {
  const stream='BT /F1 14 Tf 50 750 Td (Test document 12.345) Tj ET\n'+(complex?'50 600 200 50 re S\n':'')+(table?'50 600 m 250 600 l 250 680 l 50 680 l h S\n150 600 m 150 680 l S\n50 640 m 250 640 l S\nBT /F1 12 Tf 60 655 Td (Name) Tj ET\nBT /F1 12 Tf 160 655 Td (Value) Tj ET\nBT /F1 12 Tf 60 615 Td (A) Tj ET\nBT /F1 12 Tf 160 615 Td (0.012) Tj ET\n':'')+(standaloneBottomCode?'BT /F1 12 Tf 294 27 Td (1) Tj ET\n':'');
  const objects=['<< /Type /Catalog /Pages 2 0 R >>','<< /Type /Pages /Kids [3 0 R] /Count 1 >>','<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>','<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',`<< /Length ${stream.length} >>\nstream\n${stream}endstream`];
  let body='%PDF-1.4\n',offsets=[0];for(let i=0;i<objects.length;i++){offsets.push(body.length);body+=`${i+1} 0 obj\n${objects[i]}\nendobj\n`;}
  const start=body.length;body+=`xref\n0 ${offsets.length}\n0000000000 65535 f \n`+offsets.slice(1).map(x=>String(x).padStart(10,'0')+' 00000 n \n').join('')+`trailer\n<< /Size ${offsets.length} /Root 1 0 R >>\nstartxref\n${start}\n%%EOF\n`;return Buffer.from(body);
}
test('static browser imports PDF and downloads editable DOCX without uploading', async ({page, baseURL},info) => {
  expect(new URL(baseURL).hostname).toBe('127.0.0.1');
  const unexpected=[];page.on('request',r=>{if(r.method()!=='GET'||!r.url().startsWith(baseURL+'/gost/'))unexpected.push(r.url());});
  test.skip(!previewEnabled, 'Requires a preview build: VITE_ENABLE_PDF_PREVIEW=1 npm run build');
  await page.goto(previewPath);
  await expect(page.getByLabel('Исходный документ')).toHaveAttribute('accept', /pdf/);await page.getByLabel('Исходный документ').setInputFiles({name:'report.pdf',mimeType:'application/pdf',buffer:textPdf()});
  const action=page.getByRole('button',{name:'Оформить документ'});await expect(action).toBeEnabled({timeout:40000});await action.click();
  const link=page.getByRole('link',{name:'Скачать DOCX'});await expect(link).toBeVisible({timeout:40000});const dl=page.waitForEvent('download');await link.click();const f=await dl;const out=info.outputPath('pdf-import.docx');mkdirSync(dirname(out),{recursive:true});await f.saveAs(out);
  execFileSync('python3',['-c','import zipfile,sys; z=zipfile.ZipFile(sys.argv[1]); assert z.testzip() is None; assert b"Test document 12.345" in z.read("word/document.xml")',out]);expect(unexpected).toEqual([]);
});

test('complex PDF is rejected rather than downloaded as page screenshots', async ({page}) => {
  test.skip(!previewEnabled, 'Requires a preview build: VITE_ENABLE_PDF_PREVIEW=1 npm run build');
  await page.goto(previewPath);
  await expect(page.getByLabel('Исходный документ')).toHaveAttribute('accept', /pdf/);
  await page.getByLabel('Исходный документ').setInputFiles({name:'complex.pdf',mimeType:'application/pdf',buffer:textPdf(true)});
  await expect(page.getByRole('status')).toContainText('сложная структура PDF',{timeout:40000});
  await expect(page.getByRole('link',{name:'Скачать DOCX'})).toHaveCount(0);
});

test('rectangular PDF grid yields an editable table with its original value', async ({page},info) => {
  test.skip(!previewEnabled, 'Requires a preview build: VITE_ENABLE_PDF_PREVIEW=1 npm run build');
  await page.goto(previewPath);
  await expect(page.getByLabel('Исходный документ')).toHaveAttribute('accept', /pdf/);
  await page.getByLabel('Исходный документ').setInputFiles({name:'table.pdf',mimeType:'application/pdf',buffer:textPdf(false,true)});
  const action=page.getByRole('button',{name:'Оформить документ'});await expect(action).toBeEnabled({timeout:40000});await action.click();
  const link=page.getByRole('link',{name:'Скачать DOCX'});await expect(link).toBeVisible({timeout:40000});const dl=page.waitForEvent('download');await link.click();const f=await dl;const out=info.outputPath('pdf-table.docx');mkdirSync(dirname(out),{recursive:true});await f.saveAs(out);
  execFileSync('python3',['-c','import zipfile,sys,xml.etree.ElementTree as E; z=zipfile.ZipFile(sys.argv[1]); assert z.testzip() is None; r=E.fromstring(z.read("word/document.xml")); n={"w":"http://schemas.openxmlformats.org/wordprocessingml/2006/main"}; t=r.findall(".//w:tbl",n); assert len(t)==1; assert len(t[0].findall("w:tr",n))==2; s=" ".join(x.text or "" for x in t[0].findall(".//w:t",n)); assert "0.012" in s or "0,012" in s',out]);
});

test('default build rejects PDF through picker and drop zone', async ({page}) => {
  test.skip(previewEnabled, 'Run this test against a default build without VITE_ENABLE_PDF_PREVIEW');
  await page.goto(previewPath);
  const input = page.getByLabel('Исходный документ');
  await expect(input).not.toHaveAttribute('accept', /pdf/);
  await input.setInputFiles({name:'report.pdf',mimeType:'application/pdf',buffer:textPdf()});
  await expect(page.getByRole('status')).toContainText('только DOCX');
  const dataTransfer = await page.evaluateHandle(() => {
    const data = new DataTransfer();
    data.items.add(new File(['%PDF-1.4'], 'report.pdf', { type:'application/pdf' }));
    return data;
  });
  await page.locator('.dropzone').dispatchEvent('drop', {dataTransfer});
  await expect(page.getByRole('status')).toContainText('только DOCX');
  await expect(page.getByRole('link',{name:'Скачать DOCX'})).toHaveCount(0);
});

for (const table of [false, true]) {
  test(`centered bottom code equal to page number is preserved (${table ? 'grid' : 'plain text'})`, async ({page},info) => {
    test.skip(!previewEnabled, 'Requires a preview build: VITE_ENABLE_PDF_PREVIEW=1 npm run build');
    await page.goto(previewPath);
    await page.getByLabel('Исходный документ').setInputFiles({
      name:'bottom-code.pdf',mimeType:'application/pdf',buffer:textPdf(false,table,true),
    });
    const action=page.getByRole('button',{name:'Оформить документ'});await expect(action).toBeEnabled({timeout:40000});await action.click();
    const link=page.getByRole('link',{name:'Скачать DOCX'});await expect(link).toBeVisible({timeout:40000});
    const dl=page.waitForEvent('download');await link.click();
    const out=info.outputPath('pdf-code.docx');mkdirSync(dirname(out),{recursive:true});await (await dl).saveAs(out);
    execFileSync('python3',['-c',
      'import zipfile,sys,xml.etree.ElementTree as E; r=E.fromstring(zipfile.ZipFile(sys.argv[1]).read("word/document.xml")); n={"w":"http://schemas.openxmlformats.org/wordprocessingml/2006/main"}; assert any("".join(x.text or "" for x in p.findall(".//w:t",n)).strip()=="1" for p in r.findall(".//w:body/w:p",n)), "bottom body code was discarded"',
      out]);
  });
}

test('ruled empty row and column survive the actual download',async ({page},info)=>{
  test.skip(!previewEnabled,'Local PDF preview only');
  const source=execFileSync('python3',['-c',[
    'import fitz,sys','d=fitz.open();p=d.new_page(width=595,height=842)',
    "p.insert_text((60,65),'Measured values')",
    'for x in (60,160,260,360):p.draw_line((x,100),(x,190))',
    'for y in (100,130,160,190):p.draw_line((60,y),(360,y))',
    "for x,y,s in [(70,120,'Code'),(270,120,'Value'),(70,180,'A'),(270,180,'004217')]:p.insert_text((x,y),s)",
    'sys.stdout.buffer.write(d.tobytes())'
  ].join('\n')]);
  await page.goto(previewPath);
  await page.getByLabel('Исходный документ').setInputFiles({name:'grid.pdf',mimeType:'application/pdf',buffer:source});
  await expect(page.getByRole('status')).not.toContainText('сложная структура PDF');
  const action=page.getByRole('button',{name:'Оформить документ'});
  await expect(action).toBeEnabled({timeout:20000});await action.click();
  const link=page.getByRole('link',{name:'Скачать DOCX'});
  await expect(link).toBeVisible({timeout:40000});
  const dl=page.waitForEvent('download');await link.click();
  const out=info.outputPath('sparse.docx');mkdirSync(dirname(out),{recursive:true});await (await dl).saveAs(out);
  execFileSync('python3',['-c',[
    'from docx import Document','import sys','d=Document(sys.argv[1])','assert len(d.tables)==1',
    'actual=[[c.text for c in r.cells] for r in d.tables[0].rows]',
    "assert actual==[['Code','','Value'],['','',''],['A','','004217']],actual"
  ].join('\n'),out]);
});

test('vertical cell heights and directions survive DOCX worker download',async ({page},info)=>{
  const input=info.outputPath('vertical-input.docx');
  const output=info.outputPath('vertical-output.docx');
  mkdirSync(dirname(input),{recursive:true});
  execFileSync('python3',['-B','-c',[
    'from pathlib import Path','import sys',
    'from tests.test_pdf_cell_geometry import grid',
    'from scripts.pdf_import import convert',
    'Path(sys.argv[1]).write_bytes(convert(grid())[0])'
  ].join('\n'),input]);
  await page.goto(previewPath);
  await page.getByLabel('Исходный документ').setInputFiles(input);
  const action=page.getByRole('button',{name:'Оформить документ'});
  await expect(action).toBeEnabled({timeout:40000});await action.click();
  const link=page.getByRole('link',{name:'Скачать DOCX'});
  await expect(link).toBeVisible({timeout:40000});
  const dl=page.waitForEvent('download');await link.click();
  await (await dl).saveAs(output);
  execFileSync('python3',['-B','-c',[
    'from docx import Document','import sys',
    'from tests.test_pdf_cell_geometry import directions',
    'doc=Document(sys.argv[1])','assert len(doc.tables)==1','t=doc.tables[0]',
    "assert directions(t)==[['btLr','tbRl',None],['tbRl','btLr',None]]",
    'assert [round(r.height.pt) if r.height else None for r in t.rows]==[130,130]',
    "assert [c.text for c in t.rows[1].cells]==['004217','004217','']"
  ].join('\n'),output]);
});

test('preview rejects unsupported vertical PDF instead of flattening cells',async ({page})=>{
  test.skip(!previewEnabled,'Local PDF preview only');
  const source=execFileSync('python3',['-B','-c',
    'from tests.test_pdf_cell_geometry import grid; import sys; sys.stdout.buffer.write(grid())']);
  await page.goto(previewPath);
  await page.getByLabel('Исходный документ').setInputFiles({name:'vertical.pdf',mimeType:'application/pdf',buffer:source});
  await expect(page.getByRole('status')).toContainText('сложная структура PDF',{timeout:40000});
  await expect(page.getByRole('link',{name:'Скачать DOCX'})).toHaveCount(0);
});

// Create actual PDF image XObjects rather than mocking the PDF.js operator list.
function illustratedPdf(mode = 'valid') {
  return execFileSync('python3', ['-B', '-c', [
    'import fitz, sys',
    'from io import BytesIO',
    'from PIL import Image, ImageDraw',
    'mode=sys.argv[1]; doc=fitz.open()',
    'for k in range(2):',
    ' p=doc.new_page(width=595,height=842)',
    " p.insert_font(fontname='fixture',fontbuffer=fitz.Font('tiro').buffer)",
    " p.insert_text((60,65),f'Измерения 004217: опыт {k+1}',fontname='fixture')",
    " image=Image.new('RGB',(480,180),'white')",
    " draw=ImageDraw.Draw(image);draw.rectangle((1,1,478,178),outline=(0,0,0),width=2)",
    " draw.line([(10,150),(200,20+40*k),(350,75),(460,30)],fill=(50,80+75*k,220),width=4)",
    " rect=fitz.Rect(90,115,490,265)",
    " if k and mode=='transparent':image.putalpha(128)",
    " if k and mode=='scan':rect=fitz.Rect(0,0,595,842)",
    " if k and mode=='clipped':rect=fitz.Rect(-20,115,380,265)",
    " s=BytesIO();image.save(s,'PNG')",
    " p.insert_image(rect,stream=s.getvalue(),keep_proportion=False,rotate=90 if k and mode=='rotated' else 0)",
    " if k and mode=='overlap':p.insert_text((100,150),'154700')",
    " if k and mode=='side':p.insert_text((12,150),'Side')",
    " if k and mode=='mask':p.draw_line((50,200),(555,300))",
    " if k and mode=='invisible':p.insert_text((150,400),'154700',render_mode=3)",
    " if k and mode=='clip':",
    "  p.wrap_contents(); stream=p.get_contents()[-1]; data=doc.xref_stream(stream)",
    "  doc.update_stream(stream,b'q 90 600 200 120 re W n '+data+b' Q')",
    " p.insert_text((100,300),f'Рисунок {k+1} – Проверка {k+1}',fontname='fixture')",
    " p.insert_text((60,365),f'Показание: 0,0012{k} м',fontname='fixture')",
    'sys.stdout.buffer.write(doc.tobytes())'
  ].join('\n'), mode]);
}

test('PDF figures stay local and preserve exact pixels, caption order and editable numbers', async ({page, baseURL}, info) => {
  test.skip(!previewEnabled,'Local PDF preview only');
  const source = illustratedPdf();
  const unexpected = [];
  page.on('request', request => {
    if(request.method() !== 'GET' || !request.url().startsWith(baseURL+'/gost/'))unexpected.push(request.method());
  });
  await page.setViewportSize({width:390,height:844});
  await page.goto(previewPath);
  await page.getByLabel('Исходный документ').setInputFiles({name:'figures.pdf',mimeType:'application/pdf',buffer:source});
  await expect(page.getByRole('status')).toContainText('рисунков: 2',{timeout:10000});
  const action=page.getByRole('button',{name:'Оформить документ'});
  await expect(action).toBeEnabled({timeout:40000}); await action.click();
  const link=page.getByRole('link',{name:'Скачать DOCX'});
  await expect(link).toBeVisible({timeout:40000});
  const pending=page.waitForEvent('download'); await link.click();
  const download=await pending; expect(download.suggestedFilename()).toMatch(/^figures.*\.docx$/i);
  const out=info.outputPath('pdf-illustrated.docx');
  mkdirSync(dirname(out),{recursive:true}); await download.saveAs(out);
  execFileSync('python3',['-B','-c',[
    'import fitz,sys,zipfile,io',
    'from PIL import Image',
    'from docx import Document',
    'from docx.oxml.ns import qn',
    'src=fitz.open(stream=sys.stdin.buffer.read(),filetype="pdf"); doc=Document(sys.argv[1])',
    'assert zipfile.ZipFile(sys.argv[1]).testzip() is None',
    'assert len(doc.inline_shapes)==len(src)==2',
    'text=[p.text for p in doc.paragraphs]',
    "figures=[j for j,p in enumerate(doc.paragraphs) if p._p.find('.//'+qn('w:drawing')) is not None]",
    'assert len(figures)==2',
    'last=-1',
    'for k,shape in enumerate(doc.inline_shapes):',
    " rid=shape._inline.find('.//'+qn('a:blip')).get(qn('r:embed'))",
    ' saved=Image.open(io.BytesIO(doc.part.related_parts[rid].blob)).convert("RGB")',
    " original=Image.open(io.BytesIO(src.extract_image(src[k].get_images()[0][0])['image'])).convert('RGB')",
    ' assert saved.size==original.size==(480,180) and saved.tobytes()==original.tobytes()',
    ' assert abs(shape.width/shape.height-8/3)<0.001',
    " assert all(shape._inline.get('dist'+a)=='0' for a in 'TBLR'), 'implicit picture padding changes margins'",
    " before=[j for j,v in enumerate(text) if f'Измерения 004217: опыт {k+1}' in v]",
    " caption=[j for j,v in enumerate(text) if f'Проверка {k+1}' in v]",
    " after=[j for j,v in enumerate(text) if f'Показание: 0,0012{k} м' in v]",
    " assert len(before)==len(caption)==len(after)==1 and last<before[0]<figures[k]<caption[0]<after[0],text",
    " assert f'Рисунок {k+1}' in text[caption[0]],text",
    " last=after[0]"
  ].join('\n'),out], {input:source});
  expect(unexpected).toEqual([]);
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth)).toBe(true);
});

test('unsafe image on page two blocks the entire PDF, no partial download', async ({page}) => {
  test.skip(!previewEnabled,'Local PDF preview only');
  for(const mode of ['transparent','scan','clipped','rotated','overlap','side','mask','invisible','clip']){
    await page.goto(previewPath+'?case='+mode);
    await page.getByLabel('Исходный документ').setInputFiles({name:'illustrated.pdf',mimeType:'application/pdf',buffer:illustratedPdf(mode)});
    await expect(page.getByRole('status'), mode).toContainText('Страница 2: сложная структура PDF',{timeout:10000});
    await expect(page.getByRole('button',{name:'Оформить документ'})).toBeDisabled();
    await expect(page.getByRole('link',{name:'Скачать DOCX'})).toHaveCount(0);
  }
});

test('unmapped PDF glyph between a letter and exponent cannot disappear into DOCX', async ({page}) => {
  test.skip(!previewEnabled,'Local PDF preview only');
  // U+0378 is unassigned. This embedded font emits glyph 0; PDF.js returns
  // U+0000. Deleting it would appear to produce a valid but different formula.
  const source=execFileSync('python3',['-B','-c',[
    'import fitz, sys',
    'd=fitz.open();p=d.new_page()',
    "p.insert_text((60,65),'Measured values')",
    'p=d.new_page()',
    "p.insert_font(fontname='fixture',fontbuffer=fitz.Font('tiro').buffer)",
    "p.insert_text((60,65),'Reading D\\u03785',fontname='fixture')",
    'sys.stdout.buffer.write(d.tobytes())'
  ].join('\n')]);
  await page.goto(previewPath);
  await page.getByLabel('Исходный документ').setInputFiles({name:'missing-glyph.pdf',mimeType:'application/pdf',buffer:source});
  await expect(page.getByRole('status')).toContainText('Страница 2: не удалось распознать символ',{timeout:10000});
  await expect(page.getByRole('button',{name:'Оформить документ'})).toBeDisabled();
  await expect(page.getByRole('link',{name:'Скачать DOCX'})).toHaveCount(0);
});
