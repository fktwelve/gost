import type { FormatOptions, Reply } from './protocol';

export class DocumentWorker {
  private worker?: Worker;
  private generation = 0;

  async run(type: 'analyze' | 'format', file: File,
            receive: (reply: Reply) => void, options?: FormatOptions) {
    const jobId = ++this.generation;
    try {
      const signature = new Uint8Array(await file.slice(0, 4).arrayBuffer());
      if (jobId !== this.generation) return;
      if (signature.length !== 4 || signature[0] !== 0x50 || signature[1] !== 0x4b ||
          signature[2] !== 0x03 || signature[3] !== 0x04) {
        receive({ jobId, type: 'error', message: 'Не удалось прочитать ZIP-пакет DOCX.' });
        return;
      }
      const bytes = await file.arrayBuffer();
      if (jobId !== this.generation) return;
      const worker = this.worker ??= new Worker(
        new URL('./worker.ts', import.meta.url), { type: 'module' },
      );
      worker.onmessage = ({ data }: MessageEvent<Reply>) => {
        if (data.jobId === this.generation) receive(data);
      };
      worker.onerror = () => {
        this.stop();
        receive({ jobId, type: 'error', message: 'Браузер не смог запустить локальный обработчик.' });
      };
      worker.postMessage({ jobId, type, bytes, options }, [bytes]);
    } catch {
      if (jobId === this.generation) {
        receive({ jobId, type: 'error', message: 'Не удалось прочитать файл.' });
      }
    }
  }

  stop() {
    this.generation++;
    this.worker?.terminate();
    this.worker = undefined;
  }
}
