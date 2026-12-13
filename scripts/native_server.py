"""Local-only upload UI and native processing API. No Node installation or CDN."""
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
import argparse,threading,webbrowser,sys,json
from urllib.parse import urlsplit
from .process import process
from engine_py.fkgost.opc import Limits

HOST='127.0.0.1'; PORT=4184; ORIGIN=f'http://{HOST}:{PORT}'; LOCK=threading.Lock()
HTML=Path(__file__).with_name('native_ui.html')
class Handler(BaseHTTPRequestHandler):
    def reply(self,status,data,mime='text/plain; charset=utf-8',warnings=None):
        self.send_response(status);self.send_header('Content-Type',mime);self.send_header('Content-Length',str(len(data)));self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff');self.send_header('X-Fkgost-Build','R5');
        if warnings: self.send_header('X-Fkgost-Warnings',json.dumps(warnings,ensure_ascii=True))
        self.end_headers()
        try:self.wfile.write(data)
        except (BrokenPipeError,ConnectionResetError):pass
    def local(self):return self.headers.get('Host')==f'{HOST}:{PORT}'
    def do_GET(self):
        if not self.local():return self.reply(403,b'Forbidden')
        if self.path in ('/','/gost/'):return self.reply(200,HTML.read_bytes(),'text/html; charset=utf-8')
        if self.path=='/gost/build-id':return self.reply(200,b'R5')
        self.reply(404,b'Not found')
    def do_POST(self):
        if not self.local() or self.path!='/gost/process' or self.headers.get('Origin')!=ORIGIN or self.headers.get('X-Fkgost')!='R5':return self.reply(403,b'Forbidden')
        try:size=int(self.headers.get('Content-Length','0'))
        except ValueError:return self.reply(400,b'Invalid length')
        if not 0<size<=Limits().archive:return self.reply(413,'Документ превышает допустимый размер.'.encode())
        if not LOCK.acquire(False):return self.reply(409,'Дождитесь завершения текущей обработки.'.encode())
        try:
            self.connection.settimeout(30);data=self.rfile.read(size);self.connection.settimeout(None)
            if len(data)!=size:return self.reply(400,b'Incomplete upload')
            output,warnings=process(data,self.server.backend,lambda msg:print(msg,flush=True))
            for warning in warnings:print('Warning:',warning,flush=True)
            self.reply(200,output,'application/vnd.openxmlformats-officedocument.wordprocessingml.document',warnings)
        except Exception as exc:
            print(type(exc).__name__,exc,file=sys.stderr,flush=True)
            self.reply(422,('Обработка остановлена: '+str(exc)[:700]).encode())
        finally:LOCK.release()

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--no-browser',action='store_true');parser.add_argument('--backend',choices=['auto','word','lo'],default='auto');args=parser.parse_args()
    try:server=ThreadingHTTPServer((HOST,PORT),Handler)
    except OSError:sys.exit(f'Порт {PORT} занят. Остановите предыдущий запуск R5; старый сервер не открывается автоматически.')
    server.backend=args.backend;print(f'fkgost R5 · {ORIGIN}/gost/ · Control+C для остановки',flush=True)
    if not args.no_browser:webbrowser.open(ORIGIN+'/gost/')
    try:server.serve_forever()
    except KeyboardInterrupt:pass
    finally:server.server_close()
if __name__=='__main__':main()
