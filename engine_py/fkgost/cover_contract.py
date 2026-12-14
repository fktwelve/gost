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
    # Rebuilding run text would flatten scientific superscripts/subscripts.
    # Leave these covers to the style-only formatter.
    return p.localName=='p' and all(c.localName=='pPr' or (c.localName=='r' and all(q.localName in {'rPr','t','tab','br','lastRenderedPageBreak'} for q in children(c))) for c in children(p)) and not any(p.getElementsByTagNameNS(W,k) for k in ('sectPr','vertAlign'))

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

def preserve_cover_lines(pkg,profile,blocks,city):
    """Format the existing title in source order. No template reconstruction,
    relocation of disclaimers, or joining distinct institutional/topic lines."""
    body=blocks[0].parentNode;work=False;people=False;seen_work=False;seen_people=False
    previous_blank=False;blank_added=False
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
                elif iswork:work=True;seen_work=True;style='FKTitleWork';align='center';bold=True
                elif academic:style='FKTitleMain';align='center'
                elif work:style='FKTitleTopic';align='center'
                else:style='FKTitleUniversity';align='center'
            set_line(target,line,profile,style,align,before,bold)
    save(pkg,pkg.main,pkg.document)
    return True

def normalize_cover(pkg,profile, missing_placeholders=True):
    body=first(pkg.document.documentElement,W,'body');cover=find_cover(body)
    if not cover or protected_front(body):return False
    from .title import blank_title_prefix
    if blank_title_prefix(body) is not None:return False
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
    """Keep TOC-adjacent source text in order and start the introduction on its own page."""
    body=first(pkg.document.documentElement,W,'body');blocks=children(body)
    rows=[i for i,n in enumerate(blocks) if n.localName=='p' and (re.search(r'TOC[1-9]$',paragraph_style(n)) or has_field(n,'TOC'))]
    if not rows:return False
    end=max(rows);intro=next((i for i in range(end+1,len(blocks)) if blocks[i].localName=='p' and clean(text(blocks[i])).casefold()=='введение'),None)
    if intro is None:return False
    ensure(ensure(blocks[intro],'pPr'),'pageBreakBefore',{'val':1})
    save(pkg,pkg.main,pkg.document);return True


# Recognition stays within the initial institutional block. A copied paragraph
# style (or the word "university" in a report topic) is not evidence.
_INSTITUTION = re.compile(
    r'^(?:(?:федеральное|государственное|бюджетное|автономное|образовательное)\s+){1,6}'
    r'(?:учрежд|образовател|автономн|$)|'
    r'^(?:[«"(]\s*)?(?:[а-яё-]*(?:ский|ный|ческий|вный|ная|ская)\s+){0,4}(?:университет|институт|академия)\b',re.I)
_MINISTRY = re.compile(r'^министерство(?:\s+[а-яё]+){0,7}\s+образования\b',re.I)
_ACADEMIC = re.compile(
    r'^(?:факультет|кафедра|курс|дисциплина|вариант|тема|на тему|по учебной дисциплине|отч[её]т|'
    r'(?:расч[её]тно[-–]графическая|курсовая|лабораторная|практическая|контрольная) работа|'
    r'домашнее задание|расч[её]тное задание)\b',re.I)
_GUBKIN_SUFFIX = re.compile(
    r'^(?:газа\s*\(национальный|(?:национальный|научно)[ -]+исследовательский|'
    r'(?:университет\)\s*)?(?:имени|им\.)|(?:и\.\s*м\.\s*)?губкина[»"]?$)',re.I)


_SHORT_MINISTRY = re.compile(r'^минобрнауки (?:россии|рф)$', re.I)
_SHORT_GUBKIN = re.compile(
    r'^ргу нефти и газа(?: \(ниу\))? (?:имени|им\.) и\.\s*м\.\s*губкина[»"]?$', re.I)
_WORK = re.compile(
    r'^(?:домашнее задание|отч[её]т|(?:расч[её]тно[-–]графическая|курсовая|'
    r'лабораторная|контрольная|практическая) работа)\b',re.I)


def _first_footer_city(pkg):
    """Only the bound first-page footer of the first section; never a spare part."""
    from .analyze import CITY
    sections=pkg.document.getElementsByTagNameNS(W,'sectPr')
    if not sections:return False
    section=sections[0]
    flag=first(section,W,'titlePg')
    if flag is None or value(flag) in ('0','false','off'):return False
    refs=[r for r in children(section,W,'footerReference') if value(r,'type')=='first']
    if len(refs)!=1:return False
    ident=refs[0].getAttributeNS(REL[:-1],'id')
    rel=pkg.rels.get(pkg.main,{}).get(ident)
    if not rel or rel[2] or rel[0].split('/')[-1]!='footer':return False
    footer=pkg.dom(rel[1]).documentElement
    return bool(CITY.fullmatch(text(footer)))


