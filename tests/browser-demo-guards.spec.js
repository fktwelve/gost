import { test, expect } from '@playwright/test';
import { execFileSync } from 'node:child_process';
const enabled=process.env.VITE_ENABLE_PDF_DEMO==='1';
function fixture(mode) {
  return execFileSync('python3',['-c',[
    'import fitz,sys',
    'd=fitz.open();p=d.new_page(width=595,height=842)',
    "p.insert_text((60,65),'Measured values: 245.680')",
    'p=d.new_page(width=595,height=842)',
    "p.insert_text((60,65),'Setpoint: 31.52 MPa')",
    "label='Correction: 777.123';mode=sys.argv[1]",
    "if mode=='invisible': p.insert_text((60,110),label,render_mode=3)",
    "if mode=='alpha': p.insert_text((60,110),label,fill_opacity=0)",
    "if mode=='white': p.insert_text((60,110),label,color=(1,1,1))",
    "if mode=='layer': p.insert_text((60,110),label,oc=d.add_ocg('Optional',on=False))",
    "if mode=='note': p.add_freetext_annot((60,90,300,140),label,fontsize=13)",
    "if mode=='link': p.insert_link({'kind':fitz.LINK_URI,'from':fitz.Rect(60,50,180,69),'uri':'https://fixture.invalid/report'})",
    "if mode=='normal': p.insert_text((60,110),label)",
    'sys.stdout.buffer.write(d.tobytes())',
  ].join('\n'),mode]);
}
test('invisible correction and dropped link cannot alter the unlocked DOCX',async ({page,baseURL},info)=>{
  test.skip(!enabled,'Only the opt-in PDF demo build');
  const unexpected=[];
  page.on('request',r=>{
    if(/^https?:/.test(r.url())&&(r.method()!=='GET'||new URL(r.url()).origin!==new URL(baseURL).origin))unexpected.push(r.url());
  });
  const input=page.getByLabel('Исходный документ');
  const button=page.getByRole('button',{name:'Оформить документ'});
  const download=page.getByRole('link',{name:'Скачать DOCX'});
  for(const mode of ['invisible','alpha','white','layer','note','link']){
    await page.goto('/gost/#pdf-demo');
    await input.setInputFiles({name:mode+'.pdf',mimeType:'application/pdf',buffer:fixture(mode)});
    await expect(page.getByRole('status'),mode).toContainText(/Страница 2: сложная структура PDF/,{timeout:30_000});
    await expect(button).toBeDisabled();
    await expect(download).toHaveCount(0);
  }
  await input.setInputFiles({name:'visible.pdf',mimeType:'application/pdf',buffer:fixture('normal')});
  await expect(button).toBeEnabled({timeout:60_000});
  await button.click();
  await expect(download).toBeVisible({timeout:60_000});
  const ready=page.waitForEvent('download'); await download.click();
  const saved=await ready;const path=info.outputPath('visible-output.docx');await saved.saveAs(path);
  const fields=execFileSync('python3',['-c','import zipfile,sys; print(zipfile.ZipFile(sys.argv[1]).read("word/document.xml").decode())',path],{encoding:'utf8'});
  expect(fields).toContain('777.123');
  expect(fields).toContain('245.680');
  expect(unexpected).toEqual([]);
});

