// Frame di 20 ms, PCM16 mono a 16 kHz. Il worklet produce solo silenzio in uscita.
class FrameMarkV extends AudioWorkletProcessor {
  constructor() {
    super();
    this.frazione = 0;
    this.usati = 0;
    this.frame = new Int16Array(320);
  }

  process(ingressi) {
    const mono = ingressi[0]?.[0];
    if (!mono) return true;
    for (const campione of mono) {
      this.frazione += 16000;
      while (this.frazione >= sampleRate) {
        this.frazione -= sampleRate;
        this.frame[this.usati++] = Math.round(Math.max(-1, Math.min(1, campione)) * 32767);
        if (this.usati === 320) {
          this.port.postMessage(this.frame.buffer, [this.frame.buffer]);
          this.frame = new Int16Array(320);
          this.usati = 0;
        }
      }
    }
    return true;
  }
}
registerProcessor('frame-mark-v', FrameMarkV);
