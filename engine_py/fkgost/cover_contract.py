"""Explicit title-page contract; no dependencies outside the standard library.
Unknown people, institutions and academic credentials are never invented.
"""
import re
from .opc import W, REL, children, first
from .analyze import text, find_cover, protected_front, paragraph_style
from .word import element, ensure, remove, save, value
from .fields import text_run, has_field
from .styles import formatting

MINISTRY_LINES=('МИНИСТЕРСТВО НАУКИ И ВЫСШЕГО ОБРАЗОВАНИЯ','РОССИЙСКОЙ ФЕДЕРАЦИИ')
GUBKIN_LINES=(
    'ФЕДЕРАЛЬНОЕ ГОСУДАРСТВЕННОЕ АВТОНОМНОЕ',
    'ОБРАЗОВАТЕЛЬНОЕ УЧРЕЖДЕНИЕ ВЫСШЕГО ОБРАЗОВАНИЯ',
    '«РОССИЙСКИЙ ГОСУДАРСТВЕННЫЙ УНИВЕРСИТЕТ НЕФТИ И',
    'ГАЗА (НАЦИОНАЛЬНЫЙ ИССЛЕДОВАТЕЛЬСКИЙ',
    'УНИВЕРСИТЕТ) ИМЕНИ И.М. ГУБКИНА»',
)

def canonical_institution(lines):
    """Use the approved seven-line header only for the identified university."""
    header=' '.join(lines[2:]); key=re.sub(r'[^А-ЯЁ]','',header.upper())
    if ('РОССИЙСКИЙГОСУДАРСТВЕННЫЙУНИВЕРСИТЕТНЕФТИИГАЗА' in key
            and 'ГУБКИНА' in key and 'НАЦИОНАЛЬНЫЙИССЛЕДОВАТЕЛЬСКИЙУНИВЕРСИТЕТ' in key):
        return list(MINISTRY_LINES+GUBKIN_LINES)
    return lines

ROLE=re.compile(r'(?<!\w)(выполнил[аи]?|исполнитель|проверил[аи]?)\s*:',re.I)
GROUP=re.compile(r'(?<!\w)(?:студент(?:ка)?\s+группы|групп[аы]|гр\.)\s+([А-ЯЁA-Z0-9]+(?:[-–][А-ЯЁA-Z0-9]+)+)',re.I)
NAME_END=re.compile(r'(?P<name>[А-ЯЁ][а-яё-]+\s+[А-ЯЁ]\.\s*[А-ЯЁ]\.|[А-ЯЁ]\.\s*[А-ЯЁ]\.\s+[А-ЯЁ][а-яё-]+|[А-ЯЁ][а-яё-]+\s+[А-ЯЁ][а-яё-]+\s+[А-ЯЁ][а-яё-]+)\s*$',re.U)

def clean(s):return ' '.join(s.split())

def title_lines(p):
    """Read Word line breaks and tabs in order before restructuring a cover."""
    chunks=[]
    for run in children(p,W,'r'):
        for node in children(run,W):
            if node.localName=='t':
                chunks.extend(c.data for c in node.childNodes if c.nodeType==c.TEXT_NODE)
            elif node.localName=='br':
                chunks.append('\n')
            elif node.localName=='tab':
                chunks.append(' ')
    return [clean(row) for row in ''.join(chunks).splitlines() if clean(row)]

def safe(p):
    return p.localName=='p' and all(c.localName=='pPr' or (c.localName=='r' and all(q.localName in {'rPr','t','tab','br','lastRenderedPageBreak'} for q in children(c))) for c in children(p)) and not p.getElementsByTagNameNS(W,'sectPr')

def set_line(p,s,profile,style,align='center',before=0,bold=False):
    for c in list(children(p)):p.removeChild(c)
    pp=ensure(p,'pPr');ensure(pp,'pStyle',{'val':style});ensure(pp,'jc',{'val':align});ensure(pp,'ind',{'left':0,'right':0,'firstLine':0});ensure(pp,'spacing',{'before':before,'after':0,'line':360,'lineRule':'auto','beforeAutospacing':0,'afterAutospacing':0})
    for k in ('keepNext','keepLines','pageBreakBefore','widowControl','snapToGrid'):ensure(pp,k,{'val':0})
    def fmt(rp):
        formatting(rp,profile['font'],32 if style=='FKTitleUniversity' else profile['font_half_points'])
        for k,v in [('b',int(bold)),('bCs',int(bold)),('i',0),('iCs',0),('u','none'),('caps',0),('smallCaps',0),('highlight','none')]:ensure(rp,k,{'val':v})
    fmt(ensure(pp,'rPr'))
    if s:
        r=text_run(p,s);fmt(ensure(r,'rPr'));p.appendChild(r)
    return p

