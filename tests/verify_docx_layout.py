#!/usr/bin/env python3
"""Read-only final DOCX contract + physical Writer regression.

python verify_docx_layout.py --formatter-dir /path/to/formatter-source \
    --output-dir /tmp/fkgost-layout-run --scenario case-bibliography
By default diagnostics are advisory (exit 0). Add --strict to gate a local test.
Requires python-docx, lxml, PyMuPDF and LibreOffice. Nothing runs in the browser.
"""
import argparse
from io import BytesIO
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from zipfile import ZipFile

import fitz
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Mm, Pt, RGBColor
from lxml import etree

W = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
R = '{http://schemas.openxmlformats.org/officeDocument/2006/relationships}'
BODY_LINES = (
    'Первая строка контрольного абзаца.',
    'Вторая строка контрольного абзаца.',
    'Третья строка контрольного абзаца.',
)
HEADING_LEVELS = {
    'Введение': 1,
    'Исходные измерения': 1,
    'Калибровка датчиков': 2,
    'Обработка данных': 1,
    'Выводы': 1,
}
CHAPTERS = tuple(k for k, v in HEADING_LEVELS.items() if v==1)
CASE_HEADINGS = {
    'Введение': 1,
    'Кейс 1. Исходные измерения': 1,
    'Калибровка датчиков': 2,
    'Кейс 2. Обработка данных': 1,
    'Общий вывод': 1,
    'Нормативные источники': 1,
}
CASE_MODE=False
BIBLIO_ENTRIES=('Учебное пособие по обработке измерений.', 'Указания для выполнения учебной работы.')


class Checks:
    def __init__(self):
        self.items = []

    def add(self, name, ok, observed=None, expected=None):
        self.items.append(dict(name=name, ok=bool(ok), observed=observed, expected=expected))

    @property
    def passed(self):
        return all(item['ok'] for item in self.items)


def fixture():
    doc = Document()
    sect = doc.sections[0]
    sect.page_width,sect.page_height = Mm(210),Mm(297)
    sect.left_margin,sect.right_margin = Mm(24),Mm(14)
    cover = (
        'МИНИСТЕРСТВО НАУКИ И ВЫСШЕГО ОБРАЗОВАНИЯ',
        'РОССИЙСКОЙ ФЕДЕРАЦИИ',
        'Институт независимых измерений',
        'Факультет обработки данных',
        'Кафедра технических измерений',
        'Курс: Анализ данных',
        'Домашнее задание № 2',
        'Проверка точности измерений',
        'Вариант 3',
        'Выполнила: студентка группы РГ-23-20 Цветкова А. М.',
        'Проверил: доцент Орлов В. Н.',
        'Москва, 2026',
    )
    for s in cover:
        doc.add_paragraph(s)
    for label,level in HEADING_LEVELS.items():
        doc.add_heading(label,level)
        if label == 'Введение':
            # Valid authored DOCX input with formatting the engine must replace.
            p = doc.add_paragraph()
            p.paragraph_format.line_spacing = 1.0
            p.paragraph_format.space_before = Pt(11)
            p.paragraph_format.space_after = Pt(9)
            p.alignment = WD_ALIGN_PARAGRAPH.LEFT
            run = p.add_run('\n'.join(BODY_LINES))
            run.font.name = 'Arial'
            run.font.size = Pt(19)
            run.font.color.rgb = RGBColor.from_string('284B9E')
        elif label=='Нормативные источники':
            for line in BIBLIO_ENTRIES:
                doc.add_paragraph(line)
        else:
            doc.add_paragraph('Числовые значения сохранены.')
    f = BytesIO()
    doc.save(f)
    return f.getvalue()


def value(n,attr='val'):
    return n.get(W+attr) if n is not None else None


def text(p):
    return ''.join(t.text or '' for t in p.iter(W+'t'))


def box(n):
    return [round(x,3) for x in n]


