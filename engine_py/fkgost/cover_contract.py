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

WORK_LABEL=re.compile(r'^(?:отч[её]т\b|(?:расч[её]тно[-–]графическая|курсовая|лабораторная|практическая|контрольная) работа|домашнее задание|расч[её]тное задание)',re.I)
ROLE=re.compile(r'(?<!\w)(выполнил[аи]?|исполнитель|проверил[аи]?)\s*:',re.I)
GROUP=re.compile(r'(?<!\w)(?:студент(?:ка)?\s+группы|групп[аы]|гр\.)\s+([А-ЯЁA-Z0-9]+(?:[-–][А-ЯЁA-Z0-9]+)+)',re.I)
NAME_END=re.compile(r'(?P<name>[А-ЯЁ][а-яё-]+\s+[А-ЯЁ]\.\s*[А-ЯЁ]\.|[А-ЯЁ]\.\s*[А-ЯЁ]\.\s+[А-ЯЁ][а-яё-]+|[А-ЯЁ][а-яё-]+\s+[А-ЯЁ][а-яё-]+\s+[А-ЯЁ][а-яё-]+)\s*$',re.U)

def clean(s):return ' '.join(s.split())
def safe(p):
    # Rebuilding run text would flatten scientific superscripts/subscripts.
    # Leave these covers to the style-only formatter.
    return p.localName=='p' and all(c.localName=='pPr' or (c.localName=='r' and all(q.localName in {'rPr','t','tab','br','lastRenderedPageBreak'} for q in children(c))) for c in children(p)) and not any(p.getElementsByTagNameNS(W,k) for k in ('sectPr','vertAlign'))

_PERSON_NAME = re.compile(r'(?<![\w-])([А-ЯЁ][а-яё]+(?:-[А-ЯЁ][а-яё]+)?) +([А-ЯЁ][а-яё]+) +([А-ЯЁ][а-яё]+(?:ович|евич|овна|евна|ична|инична|ич))$')


def cover_initials(line):
    """Shorten a surname-first name only in a recognized signature block."""
    match = _PERSON_NAME.search(line)
    if not match:
        return line
    prefix = line[:match.start()]
    if prefix and not (ROLE.match(prefix) or GROUP.search(prefix) or CREDENTIAL.search(prefix)
                       or prefix.strip().lower() in ('студент', 'студентка')):
        return line
    surname, given, patronymic = match.groups()
    return f'{prefix}{surname} {given[0]}. {patronymic[0]}.'


def set_line(p,s,profile,style,align='center',before=0,bold=False):
    # Change only the label, preserving names, group codes and the topic.
    if style=='FKTitleWork':
        s=WORK_LABEL.sub(lambda m:m[0].capitalize(),s,count=1)
    elif style=='FKTitlePerson':
        s=cover_initials(s)
    if style=='FKTitlePerson' and ROLE.match(s):
        s=ROLE.sub(lambda m:m[0].capitalize(),s,count=1)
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

def _cover_person_lines(line, person):
    """Split only explicit group/credential + an unambiguous authored name."""
    name=NAME_END.search(line)
    if name is None or name.start()==0:
        return [line]
    prefix=line[:name.start()].rstrip()
    if person=='student' and GROUP.fullmatch(prefix):
        return [prefix, name['name']]
    if person=='reviewer' and CREDENTIAL.search(prefix):
        return [prefix, name['name']]
    return [line]


CREDENTIAL=re.compile(r'\b(?:доцент|профессор|ассистент|преподаватель|кандидат|доктор)\b|\b[кд]\.\s*[а-я]+\.\s*н\.|\b(?:доц|проф)\.',re.I)
ACADEMIC_LINE=re.compile(r'^(?:факультет|кафедра|курс|дисциплина|вариант)\b',re.I)
FACULTY_LINE=re.compile(r'^факультет\b',re.I)
DEPARTMENT_LINE=re.compile(r'^кафедра\b',re.I)


