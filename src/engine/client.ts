import type { FormatOptions, Reply } from './protocol';

export class DocumentWorker {
  private worker?: Worker;
  private generation = 0;
  private idle?: ReturnType<typeof setTimeout>;
  private sameFile?: File;
  private readonly discard = () => this.stop();

  private clearIdle() {
    clearTimeout(this.idle);
    this.idle = undefined;
    this.sameFile = undefined;
    document.removeEventListener('visibilitychange', this.discard);
  }

  private afterExport(file: File, data: Extract<Reply, {type:'export'}>, repeated: boolean) {
    // At most one quick retry for this exact, small, still-selected file.
    // Invalidate all old replies even while keeping the runtime briefly warm.
    if (!this.worker || repeated || document.hidden || file.size > 1_048_576 ||
        data.bytes.byteLength > 1_048_576 || !(data.measurements.wasmBytes <= 64 * 1_048_576)) {
      this.stop();
      return;
    }
    const token = ++this.generation;
    this.worker.onmessage = null;
    this.worker.onerror = null;
    this.sameFile = file;
    document.addEventListener('visibilitychange', this.discard);
    this.idle = setTimeout(() => { if (this.generation === token) this.stop(); }, 15_000);
  }

  async run(type: 'analyze' | 'format', file: File,
            receive: (reply: Reply) => void, options?: FormatOptions) {
    const repeated = this.sameFile === file && type === 'format';
    if (repeated) this.clearIdle();
    else if (this.sameFile) this.stop();
    const jobId = ++this.generation;
    let reading = true;
    const failed = () => {
      if (jobId !== this.generation) return;
      this.stop();
      receive({ jobId, type: 'error', code: 'worker',
        message: 'Браузер прервал работу обработчика. Повторите обработку или закройте лишние вкладки.' });
    };
    try {
      const signature = new Uint8Array(await file.slice(0, 4).arrayBuffer());
      if (jobId !== this.generation) return;
      if (signature.length !== 4 || signature[0] !== 0x50 || signature[1] !== 0x4b ||
          signature[2] !== 0x03 || signature[3] !== 0x04) {
        this.stop();
        receive({ jobId, type: 'error', code: 'package', message: 'Не удалось прочитать ZIP-пакет DOCX.' });
        return;
      }
      const bytes = await file.arrayBuffer();
      if (jobId !== this.generation) return;
      reading = false;
      const worker = this.worker ??= new Worker(
        new URL('./worker.ts', import.meta.url), { type: 'module' },
      );
      worker.onmessage = ({ data }: MessageEvent<Reply>) => {
        if (jobId !== this.generation || data.jobId !== jobId) return;
        if (data.type === 'export') this.afterExport(file, data, repeated);
        if (data.type === 'error') this.stop();
        receive(data);
      };
      worker.onerror = worker.onmessageerror = failed;
      worker.postMessage({ jobId, type, bytes, options }, [bytes]);
    } catch {
      if (!reading) failed();
      else if (jobId === this.generation) {
        this.stop();
        receive({ jobId, type: 'error', code: 'read', message: 'Не удалось прочитать файл.' });
      }
    }
  }

  stop() {
    this.clearIdle();
    this.generation++;
    this.worker?.terminate();
    this.worker = undefined;
  }
}