def xml_checks(path, check, profile, folio_mm):
    # Compare parsed, FINAL DOCX values; don't ask the formatter for its opinion.
    with ZipFile(path) as z:
        check.add('archive CRC', z.testzip() is None)
        document = etree.fromstring(z.read('word/document.xml'))
        body = document.find(W+'body')
        paragraphs = body.findall(W+'p')
        target = next(p for p in paragraphs if BODY_LINES[0] in text(p))
        pp = target.find(W+'pPr')
        runs = [r for r in target.findall(W+'r') if text(r)]
        check.add('authored body lines unchanged', text(target)==''.join(BODY_LINES),
                  text(target), ''.join(BODY_LINES))
        attrs = ('before','after','line','lineRule')
        spacing = {k:value(pp.find(W+'spacing'),k) for k in attrs}
        wanted = dict(before='0',after='0',line='360',lineRule='auto')
        check.add('body line spacing / zero before+after',spacing==wanted,spacing,wanted)
        line_ind = value(pp.find(W+'ind'),'firstLine')
        check.add('body first-line indentation',line_ind=='709',line_ind,'709')
        fmts=[]
        for r in runs:
            rp = r.find(W+'rPr')
            ff = rp.find(W+'rFonts') if rp is not None else None
            fmts.append({'font':value(ff,'ascii'),'size_hp':value(rp.find(W+'sz')) if rp is not None else None,
                         'color':value(rp.find(W+'color')) if rp is not None else None})
        expected_font=dict(font='Times New Roman',size_hp='28',color='000000')
        check.add('visible body runs: TNR, 14 pt, black',bool(fmts) and all(f==expected_font for f in fmts),fmts,expected_font)
        actual_breaks = {}
        for subtitle in HEADING_LEVELS:
            heading = next(p for p in paragraphs if text(p)==subtitle)
            b = heading.find(W+'pPr/'+W+'pageBreakBefore')
            actual_breaks[subtitle] = b is not None and value(b) not in ('0','false','off')
        breaks = {k:v==1 for k,v in HEADING_LEVELS.items()}
        check.add('chapter-only explicit page breaks',actual_breaks==breaks,actual_breaks,breaks)
        toc = [p for p in paragraphs if p.find(W+'hyperlink') is not None and
               any(re.match(r'^\s*PAGEREF\b',i.text or '') for i in p.iter(W+'instrText'))]
        link_info = {}
        bookmarks = {value(e,'name'):text(e.getparent()) for e in document.iter(W+'bookmarkStart')}
        for row in toc:
            hyperlink = row.find(W+'hyperlink')
            label = re.sub(r'^\d+(?:\.\d+)*\.\s+', '', text(hyperlink))
            a = value(hyperlink,'anchor')
            cache_value = ''.join(text(r) for r in row.findall(W+'r')).strip()
            left = value(row.find(W+'pPr/'+W+'ind'),'left')
            link_info[label] = {'target':bookmarks.get(a),'page':cache_value,'left':left}
        check.add('linked editable TOC has each expected heading',set(link_info)==set(HEADING_LEVELS) and
                  all(x['target']==k and x['page'].isdigit() and x['left']==('0' if HEADING_LEVELS[k]==1 else '709')
                      for k,x in link_info.items()),link_info,list(HEADING_LEVELS))
        if CASE_MODE:
            actual={}
            for title in CHAPTERS:
                heading=next(p for p in paragraphs if text(p)==title)
                row=next((p for p in toc if re.sub(r'^\d+(?:\.\d+)*\.\s+','',text(p.find(W+'hyperlink')))==title),None)
                num=value(heading.find(W+'pPr/'+W+'numPr/'+W+'numId'))
                actual[title]=(num,text(row.find(W+'hyperlink')) if row is not None else None)
            check.add('authored case headings have no second numbering in DOCX/TOC',
                      all(num in (None,'0') and toc_label==title for title,(num,toc_label) in actual.items()),
                      actual,'unchanged labels and no active Word autonumber')
            sources={}
            for name in BIBLIO_ENTRIES:
                bb=next(p for p in paragraphs if text(p)==name).find(W+'pPr')
                sources[name]=[value(bb.find(W+'jc')), value(bb.find(W+'spacing'),'line'),value(bb.find(W+'ind'),'firstLine')]
            check.add('normative sources: preserve text, left, 1.5, 1.25 cm',
                      all(x==['left','360','709'] for x in sources.values()),sources,['left','360','709'])
        section = list(document.iter(W+'sectPr'))[-1]
        margins = section.find(W+'pgMar')
        actual_margins = {k:value(margins,k) for k in ('left','right','top','bottom')}
        expected_margins={k:str(profile['margins_twips'][k]) for k in actual_margins}
        check.add('page margins',actual_margins==expected_margins,actual_margins,expected_margins)
        footer_h = value(margins,'footer')
        expected_h = round(folio_mm*1440/25.4)
        check.add('footer distance in DOCX (twips)',footer_h==str(expected_h),footer_h,expected_h)
        links = etree.fromstring(z.read('word/_rels/document.xml.rels'))
        rels = {e.get('Id'):e.get('Target') for e in links}
        footer = {}
        for ref in section.findall(W+'footerReference'):
            target = rels[ref.get(R+'id')]
            root = etree.fromstring(z.read(target.lstrip('/') if target.startswith('/') else 'word/'+target))
            footer[value(ref,'type')] = [i.text or '' for i in root.iter(W+'instrText')]
        check.add('live PAGE footer outside title page',
                  any(s.strip().upper()=='PAGE' for s in footer.get('default',[]))
                  and 'first' in footer and not any(s.strip().upper()=='PAGE' for s in footer['first']),
                  footer,'PAGE default / no PAGE first')
    return link_info