_FEDERAL_LEGAL=re.compile(r'^федеральное государственное (?:(?:автономное|бюджетное) )?образовательное учреждение(?: высшего образования)?$',re.I)
_NAMED_SCHOOL=re.compile(r'^[«"]?(?:институт|университет|академия) [а-яё][^.;]{4,140}$',re.I)
_TRAINING_DISCLAIMER=re.compile(r'\bсведения о(?:б)? [^.]{0,180}?\b(?:институте|университете|академии|учебном заведении)\b[^.]{0,110}?\bвымышлены\b',re.I)
_TOPIC_TAIL=re.compile(r'^(?:в|во|на|для|по|при|из|с|со|от|к|ко|о|об|над|под|между|без) [а-яё0-9«(]',re.U)


# Numeric course metadata or a positively labelled course, not an ordinary use
# of the word “курс” in the name of the department.
# Strip only unambiguous academic-year values from the discipline slot.
_YEAR_VALUE=r'(?:[1-6](?:\s*[-–](?:й|ый|ой|ий))?|I{1,3}|IV|VI?)'
_YEAR_SUFFIX=r'(?:\s+курс(?:а)?|\s*\(курс обучения\))?'
_YEAR_ROW=re.compile(r'^курс(?:\s+обучения)?(?:\s*[:：–—-]\s*|\s+)'+_YEAR_VALUE+_YEAR_SUFFIX+r'[.]?$',re.I)
_COURSE_BOUNDARY=(r'(?:курс(?:\s+обучения)?|дисциплина)\s*[:：]|курс(?:\s+обучения)?\s+'
                  +_YEAR_VALUE+_YEAR_SUFFIX+r'[.]?\s*$')
_FACULTY_SPLIT=re.compile(r'\s+(?=кафедра\b|'+_COURSE_BOUNDARY+r')',re.I)
_DEPARTMENT_SPLIT=re.compile(r'\s+(?='+_COURSE_BOUNDARY+r')',re.I)

# Accept only names that identify the exact institution in the approved template.
_GUBKIN_ID=re.compile(
    r'(?:федеральное государственное (?:автономное|бюджетное) образовательное учрежд[е]?ние высшего образования )?'
    r'[«"]?(?:(?:(?:российский государственный университет|ргу) нефти и газа|ргуни?г|ргу|губкинский университет)'
    r'(?: \((?:ниу|национальный исследовательский университет|научно[ -]исследовательский университет)\))?'
    r'(?: (?:имени|им\.?)?\s*(?:и\.\s*м\.\s*)?губкина)?|'
    r'(?:университет (?:имени|им\.?) )?(?:и\.\s*м\.\s*)?губкина)[»"]?',re.I)
def gubkin_header(lines):
    header=' '.join(lines)
    header=re.sub(r'^(?:министерство науки и высшего образования (?:российской федерации|рф)|'
                  r'министерство образования и науки российской федерации|минобрнауки (?:россии|рф)) ', '', header, flags=re.I)
    return bool(_GUBKIN_ID.fullmatch(header))

def _gubkin_heading_end(blocks):
    """Match the whole initial header, never a body or department substring."""
    stop=next((i for i,n in enumerate(blocks) if ACADEMIC_LINE.match(clean(visible_text(n)))
               or _WORK.match(clean(visible_text(n)))),None)
    if stop is None:return None
    header=_cover_rows(blocks[:stop])
    remaining=_cover_rows(blocks[stop:])
    if not header or not (any(_WORK.match(r) for r in remaining) and any(ROLE.match(r) for r in remaining)):
        return None
    return stop if gubkin_header(header) else None

def _apply_gubkin_heading(body,blocks,stop,profile):
    labels=(*MINISTRY_LINES,*GUBKIN_LINES)
    opening=blocks[:stop]
    # Keep one existing gap where possible; preserve the first academic node.
    rest=blocks[stop:]
    gap=opening[-1] if not visible_text(opening[-1]).strip() else None
    if gap is not None:opening=[p for p in opening if p is not gap]
    for label in labels:
        n=element(body,'p')
        set_line(n,label,profile,'FKTitleUniversity')
        body.insertBefore(n,opening[0])
    for n in opening:body.removeChild(n)
    return list(children(body,W,'p'))[:len(labels)+(gap is not None)+len(rest)]


