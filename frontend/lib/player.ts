const RATE = 24000;
const LEAD = 0.08; // seconds of cushion against network hiccups
const DUCKED = 0.25;

/** Plays one reply at a time from raw 16-bit audio, and knows how much was heard. */
export class Player {
  readonly analyser: AnalyserNode;
  private turn: number | null = null;
  private gain: GainNode | null = null;
  private pieces: { source: AudioBufferSourceNode; start: number; length: number }[] = [];
  private end = 0;
  private oddByte: Uint8Array<ArrayBuffer> = new Uint8Array(0);
  private timer: ReturnType<typeof setTimeout> | undefined;

  constructor(
    private context: AudioContext,
    private onPlayed: (turn: number) => void,
  ) {
    this.analyser = context.createAnalyser();
    this.analyser.fftSize = 512;
    this.analyser.connect(context.destination);
  }

  get active() {
    return this.turn !== null;
  }

  begin(turn: number) {
    this.stop();
    this.turn = turn;
    this.gain = this.context.createGain();
    this.gain.connect(this.analyser);
  }

  push(data: ArrayBuffer) {
    if (this.turn === null || !this.gain) return; // left over from a reply that was cut off
    const bytes = new Uint8Array(this.oddByte.length + data.byteLength);
    bytes.set(this.oddByte);
    bytes.set(new Uint8Array(data), this.oddByte.length);
    const samples = bytes.length >> 1;
    this.oddByte = bytes.slice(samples * 2);
    if (!samples) return;

    const buffer = this.context.createBuffer(1, samples, RATE);
    const channel = buffer.getChannelData(0);
    const view = new DataView(bytes.buffer);
    for (let i = 0; i < samples; i++) channel[i] = view.getInt16(i * 2, true) / 32768;

    const source = this.context.createBufferSource();
    source.buffer = buffer;
    source.connect(this.gain);
    const now = this.context.currentTime;
    const start = this.end > now ? this.end : now + LEAD;
    source.start(start);
    this.end = start + buffer.duration;
    this.pieces.push({ source, start, length: buffer.duration });
  }

  /** No more audio is coming for this reply. Reports once the last of it has played. */
  finish(turn: number) {
    if (turn !== this.turn) return;
    clearTimeout(this.timer);
    this.timer = setTimeout(
      () => {
        this.reset();
        this.onPlayed(turn);
      },
      Math.max(0, this.end - this.context.currentTime) * 1000,
    );
  }

  duck(on: boolean) {
    this.gain?.gain.setTargetAtTime(on ? DUCKED : 1, this.context.currentTime, 0.04);
  }

  /** Stops with a short fade. Returns what was cut off, and how much of it was heard. */
  stop(): { turn: number; ms: number } | null {
    if (this.turn === null) return null;
    const now = this.context.currentTime;
    const heard = this.pieces.reduce(
      (sum, piece) => sum + Math.min(Math.max(now - piece.start, 0), piece.length),
      0,
    );
    const result = { turn: this.turn, ms: Math.round(heard * 1000) };
    this.gain?.gain.setTargetAtTime(0, now, 0.012);
    for (const { source } of this.pieces) source.stop(now + 0.08);
    this.reset();
    return result;
  }

  private reset() {
    clearTimeout(this.timer);
    this.turn = null;
    this.gain = null;
    this.pieces = [];
    this.end = 0;
    this.oddByte = new Uint8Array(0);
  }
}