def pdf_checks(pdf, check, link_info, folio_mm, folio_center):
    with fitz.open(pdf) as f:
        pb = []
        for p in f:
            pb.append([l for b in p.get_text('dict')['blocks'] for l in b.get('lines',[])])
        def t(line):
            return ''.join(s['text'] for s in line['spans']).strip()
        body_locations = {
            label: [(i+1,box(l['bbox'])) for i,ls in enumerate(pb[2:],2) for l in ls
                    if re.sub(r'^\d+(?:\.\d+)*\.\s+','',t(l))==label]
            for label in HEADING_LEVELS
        }
        num_pages=2+len(CHAPTERS)
        check.add('title + TOC + individual chapter pages', len(f)==num_pages and f[0].search_for('Москва, 2026') and f[1].search_for('Содержание'),
                  len(f),num_pages)
        chapter_pages=[(key,body_locations[key]) for key in CHAPTERS]
        check.add('actual chapters start at top on their own pages',
                  all(len(loc)==1 and loc[0][0]==i and abs(loc[0][1][1]-57.3)<1.3 for i,(k,loc) in enumerate(chapter_pages,3)),
                  chapter_pages,f'physical pages 3…{num_pages}; top about 57.3 pt')
        # Writer emits individual positioned fragments for justified lines
        # terminated by a soft break. Reconstruct them by physical baseline.
        baseline_spans={}
        for line in pb[2]:
            for span in line['spans']:
                baseline_spans.setdefault(round(span['origin'][1],2),[]).append(span)
        matches=[]
        for wanted in BODY_LINES:
            for y,spans in sorted(baseline_spans.items()):
                ordered=sorted(spans,key=lambda s:s['origin'][0])
                logical=' '.join(''.join(s['text'] for s in ordered).split())
                if logical==wanted:
                    matches.append((y,ordered))
                    break
        y=[v[0] for v in matches]
        pitch=[round(y[i+1]-y[i],3) for i in range(len(y)-1)]
        chosen=[span for _,chunks in matches for span in chunks if span['text'].strip()]
        check.add('actual body baselines, 14 pt black',
                  len(pitch)==2 and all(22.0<=dt<=28.5 for dt in pitch)
                  and all(abs(span['size']-14)<0.05 and span['color']==0 for span in chosen),
                  {'pitch_pt':pitch,'fonts':[{k:span[k] for k in ('font','size','color')} for span in chosen]},
                  '22..28.5 pt line pitch; 14 pt black (installed font may be substituted)')
        links = f[1].get_links()
        pdf_toc = {}
        for label,level in HEADING_LEVELS.items():
            entry = next((l for l in pb[1] if label in t(l)),None)
            if entry is None:
                continue
            rect=fitz.Rect(entry['bbox'])
            printed=re.search(r'(\d+)$',t(entry))
            target=next((x.get('page',-1)+1 for x in links if x['kind']==fitz.LINK_GOTO and fitz.Rect(x['from']).intersects(rect)),None)
            loc=body_locations[label]
            pdf_toc[label]=dict(page=int(printed[1]) if printed else None,link_page=target,
                                actual=loc[0][0] if len(loc)==1 else None,
                                cache=link_info.get(label,{}).get('page'),x=round(rect.x0,2),
                                aligned=abs(rect.x0-(70.95 if level==1 else 106.4))<1)
        check.add('TOC render: each printed number, live PDF link and cached page match actual',
                  set(pdf_toc)==set(HEADING_LEVELS)
                  and all(x['page']==x['link_page']==x['actual'] and str(x['actual'])==x['cache'] and x['aligned'] for x in pdf_toc.values()),
                  pdf_toc,'all entries aligned and point to the rendered chapter/subchapter')
        if CASE_MODE:
            body_pdf={t(l) for lines in pb[2:] for l in lines}
            toc_prefix={re.sub(r'\.{3,}.*$','',t(l)).rstrip() for l in pb[1]}
            check.add('Writer: no extra chapter numbering in body and TOC',
                      all(label in body_pdf and label in toc_prefix for label in CHAPTERS),
                      {'body_missing_exact':sorted(set(CHAPTERS)-body_pdf),
                       'toc_missing_exact':sorted(set(CHAPTERS)-toc_prefix)},
                      'exact original chapter labels as printed')
        folios={}
        for i,p in enumerate(f,1):
            notes = [(t(l),l['bbox']) for l in pb[i-1] if l['bbox'][1]>p.rect.height-39 and re.fullmatch(r'\d+',t(l))]
            for printed,bbox in notes:
                x = (bbox[0]+bbox[2])/2
                wanted_x = p.rect.width/2+(0 if folio_center=='paper' else (25-15)*72/25.4/2)
                folios.setdefault(i,[]).append({'number':printed,'bottom_mm':round((p.rect.height-bbox[3])*25.4/72,3),
                                           'center_offset_pt':round(x-wanted_x,2)})
        check.add('physical folio, continuous with no title number',
                  set(folios)==set(range(2,len(f)+1)) and all(len(xs)==1 and xs[0]['number']==str(i) and
                  abs(xs[0]['bottom_mm']-folio_mm)<=0.75 and abs(xs[0]['center_offset_pt'])<=0.9 for i,xs in folios.items()),
                  folios,{'first_page_number':None,'folio_mm':folio_mm,'center':folio_center})


