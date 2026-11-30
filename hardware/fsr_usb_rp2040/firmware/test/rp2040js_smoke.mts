/*
 * Smoke test of fsr_usb.uf2 in the rp2040js emulator (https://github.com/wokwi/rp2040js).
 * Run with ./run_emulator_smoke.sh (pins rp2040js v1.4.3).
 *
 *   usage: tsx rp2040js_smoke.mts <rp2040js dir> <fsr_usb.uf2> <stream dump out>
 *
 * What it checks (simulated time, the emulator runs the real firmware binary):
 *   - USB enumeration, DTR -> banner, CSV stream at 200 Hz (dt = 5000 us)
 *   - ADC round robin mapping F1..F4 = ADC0..3 and scaling (code * 16)
 *   - INFO / STATS / unknown command replies
 *   - RATE 1000 (dt = 1000 us), OS 64, MODE BIN (CRC-checked frames), MODE CSV
 *   - DTR drop -> no data; DTR again -> new banner, seq continues with a gap
 *   - a host that stops reading, then closes and reopens the port: at most the one
 *     64-byte packet already in the endpoint arrives before the banner
 *   - a reply flood that overflows the reply buffer: explicit "# ERR reply overflow"
 *     line and reply_overflow counter in STATS
 *   - BOOT -> bootrom reset_usb_boot (watchdog-triggered reboot), and
 *     no watchdog reset at any other time
 * The raw byte stream is written to <stream dump out> so the Python host
 * parser can be tested on real firmware output.
 */
import { readFileSync, writeFileSync } from 'fs';
import path from 'path';
import { pathToFileURL } from 'url';

const [rpjsDir, uf2Path, dumpPath] = process.argv.slice(2);
if (!rpjsDir || !uf2Path || !dumpPath) {
  console.error('usage: tsx rp2040js_smoke.mts <rp2040js dir> <fsr_usb.uf2> <dump out>');
  process.exit(2);
}
const imp = (p: string) => import(pathToFileURL(path.join(rpjsDir, p)).href);
const { Simulator } = await imp('src/simulator.ts');
const { USBCDC } = await imp('src/usb/cdc.ts');
const { RPADC } = await imp('src/peripherals/adc.ts');
const { RPDMA } = await imp('src/peripherals/dma.ts');
const { ConsoleLogger, LogLevel } = await imp('src/utils/logging.ts');
const { bootromB1 } = await imp('demo/bootrom.ts');

// rp2040js 1.4.3 bug: the round-robin AINSEL update masks the channel with
// CS_AINSEL_SHIFT (12) instead of CS_AINSEL_MASK (7), so channels 1..3 read as 0.
Object.defineProperty(RPADC.prototype, 'activeChannel', {
  configurable: true,
  get(this: any) {
    return (this.cs >> 12) & 7;
  },
  set(this: any, ch: number) {
    this.cs = (this.cs & ~(7 << 12)) | ((ch & 7) << 12);
  },
});

// rp2040js 1.4.3 does not implement reading CHAN_ABORT (returns 0xFFFFFFFF);
// its abort is instantaneous, so "no abort in progress" (0) is the right value.
const dmaRead = RPDMA.prototype.readUint32;
RPDMA.prototype.readUint32 = function (this: any, offset: number) {
  return offset === 0x444 ? 0 : dmaRead.call(this, offset);
};

const sim = new Simulator();
const mcu = sim.rp2040;
mcu.loadBootrom(bootromB1);
mcu.logger = new ConsoleLogger(LogLevel.Error);

// --- load the UF2 ---------------------------------------------------------
const uf2 = readFileSync(uf2Path);
for (let off = 0; off + 512 <= uf2.length; off += 512) {
  const b = uf2.subarray(off, off + 512);
  if (b.readUInt32LE(0) !== 0x0a324655 || b.readUInt32LE(4) !== 0x9e5d5157) throw new Error('bad UF2 block');
  const addr = b.readUInt32LE(12);
  const size = b.readUInt32LE(16);
  mcu.flash.set(b.subarray(32, 32 + size), addr - 0x10000000);
}

// --- test stimulus ----------------------------------------------------------
let adcCodes = [1000, 2000, 3000, 4000];
const setAdc = (v: number[]) => {
  adcCodes = v;
  for (let i = 0; i < 4; i++) mcu.adc.channelValues[i] = v[i];
};
setAdc(adcCodes);

