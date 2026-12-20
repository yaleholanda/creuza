/**
 * Motor de Áudio Web da Creuza:
 * 1. Captura WAV PCM 16 kHz mono sem perdas (para calibração vocal e comandos Push-to-Talk).
 * 2. Buffer Circular Contínuo (Ring Buffer 16 kHz) para capturar a assinatura biométrica da voz
 *    mesmo no modo mãos-livres (ativação pelo nome da assistente / Wake Word).
 * 3. Sintetizador polifônico Web Audio de 6 toques de despertador + efeitos sutis de transição.
 * 4. Reprodutor de Voz Neural (WAV Gemini TTS) com fallback automático para Web Speech pt-BR.
 */

export const RINGTONES = [
  { id: 'aurora', name: 'Aurora Suave', desc: 'Arpejo harmônico acolhedor' },
  { id: 'cristal', name: 'Sino de Cristal', desc: 'Campainhas cristalinas em FM' },
  { id: 'bossa', name: 'Acordes Bossa', desc: 'Piano elétrico suave brasileiro' },
  { id: 'marimba', name: 'Marimba Solar', desc: 'Melodia percussiva amadeirada' },
  { id: 'classico', name: 'Clássico Digital', desc: 'Despertador eletrônico tradicional' },
  { id: 'radar', name: 'Pulso Urgente', desc: 'Alerta intenso para compromissos críticos' },
];

const TARGET_SAMPLE_RATE = 16000;

export function encodeFloat32ToWavBlob(samples, sampleRate = TARGET_SAMPLE_RATE) {
  const buffer = new ArrayBuffer(44 + samples.length * 2);
  const view = new DataView(buffer);

  const writeStr = (offset, str) => {
    for (let i = 0; i < str.length; i++) {
      view.setUint8(offset + i, str.charCodeAt(i));
    }
  };

  writeStr(0, 'RIFF');
  view.setUint32(4, 36 + samples.length * 2, true);
  writeStr(8, 'WAVE');
  writeStr(12, 'fmt ');
  view.setUint32(16, 16, true); // PCM chunk size
  view.setUint16(20, 1, true);  // Linear PCM
  view.setUint16(22, 1, true);  // Mono
  view.setUint32(24, sampleRate, true);
  view.setUint32(28, sampleRate * 2, true);
  view.setUint16(32, 2, true);
  view.setUint16(34, 16, true);
  writeStr(36, 'data');
  view.setUint32(40, samples.length * 2, true);

  let offset = 44;
  for (let i = 0; i < samples.length; i++) {
    const s = Math.max(-1, Math.min(1, samples[i]));
    view.setInt16(offset, s < 0 ? s * 0x8000 : s * 0x7fff, true);
    offset += 2;
  }

  return new Blob([buffer], { type: 'audio/wav' });
}

function downsampleBuffer(buffer, inputSampleRate, outSampleRate = TARGET_SAMPLE_RATE) {
  if (inputSampleRate === outSampleRate) {
    return buffer;
  }
  const ratio = inputSampleRate / outSampleRate;
  const newLength = Math.round(buffer.length / ratio);
  const result = new Float32Array(newLength);
  let offsetResult = 0;
  let offsetBuffer = 0;
  while (offsetResult < result.length) {
    const nextOffsetBuffer = Math.round((offsetResult + 1) * ratio);
    let accum = 0;
    let count = 0;
    for (let i = offsetBuffer; i < nextOffsetBuffer && i < buffer.length; i++) {
      accum += buffer[i];
      count++;
    }
    result[offsetResult] = count > 0 ? accum / count : 0;
    offsetResult++;
    offsetBuffer = nextOffsetBuffer;
  }
  return result;
}

/**
 * Gravador dedicado para Calibração Vocal e Comandos Diretos por Botão.
 * Fornece nível RMS ao vivo, barras espectrais e parada automática opcional por silêncio.
 */
export class WavRecorder {
  constructor(onMeterUpdate = null, onAutoSilenceStop = null) {
    this.onMeterUpdate = onMeterUpdate;
    this.onAutoSilenceStop = onAutoSilenceStop;
    this.audioCtx = null;
    this.stream = null;
    this.processor = null;
    this.source = null;
    this.analyser = null;
    this.chunks = [];
    this.recording = false;
    this.rafId = null;
    this.startTime = 0;
    this.hasSpoken = false;
    this.lastVoiceTime = 0;
    this.noiseFloor = 0.008;
  }

