import unittest,sys
from pathlib import Path
sys.path.insert(0,str(Path.cwd()))
def flatten(s):
    for t in s:
        if isinstance(t,unittest.TestSuite):yield from flatten(t)
        else:yield t
alltests=unittest.defaultTestLoader.discover('tests',top_level_dir='.')
selected=[]; excluded=[]
for t in flatten(alltests):
    ident=t.id().lower()
    (excluded if 'pdf' in ident else selected).append(t)
print(f'DOCX/общие тесты: {len(selected)}; PDF исключено: {len(excluded)}',flush=True)
r=unittest.TextTestRunner(verbosity=2).run(unittest.TestSuite(selected));sys.exit(not r.wasSuccessful())
