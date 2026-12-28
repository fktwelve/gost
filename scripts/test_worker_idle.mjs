// Run with Node 24. Exercise client lifetimes independently of Pyodide and wall time.
import assert from 'node:assert/strict';
import { DocumentWorker } from '../src/engine/client.ts';

const MiB = 1_048_576;
const file = (size = 4) => new File([
  Uint8Array.of(0x50, 0x4b, 0x03, 0x04), new Uint8Array(size - 4),
], 'same-name.docx');
const timers = new Map();
let serial = 0, last;
globalThis.document = Object.assign(new EventTarget(), {hidden:false});
globalThis.setTimeout = (fn, delay) => {
  assert.equal(delay, 15_000);
  timers.set(++serial, fn);
  return serial;
};
globalThis.clearTimeout = id => timers.delete(id);
globalThis.Worker = class {
  constructor() { last = this; this.closed = false; }
  postMessage(data) { assert(!this.closed); this.jobId = data.jobId; }
  terminate() { assert(!this.closed); this.closed = true; }
  deliver(overrides = {}) {
    const data = {type:'export', jobId:this.jobId, bytes:new ArrayBuffer(16),
      measurements:{wasmBytes:50*MiB}, ...overrides};
    const notify = this.onmessage;
    notify({data});
    return () => notify({data});
  }
};

for (const [label, input, overrides] of [
  ['large input', file(MiB + 1), {}],
  ['large result', file(), {bytes:new ArrayBuffer(MiB + 1)}],
  ['large heap', file(), {measurements:{wasmBytes:64*MiB + 1}}],
  ['unknown heap', file(), {measurements:{}}],
  ['hidden', file(), {}],
]) {
  document.hidden = label === 'hidden';
  const client = new DocumentWorker();
  await client.run('format', input, () => {});
  last.deliver(overrides);
  assert(last.closed, label);
  assert.equal(timers.size, 0, label);
  document.hidden = false;
}

for (const label of ['expiry','visibility','stop','replacement','analyze','retry','retry-cancel','retry-fail']) {
  const client = new DocumentWorker(), input = file();
  const events = [], receive = reply => events.push(reply);
  await client.run('format', input, receive);
  const old = last, replay = old.deliver();
  assert(!old.closed);
  assert.equal(timers.size, 1);
  const [expire] = timers.values();
  replay();
  assert.equal(events.length, 1, 'completed export must not be delivered twice');
  if (label === 'expiry') expire();
  if (label === 'visibility') document.dispatchEvent(new Event('visibilitychange'));
  if (label === 'stop') client.stop();
  if (label === 'replacement' || label === 'analyze') {
    if (label === 'replacement') await client.run('format', file(), receive);
    else await client.run('analyze', input, receive);
    assert.notEqual(last, old);
    replay();
    assert.equal(events.length, 1);
    client.stop();
  }
  if (label.startsWith('retry')) {
    await client.run('format', input, receive);
    assert.equal(last, old);
    expire(); // a queued old timer cannot stop the replacement operation
    assert(!old.closed);
    replay();
    assert.equal(events.length, 1);
    if (label === 'retry-cancel') {
      const notify = last.onmessage, jobId = last.jobId;
      client.stop();
      notify({data:{jobId, type:'export'}});
      assert.equal(events.length, 1);
    } else {
      last.deliver(label === 'retry-fail' ? {type:'error'} : {});
      assert.equal(events.length, 2);
    }
  }
  assert(old.closed, label);
  assert.equal(timers.size, 0, label);
}
for (const reason of ['package', 'python', 'onerror', 'onmessageerror']) {
  const client = new DocumentWorker(), events = [];
  const input = file(5 * MiB);
  await client.run('format', input, reply => events.push(reply));
  const original = last, notify = original.onmessage;
  if (reason.startsWith('on')) original[reason]();
  else original.deliver({type:'error', code:reason});
  assert(original.closed);
  assert.equal(events[0].code, reason.startsWith('on') ? 'worker' : reason);
  await client.run('format', input, reply => events.push(reply));
  assert.notEqual(last, original);
  notify({data:{jobId:original.jobId, type:'export'}});
  assert.equal(events.length, 1);
  last.deliver();
  assert.equal(events.length, 2);
  assert(last.closed);
}

{
  const client = new DocumentWorker(), events = [];
  const pending = Promise.withResolvers();
  const slow = file();
  slow.arrayBuffer = () => pending.promise;
  const job = client.run('format', slow, reply => events.push(reply));
  await new Promise(resolve => setImmediate(resolve));
  client.stop();
  await client.run('format', file(), reply => events.push(reply));
  const replacement = last;
  pending.resolve(new ArrayBuffer(4));
  await job;
  assert.equal(last, replacement);
  last.deliver();
  assert.equal(events.length, 1);
  client.stop();
}
console.log('PASS: 18 repeat, cancellation and disposal controls.');
