"""Loopback-only static server and optional local PDF import. No Word automation."""
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit,unquote
import argparse,mimetypes,sys,webbrowser,threading,importlib.util
ROOT=Path(__file__).resolve().parents[1]/'dist'
PREVIEW=ROOT.parent/'dist-rc4-preview'
DEMO=ROOT.parent/'dist-pdf-demo'
PORT=4187
HOST='127.0.0.1'
ORIGIN=f'http://{HOST}:{PORT}'
PDF_LOCK=threading.BoundedSemaphore(1)
class Handler(BaseHTTPRequestHandler):
    def authorized(self):return self.headers.get('Host')==f'{HOST}:{PORT}'
    def reply(self,status,data,mime='text/plain; charset=utf-8',headers=None):
        if isinstance(data,str):data=data.encode('utf-8')
        self.send_response(status);self.send_header('Content-Type',mime);self.send_header('Content-Length',str(len(data)));self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff')
        for k,v in (headers or {}).items():self.send_header(k,str(v))
        self.end_headers()
        if self.command!='HEAD':
            try:self.wfile.write(data)
            except (BrokenPipeError,ConnectionResetError):pass
    def do_GET(self):
        if not self.authorized():self.send_error(403);return
        path=unquote(urlsplit(self.path).path)
        if path in ('/','/gost/'):path='/gost/index.html'
        if path=='/gost/build-id':self.reply(200,'full-16');return
        if not path.startswith('/gost/'):self.send_error(404);return
        key=path[len('/gost/'):]
        # The explicitly opted-in preview has its own entry point and assets.
        # Only generic runtime and license files are shared with the public build.
        root=ROOT
        browser_build=getattr(self.server,'browser_build',None)
        if browser_build is not None:
            if key=='index.html' or key.startswith('assets/'):root=browser_build
            elif not key.startswith(('runtime-0.27.0/','licenses/')):self.send_error(404);return
        target=(root/key).resolve()
        if root not in target.parents or not target.is_file():self.send_error(404);return
        mime={'.js':'text/javascript','.mjs':'text/javascript','.wasm':'application/wasm'}.get(target.suffix,mimetypes.guess_type(target.name)[0] or 'application/octet-stream')
        self.reply(200,target.read_bytes(),mime)
    do_HEAD=do_GET
    def do_POST(self):
        if getattr(self.server,'browser_build',None) is not None:self.send_error(405);return
        if not self.authorized() or self.headers.get('Origin') not in (ORIGIN,None) or self.headers.get('X-fkgost-pdf-import')!='1':self.send_error(403);return
        if self.path!='/gost/import-pdf':self.send_error(404);return
        if self.headers.get('Content-Type','').split(';')[0]!='application/pdf':self.reply(415,'Ожидается PDF.');return
        try:n=int(self.headers.get('Content-Length','0'))
        except ValueError:n=0
        if not 0<n<=20*1024*1024:self.reply(413,'Выберите PDF до 20 МБ.');return
        if not PDF_LOCK.acquire(blocking=False):self.reply(429,'Другой PDF ещё обрабатывается.');return
        try:
            if not all(importlib.util.find_spec(m) for m in ('fitz','docx')):
                self.reply(503,'Импорт PDF пока не установлен. Закройте сервер, откройте «Включить импорт PDF.command», затем запустите fkgost full-16. DOCX работает без установки этих модулей.');return
            from .pdf_import import convert
            data=self.rfile.read(n)
            if not data.startswith(b'%PDF-') or len(data)!=n:self.reply(422,'Повреждённый или неподдерживаемый PDF.');return
            out,report=convert(data,delivery=True)
            if any(v.get('internal_links_unverified') or v.get('attachments_not_transferred') for v in report):
                self.reply(422,'Ссылки или вложения PDF не переносятся надёжно. Выдача DOCX остановлена.');return
            if any(v.get('preserved_footer_candidate') for v in report):
                self.reply(422,'Назначение нижних чисел PDF не подтверждено. Выдача DOCX остановлена.');return
            self.reply(200,out,'application/vnd.openxmlformats-officedocument.wordprocessingml.document',{'X-fkgost-pdf-pages':len(report),'X-fkgost-pdf-raster-pages':sum(p['kind']=='raster' for p in report),'X-fkgost-pdf-visuals':sum(p['visuals'] for p in report),'X-fkgost-pdf-tables':sum(p['tables'] for p in report)})
        except Exception as e:
            # Never include paths or contents of user files in the response.
            print('PDF import:',type(e).__name__,file=sys.stderr,flush=True)
            self.reply(422,str(e) if isinstance(e,ValueError) else 'Не удалось безопасно восстановить PDF. Исходный файл не изменён.')
        finally:PDF_LOCK.release()
def main():
    parser=argparse.ArgumentParser();parser.add_argument('--no-browser',action='store_true')
    modes=parser.add_mutually_exclusive_group()
    modes.add_argument('--pdf-preview',action='store_true',help='Экспериментальный импорт PDF на этом устройстве, без отправки документа на сервер.')
    modes.add_argument('--pdf-demo',action='store_true',help='Локально открыть сборку с вкладками DOCX и PDF-демо.')
    args=parser.parse_args()
    browser_build=DEMO if args.pdf_demo else PREVIEW if args.pdf_preview else None
    if browser_build is not None and not ((browser_build/'index.html').is_file() and (browser_build/'assets').is_dir()):
        sys.exit('Не найдена локальная сборка PDF. Распакуйте архив полностью.')
    if not (ROOT/'index.html').is_file():sys.exit('Не найдена папка dist. Распакуйте архив полностью.')
    try:server=ThreadingHTTPServer((HOST,PORT),Handler)
    except OSError:sys.exit('Порт 4187 занят. Закройте предыдущий запуск full-16.')
    server.browser_build=browser_build
    url=ORIGIN+'/gost/';print('fkgost full-16: '+url,flush=True)
    if not args.no_browser:webbrowser.open(url)
    try:server.serve_forever()
    except KeyboardInterrupt:pass
    finally:server.server_close()
if __name__=='__main__':main()