def main():
    global HEADING_LEVELS, CHAPTERS, CASE_MODE
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--formatter-dir',type=Path,required=True)
    cli.add_argument('--output-dir',type=Path)
    cli.add_argument('--soffice',default=shutil.which('soffice'))
    cli.add_argument('--folio-mm',type=float,default=5.0)
    cli.add_argument('--scenario',choices=('standard','case-bibliography'),default='standard')
    cli.add_argument('--folio-center',choices=('text','paper'),default='text')
    cli.add_argument('--xml-only',action='store_true',help='No physical layout claim.')
    cli.add_argument('--strict',action='store_true',help='Only when requested: use a failing exit status.')
    args = cli.parse_args()
    if args.scenario=='case-bibliography':
        CASE_MODE=True
        HEADING_LEVELS=CASE_HEADINGS
        CHAPTERS=tuple(k for k,v in HEADING_LEVELS.items() if v==1)
    directory = (args.output_dir or Path(tempfile.mkdtemp(prefix='fkgost-docx-layout.'))).resolve()
    directory.mkdir(parents=True,exist_ok=True)
    formatter = args.formatter_dir.resolve()
    sys.path.insert(0,str(formatter))
    sys.dont_write_bytecode=True
    sys.pycache_prefix=str(directory/'isolated-pycache')  # Never read checkout's stale committed .pyc.
    report=Checks()
    rendered=False
    out = directory/'qa-standard-out.docx'
    pdf = directory/'qa-standard-out.pdf'
    try:
        from engine_py.fkgost.web_export import format_site_docx
        profile = json.loads((formatter/'profiles/default.json').read_text())
        source = fixture()
        (directory/'qa-standard-in.docx').write_bytes(source)
        result = format_site_docx(source,profile)
        out.write_bytes(result['bytes'])
        info=result['independent_acceptance']
        report.add('content audit (separate from layout)',info['status']=='PASS',info,'PASS')
        try:
            link_info=xml_checks(out,report,profile,args.folio_mm)
        except Exception as e:
            link_info={}
            report.add('parse final DOCX',False,str(e),'complete parse')
        if not args.xml_only:
            try:
                if not args.soffice:
                    raise RuntimeError('No LibreOffice executable found.')
                env=dict(os.environ,XDG_CACHE_HOME=str(directory/'cache'))
                p=subprocess.run([args.soffice,f'-env:UserInstallation={(directory/"lo-profile").as_uri()}',
                                  '--headless','--convert-to','pdf','--outdir',str(directory),str(out)],
                                 env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,timeout=90,check=True)
                (directory/'writer.log').write_text(p.stdout)
                pdf_checks(pdf,report,link_info,args.folio_mm,args.folio_center)
                rendered=True
            except Exception as e:
                report.add('render actual final DOCX',False,str(e),'LibreOffice PDF parsed')
    except Exception as e:
        report.add('prepare/run exact formatter',False,str(e),'formatter runnable')
    result={'status':'PASS' if report.passed else 'FAIL',
            'physical_layout_checked':rendered,
            'formatter':str(formatter),'scenario':args.scenario,'artifacts':str(directory),'checks':report.items}
    (directory/'result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2))
    print(result['status'],f'{sum(x["ok"] for x in report.items)}/{len(report.items)} checks',directory)
    for rec in report.items:
        if not rec['ok']:
            print('FAIL',rec['name'],json.dumps(rec['observed'],ensure_ascii=False), 'wanted',rec['expected'])
    return int(args.strict and not report.passed)

if __name__=='__main__':
    sys.exit(main())
