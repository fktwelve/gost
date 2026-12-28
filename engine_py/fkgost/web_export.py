"""One website contract for the worker and native parity/corpus checks."""
from .autonomous import format_docx
from .acceptance import compare
from .caption_edits import apply, pending


def format_site_docx(source, profile, options=None):
    values = dict(options or {})
    values.pop('title', None)
    values.pop('title_year', None)
    values.setdefault('force_toc', True)
    values.update(blank_title=True, table_title_placeholders=True, web_chapter_flow=True, web_title_contract=True, web_narrow_landscape=True)
    edits = values.pop('table_title_edits', None)
    offer_edits = values.pop('offer_table_title_edits', False) is True
    if not values.get("source_digest") and not values.get("overrides"):
        from .report_lines import recover
        source = recover(source)
    result = format_docx(source, profile, values)
    original_audit = result['independent_acceptance']
    if original_audit['status'] != 'FAIL' and edits is not None:
        result['bytes'], approved = apply(result['bytes'], edits)
        result['independent_acceptance'] = compare(source, result['bytes'], verified_caption_edits=approved)
        result['table_titles_written'] = len(approved)
        result['warnings'] = [w for w in result['warnings']
                              if not w.startswith(('Контроль: ', 'independent_acceptance_'))]
        audit = result['independent_acceptance']
        if audit['status'] != 'PASS':
            result['warnings'].extend(['independent_acceptance_'+audit['status'].lower()]
                                      + ['Контроль: '+i['code'] for i in audit['issues']])
    if (offer_edits and result['independent_acceptance']['status'] != 'FAIL'
            and any(x['code'] == 'table_title_unconfirmed'
                    for x in result['independent_acceptance']['issues'])):
        result['pending_table_titles'] = pending(result['bytes'])
    # The independent check uses final numbers after SEQ/REF renumbering.
    # Do not present an unfilled slot as a verified title on a second pass.
    for issue in result['independent_acceptance']['issues']:
        if issue['code'] == 'table_title_unconfirmed':
            numbers = issue['numbers']
            marker = 'Контроль: table_title_unconfirmed'
            detail = ','.join(numbers[:12]) + ('+' if len(numbers) > 12 else '')
            result['warnings'] = [marker + ':' + detail if w == marker else w
                                  for w in result['warnings']]
    return result
