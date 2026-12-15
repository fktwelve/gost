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

// Emit the relevant tagged Writer paint sequence without installing Writer.
// The .10 pt inset exceeds the original .08 pt path. The file is generated
// anew by the same test for every browser; no private or checked-in PDF.
function writerInset(kind) {
  return execFileSync('python3',['-B','-c',[
    'import fitz,sys',
    'kind=sys.argv[1]; d=fitz.open()',
    'p=d.new_page(width=612,height=792)',
    'p.insert_text((60,65),"Safe first page.")',
    'p=d.new_page(width=612,height=792); q=p.xref',
    'def obj(s="<<>>"):',
    '    i=d.get_new_xref();d.update_object(i,s);return i',
    'font=obj("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")',
    'image=obj("<< /Type /XObject /Subtype /Image /ColorSpace /DeviceRGB /Width 160 /Height 96 /BitsPerComponent 8 >>")',
    'rgb=bytearray([255]*(160*96*3))',
    'for y in range(10,83):',
    '    for x in range(18,115):',
    '        if (x+y)%11>1: rgb[(y*160+x)*3:(y*160+x)*3+3]=bytes((24+y,63+x,183))',
    'if kind=="ink": rgb[240:243]=bytes((220,40,0))',
    'd.update_stream(image,bytes(rgb))',
    'resources=obj(f"<< /Font << /F1 {font} 0 R >> /XObject << /Im1 {image} 0 R >> >>")',
    'contents=obj(); st=obj(); parent=obj(); doc=obj(); a=obj(); pp=obj(); f=obj(); b=obj()',
    'd.xref_set_key(q,"Resources",f"{resources} 0 R");d.xref_set_key(q,"Contents",f"{contents} 0 R");d.xref_set_key(q,"StructParents","0")',
    'd.xref_set_key(d.pdf_catalog(),"MarkInfo","<< /Marked true >>");d.xref_set_key(d.pdf_catalog(),"StructTreeRoot",f"{st} 0 R")',
    'd.update_object(st,f"<< /Type /StructTreeRoot /ParentTree {parent} 0 R /RoleMap << /Standard /P >> /K [{doc} 0 R] >>")',
    'd.update_object(parent,f"<< /Nums [0 [{a} 0 R {f} 0 R {b} 0 R]] >>")',
    'd.update_object(doc,f"<< /Type /StructElem /S /Document /P {st} 0 R /Pg {q} 0 R /K [{a} 0 R {pp} 0 R {b} 0 R] >>")',
    'for e,index in ((a,0),(b,2)): d.update_object(e,f"<< /Type /StructElem /S /Standard /P {doc} 0 R /Pg {q} 0 R /K [{index}] >>")',
    'd.update_object(pp,f"<< /Type /StructElem /S /Standard /P {doc} 0 R /Pg {q} 0 R /K [{f} 0 R] >>")',
    'd.update_object(f,f"<< /Type /StructElem /S /Figure /P {pp} 0 R /Pg {q} 0 R /A << /O /Layout /BBox [99.05 475.55 459.05 691.55] >> /K [1] >>")',
    'clip={"outward":"98.94 475.6 360.01 215.85","crop":"99.1 475.6 359.85 213","opaque":"99.1 475.6 359.85 215.85"}.get(kind,"99.1 475.6 359.85 215.85")',
    'mask="q 1 1 1 rg 200 500 25 30 re f Q\\n" if kind=="opaque" else ""',
    'ops=f"""0.1 w',
    '/Artifact BMC',
    'q 0 0.028 611.972 791.972 re W* n',
    'EMC',
    '/Standard <</MCID 0>> BDC',
    'q 0 0 0 rg BT 70 740 Td /F1 14 Tf (Before the image 004217.) Tj ET Q',
    'EMC',
    '/Figure <</MCID 1>> BDC',
    'Q q {clip} re W* n',
    'q 360 0 0 216 99.05 475.55 cm /Im1 Do Q',
    '{mask}EMC',
    '/Standard <</MCID 2>> BDC',
    'Q q 0 0.028 611.972 791.972 re W* n',
    'q 0 0 0 rg BT 70 430 Td /F1 14 Tf (After the image -00.125.) Tj ET Q',
    'EMC',
    'Q"""',
    'd.update_stream(contents,ops.encode())',
    'sys.stdout.buffer.write(d.tobytes(no_new_id=True))',
  ].join('\n'),kind]);
}

