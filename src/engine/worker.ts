import profile from '../../profiles/default.json';
import type { Analysis, ExportInfo, Reply, Request } from './protocol';

const modules = import.meta.glob<string>('../../engine_py/fkgost/*.py', {
  eager: true, import: 'default', query: '?raw',
});
let runtime: Promise<Awaited<ReturnType<typeof import('pyodide').loadPyodide>>> | undefined;

async function initialize() {
  const indexURL = new URL(import.meta.env.BASE_URL + 'runtime-0.27.0/', self.location.href).href;
  const { loadPyodide }: typeof import('pyodide') = await import(/* @vite-ignore */ indexURL + 'pyodide.mjs');
  const py = await loadPyodide({ indexURL });
  py.FS.mkdirTree('/home/pyodide/fkgost');
  for (const [path, content] of Object.entries(modules)) {
    py.FS.writeFile('/home/pyodide/fkgost/' + path.split('/').pop(), content);
  }
  py.runPython(`
import json
from fkgost.autonomous import analyze
from fkgost.web_export import format_site_docx
from fkgost.opc import PackageError

def fkgost_job(operation, source, profile, options):
    try:
        if operation == "analyze":
            return json.dumps(analyze(source.to_bytes(), json.loads(profile))), None
        result = format_site_docx(source.to_bytes(), json.loads(profile), json.loads(options))
        if result.get("independent_acceptance", {}).get("status") == "FAIL":
            raise PackageError("Независимая проверка выявила изменение защищённых данных. Выдача файла остановлена; исходник не изменён.")
        output = result.pop("bytes")
        # The UI only needs the audit and notices, not two full paragraph maps.
        result.pop("recognition", None)
        return json.dumps(result), output
    except PackageError as error:
        return json.dumps({"error": str(error)}), None
`);
  return py;
}

function send(reply: Reply, transfer: ArrayBuffer[] = []) {
  (self as unknown as { postMessage: (message: Reply, transfer: ArrayBuffer[]) => void })
    .postMessage(reply, transfer);
}

self.onmessage = async ({ data }: MessageEvent<Request>) => {
  const { jobId, type, bytes, options } = data;
  let initMs = 0;
  let stage: 'runtime' | 'python' | 'export' = 'runtime';
  try {
    const start = performance.now();
    if (!runtime) {
      send({ jobId, type: 'progress', phase: 'runtime' });
      runtime = initialize().catch(error => {
        runtime = undefined;
        throw error;
      });
    }
    const py = await runtime;
    stage = 'python';
    initMs = performance.now() - start;
    send({ jobId, type: 'progress', phase: type });
    const job = py.globals.get('fkgost_job');
    let reply;
    try {
      reply = job(type, new Uint8Array(bytes), JSON.stringify(profile), JSON.stringify(options ?? {}));
      stage = 'export';
      const details: Analysis | ExportInfo | { error: string } = JSON.parse(reply.get(0));
      const measurements = {
        initMs, processingMs: performance.now() - start - initMs,
        wasmBytes: (py as unknown as { _module: { HEAPU8: Uint8Array } })._module.HEAPU8.buffer.byteLength,
      };
      if ('error' in details) {
        send({ jobId, type: 'error', code: 'package', message: details.error });
      } else if (type === 'analyze') {
        send({ jobId, type: 'analysis', analysis: details as Analysis, measurements });
      } else {
        const payload = reply.get(1);
        try {
          const output = payload.toJs() as Uint8Array<ArrayBuffer>;
          send({ jobId, type: 'export', info: details as ExportInfo,
            bytes: output.buffer, measurements }, [output.buffer]);
        } finally {
          payload.destroy();
        }
      }
    } finally {
      reply?.destroy();
      job.destroy();
    }
  } catch {
    const messages = {
      runtime: 'Не удалось загрузить обработчик Word. Проверьте соединение и повторите попытку.',
      python: 'Не удалось обработать документ. Повторите попытку или выберите другой файл.',
      export: 'Не удалось подготовить файл для скачивания. Повторите обработку.',
    };
    send({ jobId, type: 'error', code: stage, message: messages[stage] });
  }
};
