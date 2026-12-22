// Turns microphone audio into 16 kHz, 16-bit mono in 80 ms frames, the size Deepgram Flux asks for.
const OUT_RATE = 16000;
const FRAME = 1280;
const TAPS = 48;

class Mic extends AudioWorkletProcessor {
  constructor() {
    super();
    this.step = sampleRate / OUT_RATE;
    // Low-pass filter (windowed sinc) so sounds above 8 kHz don't fold back into speech.
    const cutoff = Math.min(7400 / sampleRate, 0.5);
    this.filter = Float32Array.from({ length: TAPS }, (_, i) => {
      const x = i - (TAPS - 1) / 2;
      const sinc = Math.sin(2 * Math.PI * cutoff * x) / (Math.PI * x);
      return sinc * (0.54 - 0.46 * Math.cos((2 * Math.PI * i) / (TAPS - 1)));
    });
    const sum = this.filter.reduce((a, b) => a + b, 0);
    this.filter = this.filter.map((v) => v / sum);
    this.input = new Float32Array(0);
    this.position = 0;
    this.frame = new Int16Array(FRAME);
    this.filled = 0;
  }

  at(index) {
    let sum = 0;
    for (let i = 0; i < TAPS; i++) sum += this.input[index + i] * this.filter[i];
    return sum;
  }

  process(inputs) {
    const block = inputs[0][0];
    if (!block) return true;
    const joined = new Float32Array(this.input.length + block.length);
    joined.set(this.input);
    joined.set(block, this.input.length);
    this.input = joined;

    while (this.position + TAPS + 1 <= this.input.length) {
      const index = Math.floor(this.position);
      const part = this.position - index;
      const value = part ? this.at(index) * (1 - part) + this.at(index + 1) * part : this.at(index);
      this.frame[this.filled++] = Math.max(-1, Math.min(1, value)) * 32767;
      if (this.filled === FRAME) {
        this.port.postMessage(this.frame.buffer, [this.frame.buffer]);
        this.frame = new Int16Array(FRAME);
        this.filled = 0;
      }
      this.position += this.step;
    }
    const used = Math.floor(this.position);
    this.input = this.input.slice(used);
    this.position -= used;
    return true;
  }
}

registerProcessor("mic", Mic);