def _compact_student_block(body,city,profile):
    """Reflow one explicitly labelled group and one explicitly named student."""
    blocks=children(body)
    cover=blocks[:blocks.index(city)]
    people=[n for n in cover if n.localName=='p' and paragraph_style(n)=='FKTitlePerson']
    one_pair=sum(bool(ROLE.match(visible_text(n))) for n in people)==2
    for i,role in enumerate(people[:-3]):
        if not re.fullmatch(r'Выполнил[аи]?:',visible_text(role),re.I):
            continue
        a,b,check=people[i+1:i+4]
        if not re.match(r'^Проверил[аи]?:',visible_text(check),re.I):
            continue
        authored_name=visible_text(a)
        student=re.fullmatch(r'(студент(?:ка)?)\s+(.+)',authored_name,re.I)
        group=GROUP.fullmatch(visible_text(b))
        if student and group and NAME_END.fullmatch(student[2]):
            set_line(a,student[1]+' группы '+group[1],profile,'FKTitlePerson','right')
            set_line(b,student[2],profile,'FKTitlePerson','right')
        # A singular cover role supplies gender; an unrelated group or an
        # additional author, reviewer or intervening note is not evidence.
        elif (one_pair and group and not re.match(r'^студент',group[0],re.I)
              and NAME_END.fullmatch(authored_name)
              and re.fullmatch(r'Выполнила?:',visible_text(role),re.I)
              and cover[cover.index(role)+1:cover.index(role)+4]==[a,b,check]):
            label='студентка' if visible_text(role).casefold()=='выполнила:' else 'студент'
            set_line(a,label+' группы '+group[1],profile,'FKTitlePerson','right')
            set_line(b,authored_name,profile,'FKTitlePerson','right')
        break


def _academic_prefix(rows):
    return (len(rows)>=5 and _FEDERAL_LEGAL.fullmatch(rows[0]) and _NAMED_SCHOOL.fullmatch(rows[1])
            and any(re.match(r'^(?:факультет|кафедра)\b',t,re.I) for t in rows[2:])
            and any(_WORK.match(t) for t in rows[2:])
            and any(ROLE.match(t) for t in rows[2:]))


def _cover_rows(blocks):
    return [clean(t) for n in blocks for t in visible_text(n).replace('\t','\n').splitlines() if clean(t)]


def _federal_training_cover(body,blocks):
    rows=_cover_rows(blocks)
    if tuple(rows[:2])==MINISTRY_LINES:
        rows=rows[2:]
    if not (_academic_prefix(rows) and not any(re.match(r'^(?:министерство|минобрнауки)\b',t,re.I) for t in rows)):
        return False
    # Federal legal form alone does not establish subordination. The default
    # ministry header is allowed only for explicitly fictional coursework.
    return any(_TRAINING_DISCLAIMER.search(clean(visible_text(n))) for n in children(body)[len(blocks):len(blocks)+65]
               if (n.namespaceURI,n.localName)==(W,'p'))


