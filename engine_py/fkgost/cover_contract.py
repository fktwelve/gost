"""Explicit title-page contract; no dependencies outside the standard library.
Unknown people, institutions and academic credentials are never invented.
"""
import re
from .opc import W, REL, children, first
from .analyze import text, visible_text, find_cover, protected_front, paragraph_style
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
def safe(p):
    return p.localName=='p' and all(c.localName=='pPr' or (c.localName=='r' and all(q.localName in {'rPr','t','tab','br','lastRenderedPageBreak'} for q in children(c))) for c in children(p)) and not any(p.getElementsByTagNameNS(W,k) for k in ('sectPr','vertAlign'))

def set_line(p,s,profile,style,align='center',before=0,bold=False):
    for c in list(children(p)):p.removeChild(c)
    pp=ensure(p,'pPr');ensure(pp,'pStyle',{'val':style});ensure(pp,'jc',{'val':align});ensure(pp,'ind',{'left':0,'right':0,'firstLine':0});ensure(pp,'spacing',{'before':before,'after':0,'line':360,'lineRule':'auto','beforeAutospacing':0,'afterAutospacing':0})
    for k in ('keepNext','keepLines','pageBreakBefore','widowControl','snapToGrid'):ensure(pp,k,{'val':0})
    def fmt(rp):
        formatting(rp,profile['font'],32 if style in ('FKTitleUniversity','FKTitleWork','FKTitleTopic') else profile['font_half_points'])
        for k,v in [('b',int(bold)),('bCs',int(bold)),('i',0),('iCs',0),('u','none'),('caps',0),('smallCaps',0),('highlight','none')]:ensure(rp,k,{'val':v})
    fmt(ensure(pp,'rPr'))
    if s:
        r=text_run(p,s);fmt(ensure(r,'rPr'));p.appendChild(r)
    return p

def role_rows(pkg,lines,missing_placeholders=True):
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
        elif missing_placeholders:
            # Recover a single explicitly written group from the original draft header only.
            groups=set()
            for k,path,external in pkg.rels.get(pkg.main,{}).values():
                if k==REL+'header' and not external:
                    groups.update(m[1] for m in GROUP.finditer(text(pkg.dom(path).documentElement)))
            if len(groups)==1:group=groups.pop()
        student=[clean(x).strip(' /;') for x in contents.splitlines() if clean(x).strip(' /;')]
        result.append((('Выполнила:' if role=='выполнила' else ('Выполнили:' if role=='выполнили' else 'Выполнил:')) if missing_placeholders else role.capitalize()+':',0))
        if group:result.append(('студент группы '+group if missing_placeholders or match is None else clean(match[0]),0))
        else:
            if missing_placeholders:result.append(('студент группы (укажи группу)',0))
            pkg.warnings.append('title_student_group_missing')
        result.extend((s,0) for s in student)
    if 'reviewer' in sections:
        role,rows=sections['reviewer'];result.append(('Проверила:' if role=='проверила' else 'Проверил:',0))
        joined=' '.join(rows)
        position=bool(re.search(r'\b(?:доцент|профессор|ассистент|преподаватель)\b|\bдоц\.|\bпроф\.',joined,re.I))
        degree=bool(re.search(r'\b(?:кандидат|доктор|[кд]\.\s*[а-я]+\.\s*н\.)',joined,re.I))
        if missing_placeholders and (not position or not degree):
            missing='должность, учёную степень' if not position and not degree else 'должность' if not position else 'учёную степень'
            result.append(('(укажи '+missing+')',0))
        for row in rows:
            m=NAME_END.search(row)
            if m and m.start()>0:
                prefix=row[:m.start()].strip(' ,;')
                # Separate a name only from an explicitly identified credential,
                # never from an arbitrary part of a name or double surname.
                if re.search(r'\b(?:доцент|профессор|ассистент|преподаватель|кандидат|доктор)\b|\b[кд]\.\s*[а-я]+\.\s*н\.|\b(?:доц|проф)\.',prefix,re.I):
                    result.append((prefix,0));result.append((m['name'],0))
                else:
                    result.append((row,0));pkg.warnings.append('title_reviewer_name_boundary_uncertain')
            else:result.append((row,0))
        if not any(re.search(r'\b(?:доцент|профессор|ассистент|преподаватель|кандидат|доктор|к\.[а-я]+\.н\.|д\.[а-я]+\.н\.)',x,re.I) for x in rows):pkg.warnings.append('title_reviewer_credentials_missing')
    return result,notes