def _form_title_sizes(pkg,body,cover,protected):
    """Special-case evidenced covers only. Do not reinterpret the assignment,
    move the city, edit a form table, or resize a signature line or a picture.
    """
    from .analyze import CITY,contents_heading
    blocks=children(body)[:70]
    end=cover[0] if cover else None
    if end is None:
        for i,n in enumerate(blocks):
            label=clean(text(n))
            if n.localName=='tbl' and CITY.fullmatch(label):
                # The year may occupy two cells of the last row of the cover.
                # Require the following section break so the form cannot bleed
                # into the assignment that repeats the institutional header.
                if (protected and i+1<len(blocks)
                        and blocks[i+1].getElementsByTagNameNS(W,'sectPr')):
                    end=i
                break
            if label.casefold()=='задание на практику':break
            if contents_heading(label) or label.casefold()=='введение':
                if not protected and _first_footer_city(pkg):end=i
                break
    if end is None or not 4<=end<len(blocks):return
    rows=[(n,clean(text(n))) for n in blocks[:end] if text(n).strip()]
    if len(rows)<5 or rows[0][0].localName!='p':return
    department=rows[0][1]
    if not (_SHORT_MINISTRY.fullmatch(department) or re.fullmatch(
            r'министерство (?:науки и высшего образования|образования(?: и науки)?)'
            r'(?: российской федерации| рф)?',department,re.I)):return
    pos=1
    if (department.casefold().endswith('образования')
            and rows[pos][1].casefold()=='российской федерации'):pos+=1
    school=rows[pos][1]
    if not (_SHORT_GUBKIN.fullmatch(school) or _INSTITUTION.match(school)):return
    header={n for n,_ in rows[:pos+1]}
    if any(n.localName!='p' for n in header):return
    remaining=[t for _,t in rows[pos+1:]]
    if not (any(re.match(r'^(?:факультет|кафедра)',s,re.I) for s in remaining)
            and any(_WORK.match(s) for s in remaining)
            and any(re.match(r'^(?:выполнил[аи]?|проверил[аи]?|исполнитель)\s*:',s,re.I)
                    for s in remaining)):return
    if any(s.casefold() in ('задание на практику','введение') or contents_heading(s)
           for s in remaining):return
    selected=[(n,t) for n,t in rows if n.localName=='p' and (n in header or _WORK.match(t))]
    if any(n.getElementsByTagNameNS(W,tag) for n,_ in selected
           for tag in ('fldChar','fldSimple','object','ins','del','sdt','hyperlink','txbxContent')):return
    for n,_ in selected:
        for run in children(n,W,'r'):
            if not text(run).strip() or run.getElementsByTagNameNS(W,'drawing'):continue
            rp=ensure(run,'rPr')
            for size in ('sz','szCs'):ensure(rp,size,{'val':32 if n in header else 28})
    save(pkg,pkg.main,pkg.document)



def enforce_title_sizes(pkg,profile):
    """16 pt on the ministry and institution only; 14 pt in the rest of the profile."""
    body=first(pkg.document.documentElement,W,'body');cover=find_cover(body)
    protected=protected_front(body)
    if not cover or protected:
        _form_title_sizes(pkg,body,cover,protected)
        return
    header=True; ministry=False; institution=False
    from .title import UNIVERSITY
    known_institution={s.casefold() for s in (*GUBKIN_LINES, UNIVERSITY)}
    for n in children(body)[:cover[0]+1]:
        if n.localName!='p':continue
        t=clean(visible_text(n));style=paragraph_style(n)
        if not t:continue
        if (n is cover[1] or ROLE.search(t) or _ACADEMIC.match(t)
                or re.match(r'^(?:студент|группа|гр\.)',t,re.I)
                or style.endswith(('FKTitleTopic','FKTitleWork','FKTitlePerson','FKTitleCity'))):
            header=False
        value=t.casefold()
        is_ministry=bool(_MINISTRY.match(t) or _SHORT_MINISTRY.fullmatch(t))
        continuation = (ministry and not institution and bool(re.match(
            r'^(?:российской федерации|федерации)(?:$|\s+федеральное\b)',t,re.I)))
        is_institution=(value in known_institution or bool(_INSTITUTION.match(t))
                        or (ministry and bool(_SHORT_GUBKIN.fullmatch(t)))
                        or (institution and bool(_GUBKIN_SUFFIX.match(t.lstrip('«"('))))
                        or (institution and bool(re.match(r'^ное учрежд[еа]?ние высшего образования$',t,re.I))))
        large=header and (is_ministry or continuation or is_institution)
        if large:
            ministry=ministry or is_ministry
            institution=institution or is_institution or (continuation and ' федеральное ' in value)
        else:
            header=False
        pp=ensure(n,'pPr')
        for rp in [ensure(pp,'rPr')]+[ensure(r,'rPr') for r in n.getElementsByTagNameNS(W,'r') if text(r)]:
            formatting(rp,profile['font'],32 if large else profile['font_half_points'])
    save(pkg,pkg.main,pkg.document)
