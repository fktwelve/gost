"""Verify the synthetic browser downloads after rendering through LibreOffice.

No claim about Microsoft Word or about unknown custom covers.
"""
import argparse,json
from pathlib import Path
import fitz


def check(pdf):
    d=fitz.open(pdf)
    assert len(d)>1, 'Expected one title sheet and further body text'
    page=d[0]
    assert abs(page.rect.width-595.28)<1 and abs(page.rect.height-841.89)<1
    lines=[line for b in page.get_text('dict')['blocks'] for line in b.get('lines',[])]
    spans=[s for line in lines for s in line['spans'] if s['text'].strip()]
    if 'Москва, [год]' in page.get_text():
        generated=True
        expected=['МИНИСТЕРСТВО НАУКИ И ВЫСШЕГО ОБРАЗОВАНИЯ','РОССИЙСКОЙ ФЕДЕРАЦИИ',
            'ФЕДЕРАЛЬНОЕ ГОСУДАРСТВЕННОЕ АВТОНОМНОЕ','ОБРАЗОВАТЕЛЬНОЕ УЧРЕЖДЕНИЕ ВЫСШЕГО ОБРАЗОВАНИЯ',
            '«РОССИЙСКИЙ ГОСУДАРСТВЕННЫЙ УНИВЕРСИТЕТ НЕФТИ И','ГАЗА (НАЦИОНАЛЬНЫЙ ИССЛЕДОВАТЕЛЬСКИЙ',
            'УНИВЕРСИТЕТ) ИМЕНИ И.М. ГУБКИНА»']
        city='Москва, [год]'
        required=['Факультет: [название факультета]','Кафедра: [название кафедры]','Дисциплина: [название дисциплины]',
                  '[Вид и номер работы]','[Тема работы]','Вариант: [номер варианта]','Выполнил:',
                  'Группа: [номер группы]','[ФИО студента]','Проверил:','[Должность и учёная степень]','[ФИО проверяющего]',city]
        assert [s['text'].strip() for s in spans[len(expected):]]==required
    else:
        generated=False;expected=['УЧЕБНЫЙ УНИВЕРСИТЕТ'];city='Москва, 2019'
        assert [s['text'].strip() for s in spans[len(expected):]]==[
            'Лабораторная работа № 4','Проверочная тема отчёта','Выполнил:','Учебный Автор',city]
    assert [s['text'].strip() for s in spans[:len(expected)]]==expected
    for i,sp in enumerate(spans):
        assert abs(sp['size']-(16 if i<len(expected) else 14))<.05,(sp['text'],sp['size'])
        # RGB black; font family is verified in the downloaded DOCX, since
        # Writer may use a metrically compatible substitute when unavailable.
        assert sp['color']==0
    assert spans[-1]['text'].strip()==city
    center=(page.rect.width+(25-15)*72/25.4)/2
    for sp in spans[:len(expected)]+spans[-1:]:
        assert abs((sp['bbox'][0]+sp['bbox'][2])/2-center)<3
    # Check the visual roles, not just character sizes.
    body_end=next(i for i,sp in enumerate(spans) if sp['text'].strip()=='Выполнил:')
    for sp in spans[len(expected):body_end]:
        assert abs((sp['bbox'][0]+sp['bbox'][2])/2-center)<3
    right_edge=page.rect.width-15*72/25.4
    for sp in spans[body_end:-1]:
        assert abs(sp['bbox'][2]-right_edge)<1
    assert [sp['text'].strip() for sp in spans if sp['flags'] & 16]==[
        '[Вид и номер работы]' if generated else 'Лабораторная работа № 4']
    assert all(not sp['flags'] & 2 for sp in spans)
    if generated:
        # Faculty/department/discipline and both role sections have no
        # intervening blank lines. Separate layout sections may have space.
        for group in (spans[len(expected):len(expected)+3],spans[body_end:-1]):
            steps=[b['origin'][1]-a['origin'][1] for a,b in zip(group,group[1:])]
            assert steps and min(steps)>0 and max(steps)-min(steps)<.2 and max(steps)<25
    assert 52 < page.rect.height-spans[-1]['origin'][1]<85
    assert not any(city in {line.strip() for line in pg.get_text().splitlines()} for pg in list(d)[1:])
    assert 'Проверочный абзац для назначения роли.' not in page.get_text()
    assert any('Проверочный абзац для назначения роли.' in p.get_text() for p in list(d)[1:])
    return {'kind':'template' if generated else 'existing','header_lines_16_pt':len(expected),
       'non_header_lines_14_pt':len(spans)-len(expected),'city_bottom_gap_points':round(page.rect.height-spans[-1]['origin'][1],1),
       'right_aligned_roles':True,'work_type_only_bold':True,'topic_upright':True,
       'first_page_footer_visibly_blank':True,'city_last_on_first_sheet':True,'body_not_on_title_sheet':True}


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('pdf',type=Path,nargs='+')
    a=p.parse_args()
    print(json.dumps([check(f) for f in a.pdf],indent=2))