let watchdogAt: number | null = null;
const watchdog = (mcu as any).peripherals[0x40058]; // RPWatchdog
watchdog.onWatchdogTrigger = () => {
  // a real chip resets here (which also disables the watchdog); rp2040js would
  // otherwise re-fire the expired alarm forever, so stop the timer ourselves.
  if (watchdogAt === null) watchdogAt = sim.clock.nanos / 1e6;
  watchdog.timer.enable = false;
  watchdog.alarm.enable = false;
  sim.stop();
};

const cdc = new USBCDC(mcu.usbCtrl);
let connectedAt: number | null = null;
cdc.onDeviceConnected = () => {
  connectedAt = sim.clock.nanos / 1e6;
};
const rx: number[] = [];
const rxTimes: number[] = []; // ms of sim time per received chunk start index
cdc.onSerialData = (buf: Uint8Array) => {
  rxTimes.push(rx.length, sim.clock.nanos / 1e6);
  for (const x of buf) rx.push(x);
};
const send = (s: string) => {
  for (const ch of Buffer.from(s)) cdc.sendSerialByte(ch);
};
const setDTR = (on: boolean) => (cdc as any).cdcSetControlLineState(on ? 3 : 0);

// A host that stops polling the CDC data IN endpoint (Linux: the program stopped reading, so the
// tty/URBs back up). Buffers the device arms on EP2 IN stay "armed" until resumeIn().
const usb: any = mcu.usbCtrl;
const origDPRAM = usb.DPRAMUpdated.bind(usb);
let inPaused = false;
const stashed: [number, number][] = [];
usb.DPRAMUpdated = (offset: number, value: number) => {
  const AVAILABLE = 1 << 10;
  const isEp2In = offset >= 0x80 && offset < 0x100 && !(offset & 4) && ((offset - 0x80) >> 3) === 2;
  if (inPaused && isEp2In && value & (AVAILABLE | (AVAILABLE << 16))) {
    stashed.push([offset, value]);
    return;
  }
  origDPRAM(offset, value);
};
const pauseIn = () => {
  inPaused = true;
};
const resumeIn = () => {
  inPaused = false;
  for (const [o, v] of stashed.splice(0)) origDPRAM(o, v);
};

type Ev = { at: number; label: string; fn: () => void; mark?: number };
const events: Ev[] = [
  { at: 400, label: 'INFO', fn: () => send('INFO\n') },
  { at: 600, label: 'ADC change', fn: () => setAdc([0, 4095, 123, 2048]) },
  { at: 800, label: 'RATE 1000', fn: () => send('rate 1000\n') },
  { at: 1000, label: 'MODE BIN', fn: () => send('MODE BIN\n') },
  { at: 1200, label: 'MODE CSV + STATS', fn: () => send('MODE CSV\nSTATS\n') },
  { at: 1300, label: 'OS 64', fn: () => send('OS 64\n') },
  { at: 1400, label: 'DTR off', fn: () => setDTR(false) },
  { at: 1600, label: 'DTR on', fn: () => setDTR(true) },
  { at: 1700, label: 'RATE 2000', fn: () => send('RATE 2000\n') },
  { at: 1820, label: 'echo', fn: () => send('123,456789,1,2,3,4\n# OK RATE rate_hz=2000\n\xa5Z\x01\n') },
  { at: 1850, label: 'BOGUS', fn: () => send('BOGUS\n') },
  { at: 1870, label: 'STATS 2', fn: () => send('STATS\n') },
  { at: 1880, label: 'pause IN (program stops reading)', fn: pauseIn },
  { at: 1920, label: 'DTR off (program killed)', fn: () => setDTR(false) },
  { at: 1950, label: 'reopen: DTR on + IN', fn: () => { setDTR(true); resumeIn(); } },
  { at: 1990, label: 'reply flood', fn: () => send('HELP;HELP;HELP;HELP;HELP;HELP;INFO\n') },
  { at: 2040, label: 'STATS 3', fn: () => send('STATS\n') },
  { at: 2060, label: 'RATE 5000 (invalid)', fn: () => send('RATE 5000\n') },
  { at: 2090, label: 'RATE 1', fn: () => send('RATE 1\n') },
  { at: 2120, label: 'BOOT', fn: () => send('BOOT\n') },
];
const END_MS = 2600;

