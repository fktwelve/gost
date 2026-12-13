import argparse,os,unittest
from pathlib import Path

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--fixture',type=Path,default=Path('private_fixtures/zalupa.docx'));parser.add_argument('--real-layout',action='store_true');args=parser.parse_args()
    if args.fixture.is_file():os.environ['FKGOST_REGRESSION_DOCX']=str(args.fixture.resolve())
    else:parser.error('Regression fixture missing; provide --fixture')
    if args.real_layout:os.environ['FKGOST_REAL_LAYOUT']='lo'
    result=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.discover('tests'));raise SystemExit(not result.wasSuccessful())
if __name__=='__main__':main()
