import { test, expect } from '@playwright/test';
import { execFileSync } from 'node:child_process';
import { mkdirSync } from 'node:fs';
import { dirname } from 'node:path';
function textPdf(grid = false) {
  const stream = 'BT /F1 14 Tf 50 750 Td (Test document 12.345) Tj ET\n' + (grid ?
    '50 620 m 250 620 l 50 650 m 250 650 l 50 680 m 250 680 l 50 620 m 50 680 l 150 620 m 150 680 l 250 620 m 250 680 l S\n' +
    'BT /F1 12 Tf 60 660 Td (Column A) Tj 100 0 Td (Column B) Tj -100 -30 Td (Item C) Tj 100 0 Td (Item D) Tj ET\n' : '');
  const objects=['<< /Type /Catalog /Pages 2 0 R >>','<< /Type /Pages /Kids [3 0 R] /Count 1 >>','<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>','<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',`<< /Length ${stream.length} >>\nstream\n${stream}endstream`];
  let body='%PDF-1.4\n',offsets=[0];for(let i=0;i<objects.length;i++){offsets.push(body.length);body+=`${i+1} 0 obj\n${objects[i]}\nendobj\n`;}
  const start=body.length;body+=`xref\n0 ${offsets.length}\n0000000000 65535 f \n`+offsets.slice(1).map(x=>String(x).padStart(10,'0')+' 00000 n \n').join('')+`trailer\n<< /Size ${offsets.length} /Root 1 0 R >>\nstartxref\n${start}\n%%EOF\n`;return Buffer.from(body);
}
test('static browser imports PDF and downloads editable DOCX without uploading', async ({page},info) => {
  const unexpected=[];page.on('request',r=>{if(r.method()!=='GET'||!r.url().startsWith('http://127.0.0.1:4173/gost/'))unexpected.push(r.url());});
  await page.goto('/gost/');await page.getByLabel('Исходный документ').setInputFiles({name:'report.pdf',mimeType:'application/pdf',buffer:textPdf(true)});
  const action=page.getByRole('button',{name:'Оформить документ'});await expect(action).toBeEnabled({timeout:40000});await action.click();
  const link=page.getByRole('link',{name:'Скачать DOCX'});await expect(link).toBeVisible({timeout:40000});const dl=page.waitForEvent('download');await link.click();const f=await dl;const out=info.outputPath('pdf-import.docx');mkdirSync(dirname(out),{recursive:true});await f.saveAs(out);
  execFileSync('python3',['-c','import zipfile,sys; z=zipfile.ZipFile(sys.argv[1]); assert z.testzip() is None; xml=z.read("word/document.xml"); assert b"Test document 12.345" in xml; assert b"<w:tbl>" in xml and b"Item D" in xml',out]);expect(unexpected).toEqual([]);
});