# Only reflow known institutional text if the source contains the entire
# approved header: extra words, affiliations, or credentials must not vanish.
def reflow_verified_header(blocks,profile):
    visible=[(p,clean(visible_text(p))) for p in blocks if clean(visible_text(p))]
    approved=MINISTRY_LINES+GUBKIN_LINES
    def key(s):
        return re.sub(r'\s+','',s).casefold()
    expected=key(' '.join(approved))
    joined=''
    for i,(p,line) in enumerate(visible):
        joined+=key(line)
        if not expected.startswith(joined):return False
        if joined!=expected:continue
        consumed=[block for block,_ in visible[:i+1]]
        body=consumed[0].parentNode
        # The complete verified header may span multiple existing paragraphs.
        # Any source blank between those paragraphs is just vertical spacing.
        prefix=blocks[:blocks.index(consumed[-1])+1]
        for line in approved:
            item=element(body,'p')
            body.insertBefore(item,prefix[0])
            set_line(item,line,profile,'FKTitleUniversity')
        after=prefix[-1].nextSibling
        if after is not None and clean(visible_text(after)):
            blank=element(body,'p')
            body.insertBefore(blank,after)
            set_line(blank,'',profile,'FKTitleBlank')
        for old in prefix:body.removeChild(old)
        return True
    return False


def preserve_cover_lines(pkg,profile,blocks,city):
    """Format the existing title in source order. No template reconstruction,
    relocation of disclaimers, or joining distinct institutional/topic lines."""
    body=blocks[0].parentNode
    if reflow_verified_header(blocks,profile):
        blocks=children(body)[:children(body).index(city)+1]
    work=False;people=False;seen_people=False
    previous_blank=False
    for p in list(blocks):
        raw=visible_text(p);parts=[clean(raw)] if p is city else [clean(x) for x in raw.replace('\t','\n').splitlines() if clean(x)]
        if not parts:
            # Preserve a single separator, not arbitrary vertical filler.
            if previous_blank:body.removeChild(p)
            else:set_line(p,'',profile,'FKTitleBlank');previous_blank=True
            continue
        previous_blank=False
        rows=[]
        for part in parts:
            # Explicit labels delimit text; do not infer missing names or group.
            cuts=[m.start() for m in ROLE.finditer(part) if m.start()>0]
            for segment in [part[a:b].strip() for a,b in zip([0]+cuts,cuts+[len(part)])]:
                m=ROLE.match(segment)
                if m and segment[m.end():].strip():
                    remainder=segment[m.end():].strip()
                    parts=re.split(r'\s+/\s+(?=(?:студент(?:ка)?\s+группы|групп[аы]|гр\.)\b)',remainder,flags=re.I)
                    rows.extend([segment[:m.end()],*parts])
                else:rows.append(segment)
        target=p
        for i,line in enumerate(rows):
            if i:
                target=element(body,'p');body.insertBefore(target,p.nextSibling if i==1 else prev.nextSibling)
            prev=target
            if p is city:
                style='FKTitleCity';align='center';bold=False;before=0
            else:
                isrole=bool(ROLE.match(line));academic=bool(re.match(r'^(?:факультет|кафедра|курс|дисциплина|вариант)\b',line,re.I))
                iswork=bool(re.match(r'^(?:отч[её]т\b|(?:расч[её]тно[-–]графическая|курсовая|лабораторная|практическая|контрольная) работа|домашнее задание|расч[её]тное задание)',line,re.I))
                before=0;bold=False
                if isrole or people or re.match(r'^(?:студент|группа|гр\.)',line,re.I):
                    before=650 if not seen_people else 0;people=True;seen_people=True
                    style='FKTitlePerson';align='right'
                    if re.match(r'^(?:Все ФИО\b|Учебный пример\s*[•·—-]\s*данные вымышленные)',line,re.I):style='FKTitleMain';align='center'
                elif iswork:work=True;style='FKTitleWork';align='center';bold=True
                elif academic:style='FKTitleMain';align='center'
                elif work:style='FKTitleTopic';align='center'
                else:style='FKTitleUniversity';align='center'
            set_line(target,line,profile,style,align,before,bold)
    save(pkg,pkg.main,pkg.document)
    return True