// Scientific scripts may be separate positioned PDF runs, not Unicode
// characters. The flat DOCX writer must not reorder them into another line.
function scriptPdf(kind) {
  return execFileSync('python3',['-B','-c',[
    'import fitz,sys',
    'kind=sys.argv[1]; d=fitz.open()',
    'd.new_page(width=595,height=842).insert_text((60,65),"Safe first page.")',
    'p=d.new_page(width=595,height=842)',
    'p.insert_text((60,65),"Measured surface: 7 m².",fontsize=14)',
    'def runs(x,y,parts):',
    '    placed=[]',
    '    for s,h,dy in parts:',
    '        placed.append(((x,y+dy),s,h)); x+=fitz.get_text_length(s,fontname="helv",fontsize=h)',
    '    for at,s,h in (reversed(placed) if kind=="reverse" else placed): p.insert_text(at,s,fontsize=h)',
    'if kind=="mixed": runs(60,100,[("Flow: 42 m",14,0),("3",8,-6),("/s; fluid H",14,0),("2",8,4),("O.",14,0)])',
    'if kind in ("superscript","reverse"): runs(60,100,[("Flow: 42 m",14,0),("3",8,-6)])',
    'if kind=="subscript": runs(60,100,[("Water H",14,0),("2",8,4),("O.",14,0)])',
    'if kind=="minimum": runs(60,100,[("Reading H",14,0),("2",8,1.2),("O.",14,0)])',
    'if kind=="outside": runs(60,100,[("Flow: 42 m",14,0),("3",8,-6)])',
    'if kind=="control":',
    '    runs(60,100,[("Code ",14,0),("004217",8,0)])',
    '    runs(60,140,[("Separate line",14,0),("27",8,20)])',
    'if kind in ("table","control","outside","frame"):',
    '    for x in (50,155,275): p.draw_line((x,200),(x,280),width=.7)',
    '    for y in (200,240,280): p.draw_line((50,y),(275,y),width=.7)',
    '    p.insert_text((59,225),"Name",fontsize=13);p.insert_text((165,225),"Value",fontsize=13)',
    '    if kind=="frame":',
    '        p.insert_text((154.3-fitz.get_text_length("7",fontname="helv",fontsize=14),265),"7",fontsize=14)',
    '        p.insert_text((155.7,260),"2",fontsize=8)',
    '    else: p.insert_text((59,265),"Reading",fontsize=13)',
    '    if kind=="table": runs(165,265,[("42 m",14,0),("3",8,-6)])',
    '    elif kind!="frame": p.insert_text((165,265),"004217",fontsize=8)',
    'sys.stdout.buffer.write(d.tobytes(no_new_id=True))',
  ].join('\n'),kind]);
}

for (const kind of ['mixed','superscript','subscript','reverse','minimum','table','outside']) {
  test('shifted PDF run blocks the entire download: '+kind,async ({page})=>{
    test.skip(!enabled,'Only the opt-in PDF demo build');
    const downloads=[];
    page.on('download',d=>downloads.push(d.suggestedFilename()));
    await page.goto('/gost/#pdf-demo');
    await page.getByLabel('Исходный документ').setInputFiles({
      name:'index.pdf',mimeType:'application/pdf',buffer:scriptPdf(kind),
    });
    const status=page.getByRole('status');
    await expect(status).toContainText(/Страница 2:|PDF:\s*2\s*стр/,{timeout:30_000});
    expect(await status.innerText()).toMatch(/Страница 2:.*индекс/);
    await expect(page.getByRole('button',{name:'Оформить документ'})).toBeDisabled();
    await expect(page.getByRole('link',{name:'Скачать DOCX'})).toHaveCount(0);
    expect(downloads).toEqual([]);
  });
}

test('native PDF Unicode units, same baseline, separate line and table digits survive',async ({page},info)=>{
  test.skip(!enabled,'Only the opt-in PDF demo build');
  await page.goto('/gost/#pdf-demo');
  await page.getByLabel('Исходный документ').setInputFiles({
    name:'control.pdf',mimeType:'application/pdf',buffer:scriptPdf('control'),
  });
  const button=page.getByRole('button',{name:'Оформить документ'});
  const link=page.getByRole('link',{name:'Скачать DOCX'});
  await expect(button).toBeEnabled({timeout:60_000}); await button.click();
  await expect(link).toBeVisible({timeout:60_000});
  const ready=page.waitForEvent('download');await link.click();
  const out=info.outputPath('control.docx');await (await ready).saveAs(out);
  execFileSync('python3',['-B','-c',[
    'import sys,zipfile',
    'from docx import Document',
    'with zipfile.ZipFile(sys.argv[1]) as z: assert z.testzip() is None',
    'd=Document(sys.argv[1]); paragraphs=[p.text.strip() for p in d.paragraphs if p.text.strip()]',
    'assert paragraphs.count("Safe first page.")==1, paragraphs',
    'assert paragraphs.count("Measured surface: 7 m².")==1, paragraphs',
    'assert sum(p.replace(" ","")=="Code004217" for p in paragraphs)==1, paragraphs',
    'assert paragraphs.count("Separate line")==paragraphs.count("27")==1, paragraphs',
    'assert paragraphs.index("Separate line")<paragraphs.index("27"), paragraphs',
    'assert len(d.tables)==1',
    'assert [[c.text for c in r.cells] for r in d.tables[0].rows]==[["Name","Value"],["Reading","004217"]]',
  ].join('\n'),out]);
});

