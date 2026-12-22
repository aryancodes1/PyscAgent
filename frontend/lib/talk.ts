import { getTicket, socketUrl, timeZone, type Helpline } from "./api";
import { Player } from "./player";

export type Phase = "idle" | "connecting" | "listening" | "thinking" | "speaking" | "ended";
export type Line = { id: number; who: "you" | "agent"; text: string; at: Date };
export type TalkState = {
  phase: Phase;
  voice: boolean;
  muted: boolean;
  lines: Line[];
  partial: string;
  notice: string | null;
  helplines: Helpline[] | null;
};

export const INITIAL: TalkState = {
  phase: "idle",
  voice: false,
  muted: false,
  lines: [],
  partial: "",
  notice: null,
  helplines: null,
};

const NOTICES: Record<string, string> = {
  rate_limit: "Groq’s limit was reached. Wait a minute and carry on. If it keeps happening, today’s allowance is used up.",
  groq_key: "Groq rejected the API key. Check GROQ_API_KEY in backend/.env.",
  error: "The reply didn’t come through. Try saying that again.",
  no_speech: "The voice cut out, so this reply is text only.",
  voice_unavailable: "Voice couldn’t start. Check DEEPGRAM_API_KEY in backend/.env. You can type for now.",
  too_fast: "That was a lot at once. Wait a few seconds, then say it again.",
  daily_limit:
    "That’s all the talking for today. Come back tomorrow. If you need someone now, call a local helpline or emergency number.",
  voice_lost: "The voice connection dropped. You can type, or turn the microphone back on.",
};

const CLOSED: Record<number, string> = {
  4408: "The conversation was closed after a long quiet spell. Start again to carry on where you were.",
  4409: "You opened a conversation somewhere else, so this one was closed.",
  4429: "Too many conversations or messages in a short time. Wait a while, then start again.",
  4401: "You’ve been logged out. Log in again to carry on.",
  4503: "The backend isn’t ready. Check GROQ_API_KEY and MongoDB, then restart it.",
};

/** One conversation: the socket, the microphone and the speaker. */
export class Talk {
  private state = INITIAL;
  private ws: WebSocket | null = null;
  private context: AudioContext | null = null;
  private stream: MediaStream | null = null;
  private player: Player | null = null;
  private micAnalyser: AnalyserNode | null = null;
  private worklet: AudioWorkletNode | null = null;
  private source: MediaStreamAudioSourceNode | null = null;
  private samples = new Float32Array(512);
  private nextId = 1;
  private replyId = 0;
  private awake: WakeLockSentinel | null = null;

  constructor(private onChange: (state: TalkState) => void) {}

  private set(change: Partial<TalkState>) {
    this.state = { ...this.state, ...change };
    this.onChange(this.state);
  }

  private send(message: object) {
    if (this.ws?.readyState === WebSocket.OPEN) this.ws.send(JSON.stringify(message));
  }

  /** Call from a click, so the browser allows sound. */
  async start(voice: boolean, topic: string) {
    this.set({ ...INITIAL, phase: "connecting" });
    const ready = voice && (await this.openMicrophone());
    let ticket: string;
    try {
      ({ ticket } = await getTicket());
    } catch (error) {
      this.release();
      this.set({ phase: "ended", voice: false, notice: (error as Error).message });
      return;
    }
    if (this.state.phase !== "connecting") return this.release(); // left while the prompt was open
    const ws = new WebSocket(socketUrl());
    ws.binaryType = "arraybuffer";
    this.ws = ws;
    ws.onopen = () => this.send({ type: "start", ticket, voice: ready, tz: timeZone(), topic });
    const closed = (code: number) => {
      if (this.ws !== ws) return;
      this.ws = null;
      this.release();
      this.set({
        phase: "ended",
        voice: false,
        notice: CLOSED[code] ?? "The connection dropped. Start again to carry on where you were.",
      });
    };
    ws.onclose = ({ code }) => closed(code);
    ws.onmessage = ({ data }) => {
      if (typeof data !== "string") return this.player?.push(data);
      const message = JSON.parse(data);
      if (message.type !== "refused") return this.receive(message);
      ws.close();
      closed(message.code);
    };
  }

  /** Keep a phone's screen on while talking: when it locks, the browser stops the microphone. */
  private stayAwake = async () => {
    if (document.visibilityState !== "visible" || !this.stream) return;
    void this.context?.resume();
    try {
      const lock = await navigator.wakeLock?.request("screen");
      if (this.stream) this.awake = lock ?? null;
      else void lock?.release();
    } catch {
      // Refused, for example on low battery. Talking still works.
    }
  };