  async start() {
    this.chunks = [];
    this.hasSpoken = false;
    this.noiseFloor = 0.008;
    this.stream = await navigator.mediaDevices.getUserMedia({
      audio: {
        echoCancellation: true,
        noiseSuppression: true,
        autoGainControl: true,
        channelCount: 1,
      },
    });
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    this.audioCtx = new AudioCtx();
    this.source = this.audioCtx.createMediaStreamSource(this.stream);

    this.analyser = this.audioCtx.createAnalyser();
    this.analyser.fftSize = 128;
    this.source.connect(this.analyser);

    this.processor = this.audioCtx.createScriptProcessor(4096, 1, 1);
    const inRate = this.audioCtx.sampleRate;

    this.processor.onaudioprocess = (e) => {
      if (!this.recording) return;
      const input = e.inputBuffer.getChannelData(0);
      const down = downsampleBuffer(new Float32Array(input), inRate, TARGET_SAMPLE_RATE);
      this.chunks.push(down);
    };

    this.source.connect(this.processor);
    const zeroGain = this.audioCtx.createGain();
    zeroGain.gain.value = 0;
    this.processor.connect(zeroGain);
    zeroGain.connect(this.audioCtx.destination);

    this.recording = true;
    this.startTime = performance.now();
    this.lastVoiceTime = this.startTime;
    this._tickMeter();
  }

  _tickMeter() {
    if (!this.recording || !this.analyser) return;
    const freqData = new Uint8Array(this.analyser.frequencyBinCount);
    const timeData = new Uint8Array(this.analyser.fftSize);
    this.analyser.getByteFrequencyData(freqData);
    this.analyser.getByteTimeDomainData(timeData);

    let sumSq = 0;
    for (let i = 0; i < timeData.length; i++) {
      const norm = (timeData[i] - 128) / 128;
      sumSq += norm * norm;
    }
    const rms = Math.sqrt(sumSq / timeData.length);
    const bars = Array.from(freqData.slice(1, 25)).map((v) => Math.round((v / 255) * 100));
    const now = performance.now();
    const elapsed = (now - this.startTime) / 1000;

    if (!this.hasSpoken) {
      this.noiseFloor = 0.92 * this.noiseFloor + 0.08 * Math.min(rms, 0.03);
    }
    const startThresh = Math.max(0.017, this.noiseFloor * 2.5);
    const keepThresh = Math.max(0.012, this.noiseFloor * 1.7);
    const voiceThresh = this.hasSpoken ? keepThresh : startThresh;
    if (rms > voiceThresh) {
      this.hasSpoken = true;
      this.lastVoiceTime = now;
    } else if (
      this.onAutoSilenceStop &&
      this.hasSpoken &&
      elapsed > 1.5 &&
      now - this.lastVoiceTime > 2200
    ) {
      const cb = this.onAutoSilenceStop;
      this.onAutoSilenceStop = null;
      cb();
      return;
    }

    if (this.onMeterUpdate) {
      this.onMeterUpdate({ rms, bars, elapsed });
    }
    this.rafId = requestAnimationFrame(() => this._tickMeter());
  }

  async stop() {
    this.recording = false;
    if (this.rafId) cancelAnimationFrame(this.rafId);

    if (this.processor) {
      try { this.processor.disconnect(); } catch {}
    }
    if (this.source) {
      try { this.source.disconnect(); } catch {}
    }
    if (this.stream) {
      this.stream.getTracks().forEach((t) => t.stop());
    }
    if (this.audioCtx && this.audioCtx.state !== 'closed') {
      try { await this.audioCtx.close(); } catch {}
    }

    const totalLen = this.chunks.reduce((acc, c) => acc + c.length, 0);
    const merged = new Float32Array(totalLen);
    let pos = 0;
    for (const c of this.chunks) {
      merged.set(c, pos);
      pos += c.length;
    }
    return encodeFloat32ToWavBlob(merged, TARGET_SAMPLE_RATE);
  }
}

/**
 * Detector Local de Fala Contínua por VAD (100% Offline no Navegador).
 * Substitui qualquer Web Speech da nuvem: monitora o microfone localmente,
 * guarda 400 ms de pré-roll para não cortar o início do nome ("Creuza..."),
 * recorta frases faladas na sala (0.7s a 11s) e entrega o WAV 16 kHz para
 * o motor STT + Biometria Local do nosso servidor!
 */
export class LocalVadWakeListener {
  constructor({ onUtteranceWav, onStateChange }) {
    this.onUtteranceWav = onUtteranceWav;
    this.onStateChange = onStateChange;
    this.active = false;
    this.paused = false;
    this.commandMode = false;
    this.audioCtx = null;
    this.stream = null;
    this.processor = null;
    this.source = null;

    this.preRollMaxChunks = 6; // ~500 ms pre-roll
    this.preRoll = [];
    this.speechChunks = [];
    this.inSpeech = false;
    this.speechStartTime = 0;
    this.lastVoiceTime = 0;
    this.noiseFloor = 0.008;
  }