def role_rows(pkg,lines):
    joined='\n'.join(lines); marks=list(ROLE.finditer(joined))
    if not marks:return None
    sections={}; notes=[]
    for i,m in enumerate(marks):
        role=m[1].casefold(); kind='reviewer' if role.startswith('проверил') else 'student'
        if kind in sections:return None # multiple authors/reviewers: retain original, don't guess
        contents=joined[m.end():marks[i+1].start() if i+1<len(marks) else len(joined)].strip()
        rows=[clean(x).strip(' /;') for x in contents.splitlines() if clean(x).strip(' /;')]
        kept=[]
        for row in rows:
            if re.match(r'^(?:Все ФИО\b|Учебный пример\s*[•·—-]\s*данные вымышленные)',row,re.I):notes.append(row)
            else:kept.append(row)
        sections[kind]=(role,kept)
    result=[]
    if 'student' in sections:
        role,rows=sections['student']; contents='\n'.join(rows); match=GROUP.search(contents); group=match[1] if match else None
        if match:
            contents=contents[:match.start()]+contents[match.end():]
        else:
            # Recover a single explicitly written group from the original draft header only.
            groups=set()
            for k,path,external in pkg.rels.get(pkg.main,{}).values():
                if k==REL+'header' and not external:
                    groups.update(m[1] for m in GROUP.finditer(text(pkg.dom(path).documentElement)))
            if len(groups)==1:group=groups.pop()
        student=[clean(x).strip(' /;') for x in contents.splitlines() if clean(x).strip(' /;')]
        result.append(('Выполнила:' if role=='выполнила' else ('Выполнили:' if role=='выполнили' else 'Выполнил:'),0))
        if group:result.append(('студент группы '+group,0))
        else:
            result.append(('студент группы (укажи группу)',0));pkg.warnings.append('title_student_group_missing')
        result.extend((s,0) for s in student)
    if 'reviewer' in sections:
        role,rows=sections['reviewer'];result.append(('Проверила:' if role=='проверила' else 'Проверил:',0))
        for row in rows:
            m=NAME_END.search(row)
            if m and m.start()>0:
                prefix=row[:m.start()].strip(' ,;')
                if prefix:result.append((prefix,0))
                result.append((m['name'],0))
            else:result.append((row,0))
        if not any(re.search(r'\b(?:доцент|профессор|ассистент|преподаватель|кандидат|доктор|к\.[а-я]+\.н\.|д\.[а-я]+\.н\.)',x,re.I) for x in rows):pkg.warnings.append('title_reviewer_credentials_missing')
    return result,notes