def recover_cover_city(pkg):
    """Lift only a legacy first-page footer consisting of an exact city line."""
    from .analyze import CITY
    from .toc import toc_header_label
    body=first(pkg.document.documentElement,W,'body')
    if find_cover(body) or protected_front(body) or not _first_footer_city(pkg):
        return False
    blocks=children(body)
    stop=next((i for i,n in enumerate(blocks[:40]) if n.localName=='p' and
               (toc_header_label(text(n)) or paragraph_style(n).endswith('FKTOCHeader'))),None)
    if stop is None or stop<5:return False
    prefix=blocks[:stop]
    if not all(safe(n) and paragraph_style(n).startswith('FKTitle') for n in prefix):
        return False
    rows=_cover_rows(prefix)
    if not (_academic_prefix(rows) or (rows and re.match(r'^министерство\b',rows[0],re.I)
            and sum(t.upper() not in MINISTRY_LINES for t in rows) >= 4
            and any(_WORK.match(t) for t in rows) and any(ROLE.match(t) for t in rows))):
        return False
    sections=pkg.document.getElementsByTagNameNS(W,'sectPr')
    ref=next(r for r in children(sections[0],W,'footerReference') if value(r,'type')=='first')
    path=pkg.rels[pkg.main][ref.getAttributeNS(REL[:-1],'id')][1]
    # Do not edit a first footer inherited by or reused in another section/story.
    effective=None;used=[]
    for i,section in enumerate(sections):
        current=next((r for r in children(section,W,'footerReference') if value(r,'type')=='first'),None)
        if current is not None:
            effective=pkg.rels[pkg.main].get(current.getAttributeNS(REL[:-1],'id'),('','',False))[1]
        flag=first(section,W,'titlePg')
        if effective==path and flag is not None and value(flag) not in ('0','false','off'):
            used.append(i)
    all_refs=[r for r in pkg.document.getElementsByTagNameNS(W,'footerReference')
              if pkg.rels[pkg.main].get(r.getAttributeNS(REL[:-1],'id'),('','',False))[1]==path]
    if used!=[0] or all_refs!=[ref]:return False
    footer=pkg.dom(path)
    items=children(footer.documentElement)
    if len(items)!=1 or not safe(items[0]) or not CITY.fullmatch(clean(visible_text(items[0]))):
        return False
    if any(items[0].getElementsByTagNameNS(W,k) for k in ('br','tab','lastRenderedPageBreak','numPr')):
        return False
    label=clean(visible_text(items[0]))
    city=element(body,'p')
    city.appendChild(text_run(city,label))
    body.insertBefore(city,blocks[stop])
    footer.documentElement.removeChild(items[0])
    footer.documentElement.appendChild(element(footer.documentElement,'p'))
    save(pkg,path,footer)
    save(pkg,pkg.main,pkg.document)
    return True


def _single_cover_gap(body,target,prior,profile):
    if prior is not None and paragraph_style(prior)=='FKTitleBlank':
        gap=prior
    else:
        gap=element(body,'p')
        set_line(gap,'',profile,'FKTitleBlank')
        body.insertBefore(gap,target)
    ensure(first(gap,W,'pPr'),'spacing',{'line':240,'lineRule':'auto'})


def complete_academic_rows(body,city,profile):
    from .title import ACADEMIC_FIELDS
    rows=children(body)
    rows=rows[:rows.index(city)]
    work=next((p for p in rows if paragraph_style(p)=='FKTitleWork'),None)
    if work is None:return
    header=rows[:rows.index(work)]
    anchor=work
    if header and paragraph_style(header[-1])=='FKTitleBlank':
        anchor=header[-1]
    for label in reversed(ACADEMIC_FIELDS):
        key=label.split(':')[0]
        pattern=r'^'+key+r'\b'
        if key=='Дисциплина':
            pattern=r'^(?:(?:по )?(?:учебной )?дисциплин[ае]|курс)\b'
        existing=next((p for p in header if re.match(pattern,clean(visible_text(p)),re.I)),None)
        if existing is None:
            existing=element(body,'p')
            body.insertBefore(existing,anchor)
            set_line(existing,label,profile,'FKTitleMain')
        elif clean(visible_text(existing)).rstrip(':').casefold()==key.casefold():
            set_line(existing,label,profile,'FKTitleMain')
        anchor=existing
    _single_cover_gap(body,anchor,anchor.previousSibling,profile)