  async start() {
    if (this.active) return;
    this.stream = await navigator.mediaDevices.getUserMedia({
      audio: {
        echoCancellation: true,
        noiseSuppression: true,
        autoGainControl: true,
        channelCount: 1,
      },
    });
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    this.audioCtx = new AudioCtx();
    this.source = this.audioCtx.createMediaStreamSource(this.stream);
    this.processor = this.audioCtx.createScriptProcessor(4096, 1, 1);
    const inRate = this.audioCtx.sampleRate;

    this.processor.onaudioprocess = (e) => {
      if (!this.active || this.paused) return;
      const input = e.inputBuffer.getChannelData(0);
      const down = downsampleBuffer(new Float32Array(input), inRate, TARGET_SAMPLE_RATE);

      let sumSq = 0;
      for (let i = 0; i < down.length; i++) sumSq += down[i] * down[i];
      const rms = Math.sqrt(sumSq / Math.max(1, down.length));

      const now = performance.now();

      if (!this.inSpeech) {
        this.noiseFloor = 0.94 * this.noiseFloor + 0.06 * Math.min(rms, 0.035);
        const startThresh = Math.max(0.017, this.noiseFloor * 2.55);
        if (rms > startThresh) {
          this.inSpeech = true;
          this.speechStartTime = now;
          this.lastVoiceTime = now;
          this.speechChunks = [...this.preRoll, down];
          if (this.onStateChange) this.onStateChange('capturing');
        } else {
          this.preRoll.push(down);
          if (this.preRoll.length > this.preRollMaxChunks) this.preRoll.shift();
        }
      } else {
        this.speechChunks.push(down);
        const keepThresh = Math.max(0.011, this.noiseFloor * 1.65);
        if (rms >= keepThresh) {
          this.lastVoiceTime = now;
        }

        const totalSamples = this.speechChunks.reduce((a, c) => a + c.length, 0);
        const durationSec = totalSamples / TARGET_SAMPLE_RATE;
        const silenceMs = now - this.lastVoiceTime;
        const spokenMs = this.lastVoiceTime - this.speechStartTime;

        // Smart adaptive end-of-speech patience (measured in real ms, independent of device sample rate):
        // - Short burst (< 1.35s, e.g. just calling "Fernanda"): wait 1.1s so wake-word feels responsive
        // - Longer phrase or armed command mode: wait 2.2s so natural thinking pauses NEVER cut off the user!
        const silenceTargetMs = this.commandMode
          ? 2200
          : spokenMs < 1350
          ? 1100
          : 2200;
        const minDurationSec = this.commandMode ? 0.45 : 0.48;

        if (silenceMs >= silenceTargetMs || durationSec >= 20.0) {
          this.inSpeech = false;
          this.speechStartTime = 0;
          this.lastVoiceTime = 0;
          const captured = this.speechChunks;
          this.speechChunks = [];
          this.preRoll = [];
          if (this.onStateChange) this.onStateChange('listening');

          if (durationSec >= minDurationSec && this.onUtteranceWav) {
            const merged = new Float32Array(totalSamples);
            let pos = 0;
            for (const c of captured) {
              merged.set(c, pos);
              pos += c.length;
            }
            const wavBlob = encodeFloat32ToWavBlob(merged, TARGET_SAMPLE_RATE);
            this.onUtteranceWav(wavBlob);
          }
        }
      }
    };

    const zeroGain = this.audioCtx.createGain();
    zeroGain.gain.value = 0;
    this.source.connect(this.processor);
    this.processor.connect(zeroGain);
    zeroGain.connect(this.audioCtx.destination);
    this.active = true;
    if (this.onStateChange) this.onStateChange('listening');
  }

  setPaused(val) {
    this.paused = Boolean(val);
    if (this.paused) {
      this.inSpeech = false;
      this.speechChunks = [];
    }
  }

  setCommandMode(val) {
    this.commandMode = Boolean(val);
    if (this.commandMode) {
      this.lastVoiceTime = performance.now();
    }
  }

  async stop() {
    this.active = false;
    this.inSpeech = false;
    this.speechChunks = [];
    this.preRoll = [];
    if (this.processor) {
      try { this.processor.disconnect(); } catch {}
    }
    if (this.source) {
      try { this.source.disconnect(); } catch {}
    }
    if (this.stream) {
      this.stream.getTracks().forEach((t) => t.stop());
    }
    if (this.audioCtx && this.audioCtx.state !== 'closed') {
      try { await this.audioCtx.close(); } catch {}
    }
  }
}

