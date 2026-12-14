"""One website contract for the worker and native parity/corpus checks."""
from .autonomous import format_docx


def format_site_docx(source, profile, options=None):
    values = dict(options or {})
    values.pop('title', None)
    values.pop('title_year', None)
    values.update(blank_title=True, table_title_placeholders=True)
    result = format_docx(source, profile, values)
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