test('numeric cells 1.4 pt apart across a border are separate measurements',async ({page},info)=>{
  test.skip(!enabled,'Only the opt-in PDF demo build');
  await page.goto('/gost/#pdf-demo');
  await page.getByLabel('Исходный документ').setInputFiles({
    name:'frame.pdf',mimeType:'application/pdf',buffer:scriptPdf('frame'),
  });
  const button=page.getByRole('button',{name:'Оформить документ'});
  const link=page.getByRole('link',{name:'Скачать DOCX'});
  await expect(button).toBeEnabled({timeout:60_000}); await button.click();
  await expect(link).toBeVisible({timeout:60_000});
  const ready=page.waitForEvent('download');await link.click();
  const out=info.outputPath('frame.docx');await (await ready).saveAs(out);
  execFileSync('python3',['-B','-c',[
    'import sys,zipfile',
    'from docx import Document',
    'with zipfile.ZipFile(sys.argv[1]) as z: assert z.testzip() is None',
    'd=Document(sys.argv[1]); paragraphs=[p.text.strip() for p in d.paragraphs if p.text.strip()]',
    'assert paragraphs.count("Safe first page.")==1, paragraphs',
    'assert paragraphs.count("Measured surface: 7 m².")==1, paragraphs',
    'assert len(d.tables)==1',
    'assert [[c.text for c in r.cells] for r in d.tables[0].rows]==[["Name","Value"],["7","2"]]',
  ].join('\n'),out]);
});

// A PDF stores the baseline independently of its font size. An editable
// number can have a smaller sign, prefix or suffix, even in reverse paint
// order. Never sort these adjacent runs by the top of their bounding boxes.
test('mixed-size signs and decimals remain exact inside editable cells',async ({page},info)=>{
  test.skip(!enabled,'Only the opt-in PDF demo build');
  const source=execFileSync('python3',['-B','-c',[
    'import fitz,sys',
    'd=fitz.open();p=d.new_page(width=595,height=842)',
    "p.insert_text((60,65),'Measured values')",
    'for x in (50,155,300): p.draw_line((x,200),(x,400),width=.7)',
    'for y in range(200,401,40): p.draw_line((50,y),(300,y),width=.7)',
    "p.insert_text((59,225),'Name',fontsize=13); p.insert_text((165,225),'Value',fontsize=13)",
    "for i,parts in enumerate([[('-',9),('245.89',14)],[('12.',9),('345',14)],[('245.',14),('89',9)],[('0',8),('.',14),('0012',10)]]):",
    "    y=265+40*i; p.insert_text((59,y),'Reading '+str(i),fontsize=13)",
    '    x=165; runs=[]',
    '    for text,h in parts:',
    "        runs.append((x,text,h));x+=fitz.get_text_length(text,fontname='helv',fontsize=h)",
    '    for x,text,h in (reversed(runs) if i==3 else runs): p.insert_text((x,y),text,fontsize=h)',
    'sys.stdout.buffer.write(d.tobytes(no_new_id=True))',
  ].join('\n')]);
  await page.goto('/gost/#pdf-demo');
  await page.getByLabel('Исходный документ').setInputFiles({name:'values.pdf',mimeType:'application/pdf',buffer:source});
  const button=page.getByRole('button',{name:'Оформить документ'});
  const link=page.getByRole('link',{name:'Скачать DOCX'});
  await expect(button).toBeEnabled({timeout:60_000}); await button.click();
  await expect(link).toBeVisible({timeout:60_000});
  const ready=page.waitForEvent('download');await link.click();
  const out=info.outputPath('numbers.docx');await (await ready).saveAs(out);
  const actual=execFileSync('python3',['-B','-c',[
    'import sys,json,zipfile',
    'from docx import Document',
    'with zipfile.ZipFile(sys.argv[1]) as z: assert z.testzip() is None',
    'd=Document(sys.argv[1]); assert len(d.tables)==1',
    'print(json.dumps([[c.text for c in r.cells] for r in d.tables[0].rows]))',
  ].join('\n'),out],{encoding:'utf8'});
  expect(JSON.parse(actual)).toEqual([['Name','Value'],['Reading 0','-245.89'],['Reading 1','12.345'],['Reading 2','245.89'],['Reading 3','0.0012']]);
});