def preserve_cover_lines(pkg,profile,blocks,city,web_title=False):
    """Format the existing title in source order without inventing fields."""
    body=blocks[0].parentNode
    work=False;person=None;seen_people=False;prior=None
    training=_federal_training_cover(body,blocks)
    heading_end=_gubkin_heading_end(blocks) if web_title else None
    compact=heading_end is not None
    if compact:
        blocks=_apply_gubkin_heading(body,blocks,heading_end,profile)
    cover_rows=_cover_rows(blocks)
    academic_years=web_title and any(_WORK.match(row) for row in cover_rows) and any(ROLE.match(row) for row in cover_rows)
    if training and tuple(_cover_rows(blocks)[:2])!=MINISTRY_LINES:
        for line in MINISTRY_LINES:
            header=element(body,'p')
            set_line(header,line,profile,'FKTitleUniversity')
            body.insertBefore(header,blocks[0])
    for p in list(blocks):
        raw=visible_text(p)
        parts=[clean(raw)] if p is city else [clean(x) for x in raw.replace('\t','\n').splitlines() if clean(x)]
        if not parts:
            # Preserve a single separator, not arbitrary vertical filler.
            if prior is not None and not visible_text(prior).strip():body.removeChild(p)
            else:
                set_line(p,'',profile,'FKTitleBlank')
                prior=p
            continue
        rows=[]
        for part in parts:
            # Only split adjacent explicitly labeled academic fields, not topic text.
            if not work and not seen_people and (FACULTY_LINE.match(part) or DEPARTMENT_LINE.match(part)):
                fields=(_FACULTY_SPLIT if FACULTY_LINE.match(part) else _DEPARTMENT_SPLIT).split(part)
            else:fields=[part]
            for field in fields:
                cuts=[m.start() for m in ROLE.finditer(field) if m.start()>0]
                for segment in [field[a:b].strip() for a,b in zip([0]+cuts,cuts+[len(field)])]:
                    m=ROLE.match(segment)
                    if m:
                        person='reviewer' if m[1].casefold().startswith('проверил') else 'student'
                        rows.append(segment[:m.end()])
                        remainder=segment[m.end():].strip()
                        if remainder:
                            for row in re.split(r'\s+/\s+(?=(?:студент(?:ка)?\s+группы|групп[аы]|гр\.)\b)',remainder,flags=re.I):
                                rows.extend(_cover_person_lines(row,person))
                    elif person and p is not city:
                        rows.extend(_cover_person_lines(segment,person))
                    else:rows.append(segment)
        if academic_years and not work and not seen_people and p is not city:
            keep=[];past_fields=False
            for line in rows:
                past_fields |= bool(_WORK.match(line) or ROLE.match(line))
                if past_fields or not _YEAR_ROW.fullmatch(line):keep.append(line)
            if not keep:
                body.removeChild(p)
                continue
            rows=keep
        target=p
        for i,line in enumerate(rows):
            if i:
                target=element(body,'p')
                body.insertBefore(target,prior.nextSibling)
            if p is city:
                if training or compact:line=re.sub(r'^(Москва)\s*[,–-]?\s*(?=\d{4})',r'\1, ',line,flags=re.I)
                style='FKTitleCity';align='center';bold=False;before=0
            else:
                isrole=bool(ROLE.match(line));academic=bool(ACADEMIC_LINE.match(line))
                iswork=bool(WORK_LABEL.match(line))
                if compact and (FACULTY_LINE.match(line) or DEPARTMENT_LINE.match(line)):
                    line=academic_sentence_case(line)
                before=0;bold=False
                if isrole or seen_people or re.match(r'^(?:студент|группа|гр\.)',line,re.I):
                    if seen_people and prior is not None and paragraph_style(prior)=='FKTitleBlank':
                        body.removeChild(prior)
                    before=650 if not seen_people else 0;seen_people=True
                    style='FKTitlePerson';align='right'
                    if re.match(r'^(?:Все ФИО\b|Учебный пример\s*[•·—-]\s*данные вымышленные)',line,re.I):style='FKTitleMain';align='center'
                elif iswork:
                    if training or compact:_single_cover_gap(body,target,prior,profile)
                    if compact:line=re.sub(r'^домашнее задание(?=\s|$)','Домашнее задание',line,flags=re.I)
                    work=True;style='FKTitleWork';align='center';bold=True
                elif academic:
                    if ((training or compact) and not work and prior is not None
                            and (paragraph_style(prior)=='FKTitleUniversity'
                                 or paragraph_style(prior)=='FKTitleBlank' and prior.previousSibling is not None
                                 and paragraph_style(prior.previousSibling)=='FKTitleUniversity')):
                        _single_cover_gap(body,target,prior,profile)
                    elif (FACULTY_LINE.match(line) and prior is not None
                            and paragraph_style(prior)=='FKTitleUniversity'):
                        # The recognized institutional block ends with one real blank paragraph.
                        gap=element(body,'p')
                        set_line(gap,'',profile,'FKTitleBlank')
                        body.insertBefore(gap,target)
                    elif (re.match(r'^вариант\b',line,re.I) and prior is not None
                            and paragraph_style(prior)=='FKTitleBlank'):
                        body.removeChild(prior)
                    style='FKTitleMain';align='center'
                elif work:
                    if (training or compact) and prior is not None:
                        if paragraph_style(prior)=='FKTitleBlank' and prior.previousSibling is not None and paragraph_style(prior.previousSibling)=='FKTitleWork':
                            body.removeChild(prior)
                        elif (paragraph_style(prior)=='FKTitleTopic' and (_TOPIC_TAIL.match(line) or (compact and re.match(r'^[а-яё]',line)))
                                and not visible_text(prior).rstrip().endswith(('.',':','!','?','»','"'))):
                            set_line(prior,clean(visible_text(prior)+' '+line),profile,'FKTitleTopic')
                            body.removeChild(target)
                            continue
                    style='FKTitleTopic';align='center'
                else:
                    style='FKTitleUniversity';align='center'
                    if compact and line.upper() in MINISTRY_LINES:line=line.upper()
            set_line(target,line,profile,style,align,before,bold)
            prior=target
    if compact:
        _compact_student_block(body,city,profile)
        complete_academic_rows(body,city,profile)
    save(pkg,pkg.main,pkg.document)
    return True