// -------------------- SINTETIZADOR DE TOQUES DE DESPERTADOR --------------------

let activeRingtoneStopper = null;

export function stopActiveRingtone() {
  if (activeRingtoneStopper) {
    activeRingtoneStopper();
    activeRingtoneStopper = null;
  }
}

export function playRingtone(ringtoneId = 'aurora', loop = false) {
  stopActiveRingtone();
  const AudioCtx = window.AudioContext || window.webkitAudioContext;
  if (!AudioCtx) return () => {};
  const ctx = new AudioCtx();
  let stopped = false;
  let timerId = null;

  const playNote = (freq, startOffset, duration, type = 'sine', peakGain = 0.18) => {
    if (stopped) return;
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.type = type;
    osc.frequency.setValueAtTime(freq, ctx.currentTime + startOffset);

    gain.gain.setValueAtTime(0.0001, ctx.currentTime + startOffset);
    gain.gain.exponentialRampToValueAtTime(peakGain, ctx.currentTime + startOffset + 0.03);
    gain.gain.exponentialRampToValueAtTime(0.0001, ctx.currentTime + startOffset + duration);

    osc.connect(gain);
    gain.connect(ctx.destination);
    osc.start(ctx.currentTime + startOffset);
    osc.stop(ctx.currentTime + startOffset + duration + 0.02);
  };

  const playPatternOnce = () => {
    if (stopped) return;
    switch (ringtoneId) {
      case 'cristal':
        [587.33, 880, 1174.66, 1318.5, 1760].forEach((f, idx) => {
          playNote(f, idx * 0.18, 0.85, 'sine', 0.14);
          playNote(f * 2, idx * 0.18 + 0.02, 0.45, 'triangle', 0.05);
        });
        break;
      case 'bossa':
        // Warm Dmaj9 -> Gmaj7 electric chord voicing
        [293.66, 369.99, 440.0, 523.25, 659.25].forEach((f) => playNote(f, 0.0, 0.9, 'triangle', 0.08));
        [196.0, 293.66, 369.99, 493.88, 587.33].forEach((f) => playNote(f, 0.95, 1.0, 'triangle', 0.08));
        break;
      case 'marimba':
        [392.0, 493.88, 587.33, 783.99, 587.33, 659.25].forEach((f, idx) => {
          playNote(f, idx * 0.22, 0.28, 'sine', 0.22);
        });
        break;
      case 'classico':
        [0, 0.16, 0.32, 0.8, 0.96, 1.12].forEach((t) => {
          playNote(1046.5, t, 0.1, 'square', 0.08);
        });
        break;
      case 'radar':
        [523.25, 659.25, 783.99, 1046.5, 1318.5].forEach((f, idx) => {
          playNote(f, idx * 0.12, 0.22, 'sawtooth', 0.09);
        });
        break;
      case 'aurora':
      default:
        [261.63, 329.63, 392.0, 493.88, 587.33].forEach((f, idx) => {
          playNote(f, idx * 0.24, 1.0, 'sine', 0.15);
        });
        break;
    }
  };

  playPatternOnce();
  if (loop) {
    timerId = setInterval(playPatternOnce, 2200);
  } else {
    timerId = setTimeout(() => {
      if (!stopped && ctx.state !== 'closed') ctx.close().catch(() => {});
    }, 2400);
  }

  const stopper = () => {
    stopped = true;
    if (timerId) {
      clearInterval(timerId);
      clearTimeout(timerId);
    }
    if (ctx.state !== 'closed') {
      ctx.close().catch(() => {});
    }
  };
  activeRingtoneStopper = stopper;
  return stopper;
}

/**
 * Som sutil de manipulação espacial quando a IA move janelas ("mãos invisíveis").
 */
export function playSpatialTransitionChime() {
  try {
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    if (!AudioCtx) return;
    const ctx = new AudioCtx();
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.type = 'sine';
    osc.frequency.setValueAtTime(340, ctx.currentTime);
    osc.frequency.exponentialRampToValueAtTime(620, ctx.currentTime + 0.18);
    gain.gain.setValueAtTime(0.001, ctx.currentTime);
    gain.gain.exponentialRampToValueAtTime(0.045, ctx.currentTime + 0.05);
    gain.gain.exponentialRampToValueAtTime(0.0001, ctx.currentTime + 0.22);
    osc.connect(gain);
    gain.connect(ctx.destination);
    osc.start();
    osc.stop(ctx.currentTime + 0.24);
    setTimeout(() => ctx.close().catch(() => {}), 350);
  } catch {}
}