// A PDF can hide a correction under opaque paint, or keep an entire
// supplementary file outside any page. Neither belongs in a plain DOCX.
function ambiguousPdf(kind) {
  return execFileSync('python3',['-B','-c',[
    'import fitz,sys',
    'kind=sys.argv[1]; d=fitz.open()',
    'd.new_page(width=595,height=842).insert_text((60,65),"Safe first page.")',
    'p=d.new_page(width=595,height=842)',
    "p.insert_text((60,65),'Measured values: 245.680')",
    "if kind=='attachment': d.embfile_add('data.csv',b'Pressure;777.123')",
    "if kind in ('mask','background','stroke'):",
    '    for x in (50,155,275): p.draw_line((x,200),(x,280),width=.7)',
    '    for y in (200,240,280): p.draw_line((50,y),(275,y),width=.7)',
    "    p.insert_text((59,225),'Name',fontsize=13); p.insert_text((165,225),'Value',fontsize=13)",
    "    p.insert_text((59,265),'Reading',fontsize=13); p.insert_text((165,265),'777.123',fontsize=13)",
    "    if kind=='mask': p.draw_rect(fitz.Rect(160,245,245,275),color=None,fill=(1,1,1))",
    "    if kind=='stroke': p.draw_line((160,260),(245,260),color=(1,1,1),width=25)",
    "    if kind=='background': p.draw_rect(fitz.Rect(60,300,300,320),color=None,fill=(1,1,1))",
    "    if kind!='background': assert min(p.get_pixmap(clip=fitz.Rect(160,245,245,275)).samples)==255",
    "if kind in ('same','gap','small'):",
    "    x=60",
    "    for s,h,dy,g in [('Water H',14,0,0),('2',14 if kind=='same' else 8,1 if kind=='small' else 4,2.1 if kind=='gap' else 0),('O.',14,0,0)]:",
    "        x+=g; p.insert_text((x,110+dy),s,fontsize=h); x+=fitz.get_text_length(s,fontname='helv',fontsize=h)",
    "if kind=='overprint':",
    "    for x in (60,60.1): p.insert_text((x,110),'Correction: 777.123',fontsize=13)",
    "if kind=='columns':",
    "    p.insert_text((60,110),'Inlet: 41 kPa',fontsize=13);p.insert_text((350,110),'Outlet: 73 kPa',fontsize=13)",
    'sys.stdout.buffer.write(d.tobytes(no_new_id=True))',
  ].join('\n'),kind]);
}

test('masks, duplicate ink, shifted units and attachments never leak into a partial DOCX',async ({page},info)=>{
  test.skip(!enabled,'Only the opt-in PDF demo build');
  const input=page.getByLabel('Исходный документ');
  const button=page.getByRole('button',{name:'Оформить документ'});
  const link=page.getByRole('link',{name:'Скачать DOCX'});
  const status=page.getByRole('status');
  const downloads=[];
  page.on('download',d=>downloads.push(d.suggestedFilename()));
  for(const kind of ['mask','stroke','same','gap','small','overprint','columns','attachment']){
    await page.goto('/gost/?case='+kind+'#pdf-demo');
    await input.setInputFiles({name:kind+'.pdf',mimeType:'application/pdf',buffer:ambiguousPdf(kind)});
    await expect(status,kind).toContainText(/Страница 2:|вложен|PDF:\s*2\s*стр/,{timeout:30_000});
    expect(await status.innerText(),kind).toMatch(kind==='attachment'?/вложен/:/Страница 2: сложная структура PDF/);
    await expect(button).toBeDisabled();
    await expect(link).toHaveCount(0);
    expect(downloads).toEqual([]);
  }
  // An unrelated white background is not a mask over the value.
  await input.setInputFiles({name:'unmasked.pdf',mimeType:'application/pdf',buffer:ambiguousPdf('background')});
  await expect(button).toBeEnabled({timeout:60_000}); await button.click();
  await expect(link).toBeVisible({timeout:60_000});
  const ready=page.waitForEvent('download');await link.click();
  const out=info.outputPath('unmasked.docx');await (await ready).saveAs(out);
  execFileSync('python3',['-B','-c',[
    'from docx import Document',
    'import sys;d=Document(sys.argv[1])',
    'assert len(d.tables)==1 and d.tables[0].cell(1,1).text=="777.123"',
    'assert sum(p.text=="Safe first page." for p in d.paragraphs)==1',
  ].join('\n'),out]);
});