def normalize_cover(pkg,profile, missing_placeholders=True, web_title=False):
    body=first(pkg.document.documentElement,W,'body');cover=find_cover(body)
    if not cover or protected_front(body):return False
    from .title import blank_title_prefix
    if blank_title_prefix(body) is not None:return False
    blocks=children(body)[:cover[0]+1]
    if not all(safe(n) for n in blocks):return False
    if not missing_placeholders:return preserve_cover_lines(pkg,profile,blocks,cover[1],web_title=web_title)
    nonempty=[clean(line) for n in blocks for line in visible_text(n).replace("\t", "\n").splitlines() if clean(line)]
    if len(nonempty)<4 or tuple(nonempty[:2])!=MINISTRY_LINES:return False
    people_start=next((i for i,s in enumerate(nonempty[:-1]) if ROLE.search(s)),None)
    if people_start is None:return False
    people=role_rows(pkg,nonempty[people_start:-1],missing_placeholders)
    if not people:return False
    people,notes=people
    upper=nonempty[:people_start]
    # Rebuild only the simple academic cover; keep every source institutional line.
    work_index=next((i for i,s in enumerate(upper[2:],2) if WORK_LABEL.match(s)),None)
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
_MINISTRY_LABEL = re.compile(
    r'министерство (?:науки и высшего образования|образования и науки)'
    r'(?: российской федерации| рф)?|минобрнауки (?:россии|рф)', re.I)
_SHORT_GUBKIN = re.compile(
    r'^ргу нефти и газа(?: \(ниу\))? (?:имени|им\.) и\.\s*м\.\s*губкина[»"]?$', re.I)
_WORK = re.compile(
    r'^(?:домашнее задание|отч[её]т|(?:расч[её]тно[-–]графическая|курсовая|'
    r'лабораторная|контрольная|практическая) работа|расч[её]тное задание)\b',re.I)