// --- run --------------------------------------------------------------------
const wall0 = Date.now();
mcu.core.PC = 0x10000000;
sim.stopped = false;
const cycleNanos = 1e9 / 125e6;
let evIdx = 0;
let nextLog = 0;
const WALL_LIMIT_MS = Number(process.env.SMOKE_WALL_LIMIT_MS ?? 300000);
while (!sim.stopped) {
  for (let i = 0; i < 20000 && !sim.stopped; i++) {
    if (mcu.core.waiting) {
      sim.clock.tick(sim.clock.nanosToNextAlarm);
    } else {
      sim.clock.tick(mcu.core.executeInstruction() * cycleNanos);
    }
  }
  const ms = sim.clock.nanos / 1e6;
  if (process.env.SMOKE_VERBOSE && ms >= nextLog) {
    console.log(`t=${ms.toFixed(1)} ms PC=${(mcu.core.PC >>> 0).toString(16)} rx=${rx.length} wall=${Date.now() - wall0} ms`);
    nextLog += 50;
  }
  if (Date.now() - wall0 > WALL_LIMIT_MS) {
    console.log(`wall-clock limit hit at t=${ms.toFixed(1)} ms, PC=${(mcu.core.PC >>> 0).toString(16)}`);
    break;
  }
  while (evIdx < events.length && ms >= events[evIdx].at) {
    events[evIdx].mark = rx.length;
    events[evIdx].fn();
    evIdx++;
  }
  if (ms >= END_MS) break;
}
const simMs = sim.clock.nanos / 1e6;
console.log(`simulated ${simMs.toFixed(1)} ms in ${((Date.now() - wall0) / 1000).toFixed(1)} s wall`);
writeFileSync(dumpPath, Buffer.from(rx));

// --- decode (mixed CSV text / binary frames) ------------------------------
function crc16(d: Uint8Array) {
  let c = 0xffff;
  for (const x of d) {
    c ^= x << 8;
    for (let k = 0; k < 8; k++) c = c & 0x8000 ? ((c << 1) ^ 0x1021) & 0xffff : (c << 1) & 0xffff;
  }
  return c;
}
type Item =
  | { kind: 'text'; pos: number; text: string }
  | { kind: 'sample'; pos: number; bin: boolean; seq: number; t: number; f: number[]; flags: number }
  | { kind: 'bad'; pos: number; what: string };
const items: Item[] = [];
const data = Uint8Array.from(rx);
let i = 0;
while (i < data.length) {
  if (data[i] === 0xa5) {
    if (i + 4 > data.length) break;
    const len = data[i + 3];
    if (data[i + 1] !== 0x5a || i + 6 + len > data.length) {
      items.push({ kind: 'bad', pos: i, what: 'sync' });
      i++;
      continue;
    }
    const crc = data[i + 4 + len] | (data[i + 5 + len] << 8);
    if (crc16(data.subarray(i + 2, i + 4 + len)) !== crc) {
      items.push({ kind: 'bad', pos: i, what: 'crc' });
      i++;
      continue;
    }
    const pl = Buffer.from(data.subarray(i + 4, i + 4 + len));
    if (data[i + 2] === 1)
      items.push({
        kind: 'sample', pos: i, bin: true, seq: pl.readUInt32LE(0), t: pl.readUInt32LE(4),
        f: [0, 1, 2, 3].map((k) => pl.readUInt16LE(8 + 2 * k)), flags: pl.readUInt16LE(16),
      });
    else items.push({ kind: 'text', pos: i, text: pl.toString('latin1') });
    i += 6 + len;
  } else {
    let j = i;
    while (j < data.length && data[j] !== 0x0a && data[j] !== 0xa5) j++;
    if (j >= data.length) break;
    const line = Buffer.from(data.subarray(i, j)).toString('latin1').replace(/\r$/, '');
    if (line.length === 0 && data[j] === 0x0a) { // empty lines are allowed (the banner starts with one)
      i = j + 1;
      continue;
    }
    if (data[j] === 0xa5) {
      items.push({ kind: 'bad', pos: i, what: 'fragment ' + line });
      i = j;
      continue;
    }
    if (line.startsWith('#')) items.push({ kind: 'text', pos: i, text: line });
    else {
      const p = line.split(',').map(Number);
      if (p.length === 6 && p.every(Number.isInteger))
        items.push({ kind: 'sample', pos: i, bin: false, seq: p[0], t: p[1], f: p.slice(2), flags: 0 });
      else items.push({ kind: 'bad', pos: i, what: 'line ' + line });
    }
    i = j + 1;
  }
}

