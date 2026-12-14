"""Renderer adapter: real Word on Mac, LibreOffice UNO on supported systems."""
import json, os, shutil, subprocess, sys
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

class Pages(dict):
    def __init__(self, data):
        super().__init__(data['pages']); self.positions=data.get('positions',{}); self.total=data.get('total_pages')

class LibreOffice:
    def __init__(self):
        self.office=os.environ.get('FKGOST_SOFFICE') or shutil.which('libreoffice') or shutil.which('soffice')
        if not self.office and sys.platform=='darwin':
            self.office='/Applications/LibreOffice.app/Contents/MacOS/soffice'
        self.python=os.environ.get('FKGOST_UNO_PYTHON') or '/usr/bin/python3'
        if not self.office or not Path(self.office).exists(): raise RuntimeError('LibreOffice not installed')
        probe=subprocess.run([self.python,'-c','import uno'],capture_output=True)
        if probe.returncode: raise RuntimeError('UNO Python not installed; use Word on macOS or install python3-uno on Linux')
    def __enter__(self):
        self.temp=TemporaryDirectory(prefix='fkgost-lo-'); self.root=Path(self.temp.name); self.pipe='fkgost_'+uuid4().hex
        port=os.environ.get('FKGOST_UNO_PORT','')
        if port and (not port.isascii() or not port.isdecimal() or not 1024<=int(port)<=65535):
            self.temp.cleanup()
            raise ValueError('FKGOST_UNO_PORT must be an unprivileged TCP port')
        self.connection='socket,host=127.0.0.1,port='+port if port else 'pipe,name='+self.pipe
        self.proc=subprocess.Popen([self.office,'-env:UserInstallation='+ (self.root/'profile').as_uri(),'--headless','--norestore','--nodefault','--nofirststartwizard','--accept='+self.connection+';urp;StarOffice.ServiceManager'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        return self
    def __exit__(self,*args):
        self.proc.terminate()
        try: self.proc.wait(timeout=5)
        except subprocess.TimeoutExpired: self.proc.kill();self.proc.wait()
        self.temp.cleanup()
    def measure(self, package):
        from engine_py.fkgost.word import save
        save(package,package.main,package.document)
        path=self.root/'measure.docx'; path.write_bytes(package.write())
        out=subprocess.run([self.python,str(Path(__file__).with_name('lo_measure.py')),str(path),self.connection],capture_output=True,text=True,timeout=60)
        if out.returncode:
            error=out.stderr.strip().splitlines()
            reason=error[-1] if error else 'no renderer diagnostic'
            raise RuntimeError(f'LibreOffice layout measurement failed: {reason}')
        return Pages(json.loads(out.stdout))
