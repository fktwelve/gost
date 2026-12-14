import { test, expect } from '@playwright/test';
import { execFileSync } from 'node:child_process';
import { mkdirSync } from 'node:fs';
import { dirname } from 'node:path';
const previewEnabled = process.env.VITE_ENABLE_PDF_PREVIEW === '1';
const previewPath = '/gost/';
function textPdf(complex = false, table = false) {
  const stream='BT /F1 14 Tf 50 750 Td (Test document 12.345) Tj ET\n'+(complex?'50 600 200 50 re S\n':'')+(table?'50 600 m 250 600 l 250 680 l 50 680 l h S\n150 600 m 150 680 l S\n50 640 m 250 640 l S\nBT /F1 12 Tf 60 655 Td (Name) Tj ET\nBT /F1 12 Tf 160 655 Td (Value) Tj ET\nBT /F1 12 Tf 60 615 Td (A) Tj ET\nBT /F1 12 Tf 160 615 Td (0.012) Tj ET\n':'');
  const objects=['<< /Type /Catalog /Pages 2 0 R >>','<< /Type /Pages /Kids [3 0 R] /Count 1 >>','<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>','<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',`<< /Length ${stream.length} >>\nstream\n${stream}endstream`];
  let body='%PDF-1.4\n',offsets=[0];for(let i=0;i<objects.length;i++){offsets.push(body.length);body+=`${i+1} 0 obj\n${objects[i]}\nendobj\n`;}
  const start=body.length;body+=`xref\n0 ${offsets.length}\n0000000000 65535 f \n`+offsets.slice(1).map(x=>String(x).padStart(10,'0')+' 00000 n \n').join('')+`trailer\n<< /Size ${offsets.length} /Root 1 0 R >>\nstartxref\n${start}\n%%EOF\n`;return Buffer.from(body);
}
test('static browser imports PDF and downloads editable DOCX without uploading', async ({page},info) => {
  const unexpected=[];page.on('request',r=>{if(r.method()!=='GET'||!r.url().startsWith('http://127.0.0.1:4173/gost/'))unexpected.push(r.url());});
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