// --- checks -----------------------------------------------------------------
let failures = 0;
const check = (ok: boolean, what: string) => {
  console.log(`${ok ? 'PASS' : 'FAIL'}  ${what}`);
  if (!ok) failures++;
};
const at = (label: string) => events.find((e) => e.label === label)!.mark ?? Infinity;
const samples = items.filter((x) => x.kind === 'sample') as Extract<Item, { kind: 'sample' }>[];
const texts = items.filter((x) => x.kind === 'text') as Extract<Item, { kind: 'text' }>[];
const bad = items.filter((x) => x.kind === 'bad');
const between = (a: number, b: number) => samples.filter((s) => s.pos >= a && s.pos < b);
const dts = (ss: typeof samples) => ss.slice(1).map((s, k) => (s.t - ss[k].t) >>> 0);
const seqOk = (ss: typeof samples) => ss.slice(1).every((s, k) => s.seq === ss[k].seq + 1);
const allEq = (xs: number[], v: number) => xs.length > 0 && xs.every((x) => x === v);

console.log(`USB connected at ${connectedAt?.toFixed(1)} ms; ${rx.length} bytes; ${samples.length} samples; ` +
  `${texts.length} text lines; ${bad.length} bad items`);
for (const t of texts) console.log('   ' + t.text);
check(connectedAt !== null, 'USB enumerated');
check(texts.length > 0 && texts[0].text.startsWith('# FSR Hand Sensor fw'), 'banner first');
const ph1 = between(0, at('ADC change'));
check(ph1.length > 30, `200 Hz phase has samples (${ph1.length})`);
check(seqOk(ph1), '200 Hz phase: seq increments by 1');
check(allEq(dts(ph1), 5000), `200 Hz phase: dt = 5000 us (${[...new Set(dts(ph1))]})`);
check(ph1.slice(1).every((s) => s.f.join() === '16000,32000,48000,64000'), 'F1..F4 = ADC0..3 x16 (1000,2000,3000,4000)');
const ph2 = between(at('ADC change') + 200, at('RATE 1000'));
check(ph2.length > 0 && ph2.slice(2).every((s) => s.f.join() === '0,65520,1968,32768'), 'new ADC values 0,4095,123,2048 -> 0,65520,1968,32768');
check(texts.some((t) => t.text === '# INFO begin') && texts.some((t) => t.text === '# INFO end'), 'INFO block');
check(texts.some((t) => t.text.startsWith('# usb_serial=')), 'INFO has usb_serial');
check(texts.some((t) => t.text.startsWith('# OK RATE rate_hz=1000 oversample=16 rate_actual_hz=1000.000')), 'RATE 1000 acknowledged');
const ph3 = between(at('RATE 1000') + 100, at('MODE BIN'));
check(ph3.length > 50 && allEq(dts(ph3.slice(2)), 1000), `1 kHz phase: dt = 1000 us (${[...new Set(dts(ph3.slice(2)))]})`);
const binS = samples.filter((s) => s.bin);
check(binS.length > 100, `binary frames decoded with valid CRC (${binS.length})`);
check(seqOk(binS) && allEq(dts(binS), 1000), 'binary: seq +1, dt 1000');
check(texts.some((t) => t.text === '# OK MODE BIN'), 'MODE BIN ack (as binary text frame)');
check(texts.some((t) => t.text === '# OK MODE CSV'), 'MODE CSV ack');
check(texts.some((t) => t.text.startsWith('# STATS frames=')), 'STATS line');
const lags = texts.map((t) => /isr_lag_max_us=(\d+)/.exec(t.text)).filter(Boolean).map((m) => Number(m![1]));
check(lags.length > 0 && Math.max(...lags) <= 10, `computed timestamps agree with the CPU clock within 10 us (isr_lag_max_us=${lags})`);
check(texts.some((t) => /^# usb_serial=[0-9A-F]{16}$/.test(t.text)), 'usb_serial is 16 hex digits (0000... in the emulator: no flash unique-ID command)');
check(texts.some((t) => t.text.startsWith('# OK OS rate_hz=1000 oversample=64')), 'OS 64 acknowledged');
const ph4 = between(at('OS 64') + 100, at('DTR off'));
check(ph4.length > 20 && ph4.slice(2).every((s) => s.f.join() === '0,65520,1968,32768'), 'OS 64 keeps the same scale');
const offOn = between(at('DTR off') + 200, at('DTR on'));
check(offOn.length === 0, `no data while DTR is low (${offOn.length} samples)`);
const afterOn = items.filter((x) => x.pos >= at('DTR on'));
check(afterOn.length > 0 && afterOn[0].kind === 'text' && (afterOn[0] as any).text.startsWith('# FSR Hand Sensor fw'), 'banner again after DTR');
const re = between(at('DTR on'), at('BOGUS'));
const gap = re.length && ph4.length ? re[0].seq - ph4[ph4.length - 1].seq : 0;
check(gap > 150 && gap < 260, `seq continues across the disconnect with a gap of ~200 frames (${gap})`);
const ph5 = between(at('RATE 2000') + 200, at('BOGUS'));
check(ph5.length > 100 && seqOk(ph5) && allEq(dts(ph5.slice(2)), 500), `2 kHz phase: seq +1, dt = 500 us (${ph5.length} samples)`);
const st2 = texts.filter((t) => t.text.startsWith('# STATS') && t.pos >= at('STATS 2') && t.pos < at('pause IN (program stops reading)')).pop()?.text ?? '';
check(/drop_usb=0 /.test(st2) && /drop_ring=0 /.test(st2) && /error=none/.test(st2), `no drops/errors up to 2 kHz (${st2.slice(2, 60)}...)`);
check(texts.some((t) => t.text.startsWith('# OK RATE rate_hz=1 oversample=256 rate_actual_hz=1.000')), 'RATE 1 -> oversampling raised to 256 automatically');
check(texts.some((t) => t.text.startsWith("# ERR unknown command 'BOGUS'")), 'unknown command -> ERR');
check(texts.filter((t) => t.text.startsWith('# ERR') && !t.text.includes('reply overflow')).length === 2, 'tty echo of data/replies/binary is ignored (only BOGUS and RATE 5000 give ERR)');
check(texts.some((t) => t.text.startsWith('# ERR RATE')), 'invalid rate -> ERR');
check(texts.some((t) => t.text.startsWith('# OK BOOT')), 'BOOT acknowledged');
const scratch = Array.from(watchdog.scratchData as Uint32Array);
check(watchdogAt !== null && watchdogAt > 2120 && watchdogAt < 2550, `BOOT -> watchdog reboot at ${watchdogAt?.toFixed(1)} ms, not earlier`);
// RP2040 bootrom reset_usb_boot(): scratch[4] = 0xb007c0d3 (boot-to-function magic),
// scratch[7] = ROM USB-boot entry, scratch[0] = activity LED mask (GPIO25)
check(scratch[4] === 0xb007c0d3 && scratch[0] === 1 << 25 && scratch[1] === 0,
  `reboot targets the ROM UF2/PICOBOOT bootloader with LED on GPIO25 (scratch ${scratch.map((x) => x.toString(16)).join(' ')})`);
// reopen after the host had stopped reading: only the packet already in the endpoint may precede the banner
const reo = at('reopen: DTR on + IN');
const ban2 = texts.find((t) => t.pos >= reo && t.text.startsWith('# FSR Hand Sensor fw'));
const stale = ban2 ? ban2.pos - reo : Infinity;
check(stale <= 65 && rx[ban2!.pos - 1] === 0x0a, `reopen after a stalled host: ${stale} stale bytes before the banner (at most one 64-byte packet + its newline)`);
// reply flood: truncated replies say so, and STATS counts it
const flood = texts.filter((t) => t.pos >= at('reply flood') && t.pos < at('STATS 3'));
const ovf = flood.findIndex((t) => t.text.startsWith('# ERR reply overflow'));
check(ovf > 0 && flood.slice(0, ovf).filter((t) => t.text === '# HELP end').length >= 5 && flood.slice(ovf + 1).length === 0,
  `reply overflow is reported in-line (${flood.length} lines, notice at ${ovf})`);
const st3 = texts.find((t) => t.pos >= at('STATS 3') && t.text.startsWith('# STATS'))?.text ?? '';
check(/reply_overflow=[1-9]/.test(st3), `STATS counts it (${(/reply_overflow=\d+/.exec(st3) ?? ['?'])[0]})`);
const badOutside = bad.filter((b) => !(b.pos >= reo && ban2 && b.pos < ban2.pos));
check(badOutside.length === 0, `no undecodable bytes apart from the cut stale packet (${badOutside.map((b) => b.what).join('; ')})`);
console.log(failures ? `${failures} FAILURES` : 'ALL PASS');
process.exit(failures ? 1 : 0);
