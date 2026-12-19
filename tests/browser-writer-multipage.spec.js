import { test, expect } from '@playwright/test';
import { execFileSync } from 'node:child_process';
import { copyFileSync, existsSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

const enabled=process.env.VITE_ENABLE_PDF_DEMO==='1';
const diagnostics=process.env.FKGOST_WRITER_DIAGNOSTICS==='1';
test('classic Writer continuation requires one global table and all visibly proven cells',async ({page,baseURL},info)=>{
  test.skip(!enabled,'Only the opt-in PDF demo build');
  // Writer is a test dependency, never a service used by the browser app.
  test.setTimeout(300_000);
  const dir=mkdtempSync(join(tmpdir(),'fkgost-writer-regression-'));
  const allDownloads=[],external=[],errors=[],writerDiagnostics=[];
  let phase='fixture';
  if(diagnostics)page.on('console',message=>{
    const text=message.text();
    if(message.type()==='warning' && text.startsWith('WRITER_MULTI_HOLD '))
      writerDiagnostics.push({phase,text});
  });
  page.on('download',d=>allDownloads.push(d.suggestedFilename()));
  page.on('pageerror',e=>errors.push(String(e)));
  await page.context().route('**/*',r=>{
    const q=r.request();
    if(q.method()==='GET'&&new URL(q.url()).origin===new URL(baseURL).origin)return r.continue();
    external.push(q.url());return r.abort();
  });
  const input=page.getByLabel('Исходный документ'),
    download=page.getByRole('link',{name:'Скачать DOCX'}),status=page.getByRole('status');
  try{
    execFileSync('python3',['-B','tests/writer_multipage_fixture.py',dir],{timeout:95_000});
    await page.goto('/gost/#pdf-demo');
    for(const n of ['two','missing']){
      phase=n;
      await input.setInputFiles(join(dir,n+'.pdf'));
      await expect(status,n).toContainText(/Страница [1-9]: сложная структура PDF/,{timeout:60_000});
      await expect(page.getByRole('button',{name:'Оформить документ'})).toHaveCount(0);await expect(download).toHaveCount(0);
      expect(allDownloads).toEqual([]);
    }
    phase='normal';
    await input.setInputFiles(join(dir,'normal.pdf'));
    await expect(status).toContainText(/PDF: 2 стр.;.*таблиц: 1/,{timeout:60_000});
    await expect(download).toBeVisible({timeout:180_000});
    const next=page.waitForEvent('download');await download.click();
    const saved=info.outputPath('writer-multipage.docx');
    await (await next).saveAs(saved);
    execFileSync('python3',['-B','-c',[
      'from docx import Document',
      'from zipfile import ZipFile',
      'from docx.oxml.ns import qn',
      'import sys',
      's,r=map(Document,sys.argv[1:])',
      'extract=lambda t:[[c.text for c in row.cells]for row in t.rows]',
      'expected=extract(s.tables[0]);assert len(expected)==43 and len(expected[0])==3',
      'actual=[]; seen=False; seq=[]',
      'for el in r.element.body:',
      '    if el.tag==qn("w:tbl"):',
      '        assert seen;seq.append("TABLE")',
      '    elif el.tag==qn("w:p"):',
      '        text="".join(x.text or "" for x in el.iter(qn("w:t")))',
      '        if text=="Москва, [год]":seen=True;continue',
      '        if seen and text:seq.append(text)',
      'for i,table in enumerate(r.tables):',
      '    assert table.rows[0]._tr.xpath("./w:trPr/w:tblHeader")',
      '    rows=extract(table);assert rows[0]==expected[0];actual.extend(rows[i>0:])',
      'assert actual==expected',
      'prose=[p.text for p in s.paragraphs if p.text];assert len(prose)==3',
      'assert seq==["Содержание"]+prose[:2]+["TABLE"]+["Продолжение таблицы 1","TABLE"]*(len(r.tables)-1)+prose[2:],seq',
      'with ZipFile(sys.argv[2]) as z:assert z.testzip() is None',
    ].join('\n'),join(dir,'normal.docx'),saved]);
    expect(allDownloads).toHaveLength(1);
    expect(external).toEqual([]);expect(errors).toEqual([]);
  }catch(error){
    if(diagnostics){
      try{
        if(writerDiagnostics.length)
          console.error('WRITER_MULTI_HOLD_DIAGNOSTICS',JSON.stringify(writerDiagnostics));
        // Only this test's synthesized input may be copied, never a user upload.
        const fixture=join(dir,'normal.pdf');
        if(existsSync(fixture))
          copyFileSync(fixture,info.outputPath('synthetic-writer-normal.pdf'));
        writeFileSync(info.outputPath('writer-diagnostics.json'),JSON.stringify({
          project:info.project.name,phase,writerDiagnostics,
        },null,2));
      }catch{} // Keep the original assertion/error even if diagnostics cannot be saved.
    }
    throw error;
  }finally{rmSync(dir,{recursive:true,force:true});}
});