def normalize_cover(pkg,profile, missing_placeholders=True):
    body=first(pkg.document.documentElement,W,'body');cover=find_cover(body)
    if not cover or protected_front(body):return False
    blocks=children(body)[:cover[0]+1]
    if not all(safe(n) for n in blocks):return False
    if not missing_placeholders:return preserve_cover_lines(pkg,profile,blocks,cover[1])
    nonempty=[clean(line) for n in blocks for line in visible_text(n).replace("\t", "\n").splitlines() if clean(line)]
    if len(nonempty)<4 or tuple(nonempty[:2])!=MINISTRY_LINES:return False
    people_start=next((i for i,s in enumerate(nonempty[:-1]) if ROLE.search(s)),None)
    if people_start is None:return False
    people=role_rows(pkg,nonempty[people_start:-1],missing_placeholders)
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
    if missing_placeholders: other=canonical_institution(other)
    if len(other)==2 and missing_placeholders:other.append('(УКАЖИ НАЗВАНИЕ УЧЕБНОГО ЗАВЕДЕНИЯ)')
    for lines in (faculty,department,course):
        if lines:lines[0]=lines[0][:1].upper()+lines[0][1:]
    topics=[];variants=[]
    for line in raw_topics:
        if missing_placeholders and re.fullmatch(r'по (?:учебной )?дисциплине\s*[:.]?',line,re.I):continue
        m=re.match(r'^по (?:учебной )?дисциплине\s*:\s*(.+)',line,re.I)
        if m and missing_placeholders:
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
    if not topics and missing_placeholders:topics=['(укажи тему работы)']
    if not variants and missing_placeholders:variants=['Вариант (укажи номер варианта)']
    if work.isupper():work=work.capitalize()
    else:work=re.sub(r'^ОТЧ[ЕЁ]Т\b','Отчёт',work)
    if missing_placeholders:work=re.sub(r'\s+по (?:учебной )?дисциплине\s*$', '',work,flags=re.I)
    work=work[:1].upper()+work[1:]
    academic=(faculty or ['Факультет (укажи факультет)'])+(department or ['Кафедра (укажи кафедру)'])+(course or ['Курс (укажи дисциплину)'])
    if not missing_placeholders:
        for field,items in [('faculty',faculty),('department',department),('course',course)]:
            if not items:pkg.warnings.append('title_'+field+'_missing')
        academic=faculty+department+course
    upper=other+academic+[work]+topics+variants
    work_index=len(other)+len(academic)
    front=[]
    for i,s in enumerate(upper):
        if i in (len(other),work_index):front.append(('', 'FKTitleBlank','center',0,False))
        if i==work_index:front.append((s,'FKTitleWork','center',0,True))
        else:front.append((s,'FKTitleUniversity' if i<len(other) else ('FKTitleTopic' if work_index<i<=work_index+len(topics) else 'FKTitleMain'),'center',0,False))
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
    ensure(ensure(blocks[intro],'pPr'),'pageBreakBefore',{'val':1})
    save(pkg,pkg.main,pkg.document);return moved


def enforce_title_sizes(pkg,profile):
    """Final direct formatting, independent of style inheritance and legacy covers."""
    body=first(pkg.document.documentElement,W,'body');cover=find_cover(body)
    if not cover or protected_front(body):return
    work=False; people=False
    for n in children(body)[:cover[0]+1]:
        if n.localName!='p':continue
        t=visible_text(n).strip();style=paragraph_style(n)
        if n is cover[1]:people=True
        if ROLE.search(t) or re.match(r'^(?:студент|группа|гр\.)',t,re.I):people=True
        academic=bool(re.match(r'^(?:факультет|кафедра|курс|дисциплина|вариант)\b',t,re.I))
        is_work=bool(re.match(r'^(?:отч[её]т|(?:расч[её]тно[-–]графическая|курсовая|лабораторная|практическая|контрольная) работа|домашнее задание|расч[её]тное задание)\b',t,re.I))
        if is_work:work=True
        large=not people and not academic and (style.endswith(('FKTitleUniversity','FKTitleTopic','FKTitleWork')) or is_work or work or (t and not work and re.search(r'министерств|федераци|университет|институт|академи|образовательн|учреждени',t,re.I)))
        if not t:continue
        pp=ensure(n,'pPr')
        for rp in [ensure(pp,'rPr')]+[ensure(r,'rPr') for r in n.getElementsByTagNameNS(W,'r') if text(r)]:
            formatting(rp,profile['font'],32 if large else profile['font_half_points'])
    save(pkg,pkg.main,pkg.document)