  private async openMicrophone(): Promise<boolean> {
    if (this.stream) return true;
    try {
      this.context ??= new AudioContext();
      await this.context.resume();
      this.player ??= new Player(this.context, (turn) => {
        this.send({ type: "played", turn });
        if (this.state.phase === "speaking") this.set({ phase: "listening" });
      });
      // Echo cancellation keeps the agent from hearing itself, which is what
      // makes talking over it work without headphones.
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 },
      });
      this.stream = stream;
      await this.context.audioWorklet.addModule("/mic-worklet.js");
      const source = this.context.createMediaStreamSource(stream);
      const worklet = new AudioWorkletNode(this.context, "mic", { numberOfOutputs: 0 });
      worklet.port.onmessage = ({ data }) => {
        if (this.ws?.readyState === WebSocket.OPEN && this.state.voice) this.ws.send(data);
      };
      this.source = source;
      this.worklet = worklet;
      this.micAnalyser = this.context.createAnalyser();
      this.micAnalyser.fftSize = 512;
      source.connect(this.micAnalyser);
      source.connect(worklet);
      // The browser drops the lock whenever the page is hidden.
      document.addEventListener("visibilitychange", this.stayAwake);
      void this.stayAwake();
      return true;
    } catch (error) {
      console.error(error);
      this.closeMicrophone();
      this.set({
        notice: "The microphone isn’t available. Allow it in your browser’s site settings, or type instead.",
      });
      return false;
    }
  }

  private receive(message: { type: string; [key: string]: unknown }) {
    const { lines } = this.state;
    switch (message.type) {
      case "ready":
        return this.set({ phase: "thinking" });
      case "history": {
        const past = message.lines as { role: string; text: string; at: string }[];
        return this.set({
          lines: past.map((line) => ({
            id: this.nextId++,
            who: line.role === "user" ? "you" : "agent",
            text: line.text,
            at: new Date(line.at),
          })),
        });
      }
      case "voice":
        if (!message.on) {
          this.player?.stop();
          this.closeMicrophone();
        }
        return this.set({
          voice: Boolean(message.on),
          muted: false,
          phase: !message.on && this.state.phase === "speaking" ? "listening" : this.state.phase,
        });
      case "user_partial":
        return this.set({ partial: message.text as string, phase: "listening" });
      case "user_final":
        return this.set({
          partial: "",
          phase: "thinking",
          notice: null,
          lines: [...lines, { id: this.nextId++, who: "you", text: message.text as string, at: new Date() }],
        });
      case "assistant_start":
        this.replyId = this.nextId++;
        return this.set({ lines: [...lines, { id: this.replyId, who: "agent", text: "", at: new Date() }] });
      case "assistant_delta":
        return this.set({
          lines: lines.map((line) =>
            line.id === this.replyId ? { ...line, text: line.text + message.text } : line,
          ),
        });
      case "assistant_done":
        return this.state.voice ? undefined : this.set({ phase: "listening" });
      case "audio_start":
        this.player?.begin(message.turn as number);
        return this.set({ phase: "speaking" });
      case "audio_end":
        return this.player?.finish(message.turn as number);
      case "duck":
        return this.player?.duck(Boolean(message.on));
      case "interrupt":
        this.stopSpeaking();
        return this.set({ phase: "listening" });
      case "crisis":
        return this.set({ helplines: message.helplines as Helpline[] });
      case "notice":
        this.set({ notice: NOTICES[message.code as string] ?? NOTICES.error });
        if (message.code === "no_speech" && !this.player?.active) this.set({ phase: "listening" });
    }
  }

  private stopSpeaking() {
    const cut = this.player?.stop();
    if (cut) this.send({ type: "heard", ...cut });
  }

  /** Cut the agent off without saying anything. */
  hush() {
    this.stopSpeaking();
    this.send({ type: "hush" });
    this.set({ phase: "listening" });
  }

  say(text: string) {
    this.stopSpeaking();
    this.send({ type: "text", text });
  }

  mute(muted: boolean) {
    this.stream?.getAudioTracks().forEach((track) => (track.enabled = !muted));
    this.set({ muted });
  }

  async turnVoiceOn() {
    this.set({ notice: null });
    if (await this.openMicrophone()) this.send({ type: "voice", on: true });
  }

  /** Loudness from 0 to 1, for the picture. */
  level(who: "you" | "agent"): number {
    const analyser = who === "you" ? this.micAnalyser : this.player?.analyser;
    if (!analyser) return 0;
    analyser.getFloatTimeDomainData(this.samples);
    let sum = 0;
    for (const s of this.samples) sum += s * s;
    return Math.min(1, Math.sqrt(sum / this.samples.length) * 5);
  }

  end() {
    this.send({ type: "end" });
    const ws = this.ws;
    this.ws = null;
    ws?.close();
    this.release();
    this.set({ phase: "ended", voice: false, partial: "", notice: null });
  }

  private closeMicrophone() {
    this.stream?.getTracks().forEach((track) => track.stop());
    this.source?.disconnect();
    if (this.worklet) this.worklet.port.onmessage = null;
    this.stream = this.source = this.worklet = this.micAnalyser = null;
    document.removeEventListener("visibilitychange", this.stayAwake);
    void this.awake?.release();
    this.awake = null;
  }

  private release() {
    this.player?.stop();
    this.closeMicrophone();
    void this.context?.close();
    this.context = null;
    this.player = null;
  }
}