def normalize_cover(pkg,profile):
    body=first(pkg.document.documentElement,W,'body');cover=find_cover(body)
    if not cover or protected_front(body):return False
    blocks=children(body)[:cover[0]+1]
    if not all(safe(n) for n in blocks):return False
    nonempty=[]
    for n in blocks:
        rows=title_lines(n)
        joined=' '.join(rows)
        if joined:
            nonempty.extend(rows if ROLE.search(joined) else [joined])
    if len(nonempty)<4 or tuple(nonempty[:2])!=MINISTRY_LINES:return False
    people_start=next((i for i,s in enumerate(nonempty[:-1]) if ROLE.search(s)),None)
    if people_start is None:return False
    people=role_rows(pkg,nonempty[people_start:-1])
    if not people:return False
    people,notes=people
    upper=nonempty[:people_start]
    # Rebuild only the simple academic cover; keep every source institutional line.
    work_index=next((i for i,s in enumerate(upper[2:],2) if re.match(r'^(?:отч[её]т\b|(?:расч[её]тно[-–]графическая|курсовая|лабораторная|практическая|контрольная) работа|домашнее задание|расч[её]тное задание)',s,re.I)),None)
    if work_index is None:return False
    # The upper institution is a single semantic block, followed by faculty,
    # department and course. A generic report boilerplate is not the topic.
    institutions=upper[:work_index]; work=upper[work_index]; raw_topics=upper[work_index+1:]
    faculty=[];department=[];course=[];other=[]
    for line in institutions:
        if re.match(r'^факультет\b',line,re.I):faculty.append(line)
        elif re.match(r'^кафедра\b',line,re.I):department.append(line)
        elif re.match(r'^(курс|дисциплина)\b',line,re.I):course.append(re.sub(r'^дисциплина\s*:?', 'Курс:',line,flags=re.I))
        else:other.append(line.upper())
    other=canonical_institution(other)
    if len(other)==2:other.append('(УКАЖИ НАЗВАНИЕ УЧЕБНОГО ЗАВЕДЕНИЯ)')
    for lines in (faculty,department,course):
        if lines:lines[0]=lines[0][:1].upper()+lines[0][1:]
    topics=[];variants=[]
    for line in raw_topics:
        if re.fullmatch(r'по (?:учебной )?дисциплине\s*[:.]?',line,re.I):continue
        m=re.match(r'^по (?:учебной )?дисциплине\s*:\s*(.+)',line,re.I)
        if m:
            if not course:course.append('Курс: '+m[1])
            continue
        if re.match(r'^вариант\b',line,re.I):variants.append(line[:1].upper()+line[1:]);continue
        # Keep distinct quoted titles and supplemental information; join only
        # clearly continued topic lines (including mixed all-caps PDF fragments).
        def topic_case(t):
            if not t.isupper():return t
            return ' '.join(x if x in {'ПХГ','ГДИ','ГРП','НГКМ','УКПГ','ДКС','НКТ','СПГ','РФ'} else x.lower() for x in t.split())
        continuation=bool(topics and not topics[-1].endswith(('»','"','.','!','?')) and (line[:1].islower() or line.isupper()))
        line=topic_case(line)
        if continuation:topics[-1]+=' '+line
        else:topics.append(line[:1].upper()+line[1:])
    if not topics:topics=['(укажи тему работы)']
    variants=variants or ['Вариант (укажи номер варианта)']
    if work.isupper():work=work.capitalize()
    else:work=re.sub(r'^ОТЧ[ЕЁ]Т\b','Отчёт',work)
    work=re.sub(r'\s+по (?:учебной )?дисциплине\s*$', '',work,flags=re.I)
    work=work[:1].upper()+work[1:]
    academic=(faculty or ['Факультет (укажи факультет)'])+(department or ['Кафедра (укажи кафедру)'])+(course or ['Курс (укажи дисциплину)'])
    upper=other+academic+[work]+topics+variants
    work_index=len(other)+len(academic)
    front=[]
    for i,s in enumerate(upper):
        if i in (len(other),work_index):front.append(('', 'FKTitleBlank','center',0,False))
        if i==work_index:front.append((s,'FKTitleWork','center',0,True))
        else:front.append((s,'FKTitleUniversity' if i<len(other) else 'FKTitleMain','center',0,False))
    for i,(s,_) in enumerate(people):front.append((s,'FKTitlePerson','right',650 if i==0 else 0,False))
    city=nonempty[-1];city=re.sub(r'\s*,?\s*((?:19|20|21)\d{2})\s*$',r', \1',city)
    front.append((city,'FKTitleCity','center',0,False))
    anchor=blocks[0]
    for s,style,align,before,bold in front:
        p=element(body,'p');body.insertBefore(p,anchor);set_line(p,s,profile,style,align,before,bold)
    for n in blocks:body.removeChild(n)
    # Retain source disclaimers, outside the cover/TOC and not as teacher credentials.
    intro=next((n for n in children(body,W,'p') if clean(text(n)).casefold()=='введение' and not paragraph_style(n).startswith('TOC')),None)
    for note in notes:
        p=element(body,'p');body.insertBefore(p,intro.nextSibling if intro is not None else next(n for n in children(body,W,'p') if paragraph_style(n)=='FKTitleCity'));set_line(p,note,profile,'Normal','both');ensure(ensure(p,'pPr'),'ind',{'firstLine':profile['first_line_twips']})
    save(pkg,pkg.main,pkg.document)
    return True


def isolate_contents(pkg,profile):
    """Move orphan non-TOC text behind the introduction; no source text discarded."""
    body=first(pkg.document.documentElement,W,'body');blocks=children(body)
    rows=[i for i,n in enumerate(blocks) if n.localName=='p' and (re.search(r'TOC[1-9]$',paragraph_style(n)) or has_field(n,'PAGEREF'))]
    if not rows:return False
    end=max(rows);intro=next((i for i in range(end+1,len(blocks)) if blocks[i].localName=='p' and clean(text(blocks[i])).casefold()=='введение'),None)
    if intro is None:return False
    anchor=blocks[intro].nextSibling
    moved=False
    for n in blocks[end+1:intro]:
        if safe(n) and not text(n).strip():body.removeChild(n)
        elif safe(n) and text(n).strip():
            # Keep source content, including notes, in the body instead of the contents.
            body.insertBefore(n,anchor);ensure(ensure(n,'pPr'),'pageBreakBefore',{'val':0});moved=True
    # Legacy test note may already have been moved by an earlier pass. Remove only the obsolete claim.
    for n in children(body,W,'p'):
        t=clean(text(n))
        if safe(n) and t.startswith('Примечание:') and re.search(r'Оглавление набрано вручную и не соответствует страницам\.?$',t,re.I):
            updated=re.sub(r'\s*Оглавление набрано вручную и не соответствует страницам\.?$','',t,flags=re.I).strip()
            for run in children(n,W,'r'):n.removeChild(run)
            r=text_run(n,updated);formatting(ensure(r,'rPr'),profile['font'],profile['font_half_points']);n.appendChild(r)
    ensure(ensure(blocks[intro],'pPr'),'pageBreakBefore',{'val':1})
    save(pkg,pkg.main,pkg.document);return moved