/**
 * Sinal sonoro suave de confirmação quando a assistente é chamada pelo nome
 * e fica aguardando o comando do usuário (sem interromper falando).
 */
export function playWakeActivationChime() {
  try {
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    if (!AudioCtx) return;
    const ctx = new AudioCtx();
    const now = ctx.currentTime;
    const notes = [
      { freq: 523.25, start: 0.0, dur: 0.12, gain: 0.08 },
      { freq: 783.99, start: 0.09, dur: 0.22, gain: 0.09 },
    ];
    notes.forEach(({ freq, start, dur, gain: peak }) => {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = 'sine';
      osc.frequency.setValueAtTime(freq, now + start);
      gain.gain.setValueAtTime(0.0001, now + start);
      gain.gain.exponentialRampToValueAtTime(peak, now + start + 0.02);
      gain.gain.exponentialRampToValueAtTime(0.0001, now + start + dur);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start(now + start);
      osc.stop(now + start + dur + 0.02);
    });
    setTimeout(() => ctx.close().catch(() => {}), 450);
  } catch {}
}

/**
 * Sinal sonoro bem discreto quando o tempo de espera por comando expira em silêncio.
 */
export function playWakeDisarmChime() {
  try {
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    if (!AudioCtx) return;
    const ctx = new AudioCtx();
    const now = ctx.currentTime;
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.type = 'sine';
    osc.frequency.setValueAtTime(493.88, now);
    osc.frequency.exponentialRampToValueAtTime(349.23, now + 0.16);
    gain.gain.setValueAtTime(0.0001, now);
    gain.gain.exponentialRampToValueAtTime(0.045, now + 0.02);
    gain.gain.exponentialRampToValueAtTime(0.0001, now + 0.18);
    osc.connect(gain);
    gain.connect(ctx.destination);
    osc.start(now);
    osc.stop(now + 0.2);
    setTimeout(() => ctx.close().catch(() => {}), 320);
  } catch {}
}

// -------------------- SÍNTESE / REPRODUÇÃO DE VOZ DA ASSISTENTE --------------------

let currentAudioEl = null;

export function stopSpeaking() {
  if (currentAudioEl) {
    try {
      currentAudioEl.pause();
      currentAudioEl.currentTime = 0;
    } catch {}
    currentAudioEl = null;
  }
  if (window.speechSynthesis) {
    window.speechSynthesis.cancel();
  }
}

export function speakAssistantReply({ text, ttsWavBase64, browserTts, onStart, onEnd }) {
  stopSpeaking();
  if (!text && !ttsWavBase64) {
    if (onEnd) onEnd();
    return;
  }

  if (ttsWavBase64) {
    try {
      const audio = new Audio(`data:audio/wav;base64,${ttsWavBase64}`);
      currentAudioEl = audio;
      audio.onplay = () => onStart && onStart();
      audio.onended = () => {
        currentAudioEl = null;
        onEnd && onEnd();
      };
      audio.onerror = () => {
        currentAudioEl = null;
        speakWithBrowserFallback(text, browserTts, onStart, onEnd);
      };
      audio.play().catch(() => {
        speakWithBrowserFallback(text, browserTts, onStart, onEnd);
      });
      return;
    } catch {
      // Fallback below
    }
  }

  speakWithBrowserFallback(text, browserTts, onStart, onEnd);
}

function speakWithBrowserFallback(text, browserTts = {}, onStart, onEnd) {
  if (!window.speechSynthesis || !text) {
    onEnd && onEnd();
    return;
  }
  const utter = new SpeechSynthesisUtterance(text);
  utter.lang = browserTts?.lang || 'pt-BR';
  utter.pitch = browserTts?.pitch || 1.05;
  utter.rate = browserTts?.rate || 1.0;

  const voices = window.speechSynthesis.getVoices() || [];
  const ptVoices = voices.filter((v) => v.lang && v.lang.toLowerCase().startsWith('pt'));
  const wantMale = (browserTts?.gender || '').toLowerCase().startsWith('masc');

  if (ptVoices.length > 0) {
    const matchedGender = ptVoices.find((v) => {
      const n = v.name.toLowerCase();
      return wantMale
        ? n.includes('daniel') || n.includes('antonio') || n.includes('male') || n.includes('fábio')
        : n.includes('francisca') || n.includes('maria') || n.includes('luciana') || n.includes('thalita') || n.includes('google');
    });
    utter.voice = matchedGender || ptVoices[0];
  }

  utter.onstart = () => onStart && onStart();
  utter.onend = () => onEnd && onEnd();
  utter.onerror = () => onEnd && onEnd();
  window.speechSynthesis.speak(utter);
}