def academic_sentence_case(line):
    """Use ordinary text for an explicit faculty/department label.

    The approved cover keeps all caps only for the ministry and university.
    Only apply this to a wholly uppercase labelled line, so already-authored
    mixed case and abbreviations are never rewritten.
    """
    if re.match(r'^(?:факультет|кафедра)\b', line, re.I) and line.isupper():
        return line[:1] + line[1:].lower()
    return line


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

def enforce_web_title_header(pkg, profile):
    from .analyze import suspected_cover
    from .references import replace_range, run_segment, segment_text
    from .title import blank_title_prefix

    body = first(pkg.document.documentElement, W, 'body')
    if blank_title_prefix(body) is not None:
        return
    if not (find_cover(body) or protected_front(body) or suspected_cover(body)):
        return
    header=[]
    for node in children(body)[:12]:
        if node.localName != 'p' or not safe(node):
            break
        label=clean(visible_text(node))
        if _ACADEMIC.match(label) or ROLE.match(label) or _WORK.match(label):
            break
        if label:
            header.append((node,label))
    if header and gubkin_header([label for _,label in header]):
        canonical=(*MINISTRY_LINES,*GUBKIN_LINES)
        if tuple(label for _,label in header)!=canonical:
            for label in canonical:
                node=element(body,'p')
                body.insertBefore(node,header[0][0])
                set_line(node,label,profile,'FKTitleUniversity')
            for node,_ in header:
                body.removeChild(node)
            save(pkg,pkg.main,pkg.document)
            return
    opening = []
    for node in children(body)[:12]:
        if node.localName in ('bookmarkStart', 'bookmarkEnd'):
            continue
        if node.localName != 'p':
            break
        label = clean(visible_text(node))
        if _ACADEMIC.match(label) or ROLE.match(label):
            break
        if label:
            opening.append((node, label))
    first_node, first_label = opening[0] if opening else (None, '')
    next_node, next_label = opening[1] if len(opening) > 1 else (None, '')
    replaced = False
    if _MINISTRY_LABEL.fullmatch(first_label):
        if safe(first_node):
            set_line(first_node, MINISTRY_LINES[0], profile, 'FKTitleUniversity')
            replaced = True
        else:
            literal = ''.join(segment_text(segment) for run in children(first_node, W, 'r')
                              if (segment := run_segment(run)) is not None)
            if clean(literal) == first_label:
                # The visible text may share its paragraph with a form logo.
                new_run = text_run(first_node, MINISTRY_LINES[0])
                formatting(ensure(new_run, 'rPr'), profile['font'], 32)
                replaced = replace_range(first_node, 0, len(literal), [new_run])
                if replaced:
                    ensure(ensure(first_node, 'pPr'), 'jc', {'val': 'center'})
    if replaced:
        anchor = first_node.nextSibling
        if next_label.casefold() == MINISTRY_LINES[1].casefold() and safe(next_node):
            set_line(next_node, MINISTRY_LINES[1], profile, 'FKTitleUniversity')
        else:
            line = element(body, 'p')
            body.insertBefore(line, anchor)
            set_line(line, MINISTRY_LINES[1], profile, 'FKTitleUniversity')
    else:
        anchor = body.firstChild
        for label in MINISTRY_LINES:
            line = element(body, 'p')
            body.insertBefore(line, anchor)
            set_line(line, label, profile, 'FKTitleUniversity')
    for node, label in opening:
        if not (safe(node) and (_INSTITUTION.match(label) or _SHORT_GUBKIN.fullmatch(label)
                or label.upper() in GUBKIN_LINES or _GUBKIN_SUFFIX.match(label))):
            continue
        props = ensure(node, 'pPr')
        ensure(props, 'jc', {'val': 'center'})
        ensure(props, 'ind', {'left': 0, 'right': 0, 'firstLine': 0, 'hanging': 0})
        for run_props in [ensure(props, 'rPr'), *(ensure(r, 'rPr') for r in children(node, W, 'r'))]:
            formatting(run_props, profile['font'], 32)
            ensure(run_props, 'caps', {'val': 1})
            ensure(run_props, 'smallCaps', {'val': 0})
    save(pkg, pkg.main, pkg.document)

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