test('tagged Writer subpixel clip needs a fully proved white image perimeter',async ({page,baseURL},info)=>{
  test.skip(!enabled,'Only the opt-in PDF demo build');
  const input=page.getByLabel('Исходный документ');
  const status=page.getByRole('status');
  const button=page.getByRole('button',{name:'Оформить документ'});
  const link=page.getByRole('link',{name:'Скачать DOCX'});
  const downloads=[];
  const unexpected=[];
  page.on('download',d=>downloads.push(d.suggestedFilename()));
  page.on('request',r=>{
    if(/^https?:/.test(r.url())&&(r.method()!=='GET'||new URL(r.url()).origin!==new URL(baseURL).origin))unexpected.push(r.url());
  });
  await page.goto('/gost/#pdf-demo');
  for(const kind of ['ink','outward','crop','opaque']){
    await input.setInputFiles({name:kind+'.pdf',mimeType:'application/pdf',buffer:writerInset(kind)});
    await expect(status,kind).toContainText(/Страница 2: сложная структура PDF/,{timeout:30_000});
    await expect(button).toBeDisabled();
    await expect(link).toHaveCount(0);
    expect(downloads).toEqual([]);
  }
  await input.setInputFiles({name:'white-padding.pdf',mimeType:'application/pdf',buffer:writerInset('white')});
  await expect(status).toContainText(/PDF: 2 стр.;.*рисунков: 1/,{timeout:30_000});
  await expect(button).toBeEnabled({timeout:60_000});
  await button.click();
  await expect(link).toBeVisible({timeout:60_000});
  const ready=page.waitForEvent('download');await link.click();
  const saved=info.outputPath('white-padding.docx');await (await ready).saveAs(saved);
  execFileSync('python3',['-B','-c',[
    'import fitz,sys,zipfile',
    'from docx import Document',
    'with zipfile.ZipFile(sys.argv[1]) as z: assert z.testzip() is None',
    'd=Document(sys.argv[1]); after=False; seq=[]',
    'for p in d.paragraphs:',
    '    if p.text=="Москва, [год]": after=True;continue',
    '    if not after: continue',
    '    if p.text: seq.append(p.text)',
    '    if p._p.xpath(".//w:drawing"): seq.append("IMAGE")',
    'assert seq==["Safe first page.","Before the image 004217.","IMAGE","After the image -00.125."], seq',
    'assert len(d.inline_shapes)==1',
    'pic=d.inline_shapes[0]; rel=pic._inline.graphic.graphicData.pic.blipFill.blip.embed',
    'pixels=fitz.Pixmap(d.part.related_parts[rel].blob)',
    'assert (pixels.width,pixels.height)==(160,96) and pixels.n in (3,4)',
    'rgb=pixels.samples',
    'if pixels.n==4:',
    '    assert rgb[3::4]==b"\\xff"*(160*96)',
    '    rgb=bytes(c for i,c in enumerate(rgb) if i%4!=3)',
    'expected=bytes(k for y in range(96) for x in range(160) for k in ((24+y,63+x,183) if 10<=y<83 and 18<=x<115 and (x+y)%11>1 else (255,255,255)))',
    'assert rgb==expected',
  ].join('\n'),saved]);
  expect(downloads).toHaveLength(1);
  expect(unexpected).toEqual([]);
});

// Writer's first paragraph immediately below the grid may overlap the
// bottom rule in em-square geometry only. Model both tags and real paint.
function writerGridAfter(kind) {
  return execFileSync('python3',['-B','-c',String.raw`import fitz, sys
kind=sys.argv[1]
pdf=fitz.open()
page=pdf.new_page(width=612,height=792)
page.insert_text((60,65),'Measured page one.')
page=pdf.new_page(width=612,height=792); pg=page.xref
def obj(s="<<>>"):
    x=pdf.get_new_xref(); pdf.update_object(x,s); return x
def refs(ids): return ' '.join(f'{v} 0 R' for v in ids)
def struct(i,role,parent,k):
    pdf.update_object(i, f'<< /Type /StructElem /S /{role} /P {parent} 0 R /Pg {pg} 0 R /K [{k}] >>')
fontInfo=obj('<< /Type /FontDescriptor /FontName /Helvetica /Flags 32 /Ascent 890 /Descent -216 /CapHeight 720 /StemV 80 /FontBBox [-166 -225 1000 931] /ItalicAngle 0 >>')
font=obj(f'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /FontDescriptor {fontInfo} 0 R >>')
content,st,pt,doc,table=[obj()for _ in range(5)]
fields=[obj()for _ in range(6)]
pdf.xref_set_key(pg,"Resources",f"<< /Font << /F1 {font} 0 R >> >>")
pdf.xref_set_key(pg,"Contents",f"{content} 0 R")
if kind!='untagged':
    pdf.xref_set_key(pg,"StructParents","0")
    pdf.xref_set_key(pdf.pdf_catalog(),"MarkInfo","<< /Marked true >>")
    pdf.xref_set_key(pdf.pdf_catalog(),"StructTreeRoot",f"{st} 0 R")
pdf.update_object(st,f"<< /Type /StructTreeRoot /ParentTree {pt} 0 R /RoleMap << /Standard /P >> /K [{doc} 0 R] >>")
pdf.update_object(pt,f"<< /Nums [0 [{refs(fields)}]] >>")
struct(doc,'Document',st,refs([fields[0],table,fields[5]]))
rows=[obj(),obj()]
struct(table,'Table',doc,refs(rows))
for index in (0,5):struct(fields[index],'Standard',doc,str(index))
for r,row in enumerate(rows):
    cells=[obj(),obj()]
    struct(row,'TR',table,refs(cells))
    for c,cell in enumerate(cells):
        j=1+2*r+c
        if kind=='misordered'and r==1:j=7-j
        struct(cell,'TD',row,refs([fields[j]]));struct(fields[j],'Standard',cell,str(j))
ops=['0.1 w /Artifact BMC q 0 0.028 611.972 791.972 re W* n EMC']
def write(i,x,y,label):
    ops.append(f'/Standard <</MCID {i}>> BDC q 0 0 0 rg BT {x} {y} Td /F1 14 Tf ({label}) Tj ET Q EMC')
write(0,70,742,'Readings before grid.')
write(1,70,695,'Station');write(2,240,695,'Pressure')
write(3,70,661,'AT-024');write(4,240,661,'-001.250')
ops.append('/Artifact BMC 0 0 0 RG')
for y in (715,680,645):ops.append(f'q 0.5 w 0 J 1 j 65 {y} m 460 {y} l S Q')
for x in (65,235,460):ops.append(f'q 0.5 w 0 J 1 j {x} 715 m {x} 645 l S Q')
if kind=='extra':ops.append('q 0.5 w 0 J 1 j 65 644 m 75 644 l S Q')
ops.append('EMC')
write(5,70,635 if kind=='crossing' else 631.55,'Final reading -002.510.')
ops.append('Q')
pdf.update_stream(content,'\n'.join(ops).encode())
sys.stdout.buffer.write(pdf.tobytes(no_new_id=True))
`,kind]);
}

test('standalone Writer grid: only a visibly separated, tagged trailing paragraph is exempt from the em box',async ({page,baseURL},info)=>{
  test.skip(!enabled,'Only the opt-in PDF demo build');
  const input=page.getByLabel('Исходный документ');
  const status=page.getByRole('status');
  const button=page.getByRole('button',{name:'Оформить документ'});
  const link=page.getByRole('link',{name:'Скачать DOCX'});
  const downloads=[],unexpected=[];
  page.on('download',d=>downloads.push(d.suggestedFilename()));
  page.on('request',r=>{
    if(/^https?:/.test(r.url())&&(r.method()!=='GET'||new URL(r.url()).origin!==new URL(baseURL).origin))unexpected.push(r.url());
  });
  await page.goto('/gost/#pdf-demo');
  for(const kind of ['crossing','extra','misordered','untagged']){
    await input.setInputFiles({name:kind+'.pdf',mimeType:'application/pdf',buffer:writerGridAfter(kind)});
    await expect(status,kind).toContainText(/Страница 2: сложная структура PDF/,{timeout:30_000});
    await expect(button).toBeDisabled();
    await expect(link).toHaveCount(0);
    expect(downloads).toEqual([]);
  }
  await input.setInputFiles({name:'tagged-grid.pdf',mimeType:'application/pdf',buffer:writerGridAfter('normal')});
  await expect(status).toContainText(/PDF: 2 стр.;.*таблиц: 1/,{timeout:30_000});
  await expect(button).toBeEnabled({timeout:60_000});
  await button.click();
  await expect(link).toBeVisible({timeout:60_000});
  const ready=page.waitForEvent('download');await link.click();
  const saved=info.outputPath('tagged-grid.docx');await (await ready).saveAs(saved);
  execFileSync('python3',['-B','-c',String.raw`import sys,zipfile
from docx import Document
from docx.oxml.ns import qn
with zipfile.ZipFile(sys.argv[1]) as z: assert z.testzip() is None
d=Document(sys.argv[1]); seq=[]; after=False
assert len(d.tables)==1
assert [[c.text for c in r.cells] for r in d.tables[0].rows]==[['Station','Pressure'],['AT-024','-001.250']]
for el in d.element.body:
    text=''.join(t.text or '' for t in el.iter(qn('w:t')))
    if text=='Москва, [год]': after=True; continue
    if after and text: seq.append('GRID' if el.tag==qn('w:tbl') else text)
assert seq==['Measured page one.','Readings before grid.','Таблица 1 – [Название таблицы]','GRID','Final reading -002.510.'],seq
`,saved]);
  expect(downloads).toHaveLength(1);
  expect(unexpected).toEqual([]);
});
