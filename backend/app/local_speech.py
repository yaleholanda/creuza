"""
Motor 100% Local de Reconhecimento de Fala (STT) e Síntese Vocal Neural (TTS)
=============================================================================
Opera inteiramente na máquina local da intranet (Zero Créditos / Zero Nuvem):

1. Reconhecimento de Fala Local (Local Neural STT):
   - Modelo Whisper Base quantizado em INT8 rodando em CPU local (CTranslate2),
     armazenado em `backend/models/` com prompt acústico dinâmico sintonizado
     para o nome configurado da assistente e vocabulário em Português Brasileiro.
   - Filtragem anti-alucinação integrada ao nosso detector VAD.

2. Síntese de Voz Neural Natural Local (Kokoro-82M ONNX pt-BR):
   - Modelo neural Kokoro v1.0 (24 kHz) rodando 100% offline em CPU via ONNX Runtime,
     armazenado em `backend/models/kokoro/`, com vozes brasileiras nativas
     (`pf_dora`, `pm_alex`, `pm_santa`) e mistura suave de embeddings vocais para
     adaptar gênero, idade e cadência regional sem artefatos robóticos.
   - Normalizador de texto em Português Brasileiro (horários, moedas, unidades)
     e masterização suave de estúdio.
   - Fallback automático para SAPI5 offline caso os arquivos neurais não estejam presentes.
"""

from __future__ import annotations

import base64
import io
import json
import math
import os
import re
import subprocess
import tempfile
import threading
import wave
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

import numpy as np
from scipy import signal

from . import voice_biometrics as vb

BASE_DIR = Path(__file__).resolve().parent.parent
MODELS_DIR = BASE_DIR / "models"
MODELS_DIR.mkdir(parents=True, exist_ok=True)
KOKORO_DIR = MODELS_DIR / "kokoro"
KOKORO_MODEL_PATH = KOKORO_DIR / "kokoro-v1.0.onnx"
KOKORO_VOICES_PATH = KOKORO_DIR / "voices-v1.0.bin"
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

_STT_LOCK = threading.Lock()
_WHISPER_MODEL: Any = None

_TTS_LOCK = threading.Lock()
_KOKORO_MODEL: Any = None
_KOKORO_SYNTH_LOCK = threading.Lock()
_TTS_CACHE: Dict[Tuple[str, str, int, str], str] = {}
_TTS_CACHE_MAX = 64

# Known silence / prompt-echo hallucinations produced by Whisper on background noise
HALLUCINATION_PHRASES = {
    "legendas pela comunidade",
    "amara.org",
    "obrigado por assistir",
    "inscreva-se no canal",
    "subscreva o canal",
    "assistente pessoal",
    "tchau",
    "...",
}


def get_whisper_model() -> Any:
    """Lazy-load and cache INT8 CPU Whisper small model inside `backend/models/`."""
    global _WHISPER_MODEL
    if _WHISPER_MODEL is not None:
        return _WHISPER_MODEL
    with _STT_LOCK:
        if _WHISPER_MODEL is None:
            from faster_whisper import WhisperModel

            small_cached = any(MODELS_DIR.glob("models--*whisper-small*"))
            base_cached = any(MODELS_DIR.glob("models--*whisper-base*"))
            model_name = "small" if small_cached or not base_cached else "base"
            cached_offline = small_cached if model_name == "small" else base_cached

            _WHISPER_MODEL = WhisperModel(
                model_name,
                device="cpu",
                compute_type="int8",
                download_root=str(MODELS_DIR),
                local_files_only=cached_offline,
                cpu_threads=max(4, min(6, (os.cpu_count() or 6))),
            )
            print(f"[LocalSTT] Motor Whisper '{model_name}' INT8 carregado (offline={cached_offline}).")
    return _WHISPER_MODEL


def warmup_local_stt_async() -> None:
    """Pre-load the local STT model in a background thread at server startup."""
    def _loader():
        try:
            get_whisper_model()
        except Exception as exc:
            print(f"[LocalSTT] Aviso ao pré-carregar modelo STT local: {exc}")

    threading.Thread(target=_loader, daemon=True).start()


def transcribe_wav_locally(wav_bytes: bytes, assistant_name: str = "Creuza") -> Dict[str, Any]:
    """
    Transcribe WAV audio 100% locally on CPU without spending any external credits.
    Returns `{"text": str, "voiced_duration_s": float, "confidence": float}`.
    """
    if not wav_bytes or len(wav_bytes) < 100:
        return {"text": "", "voiced_duration_s": 0.0, "confidence": 0.0}

    samples_f64, sr = vb.decode_wav_bytes(wav_bytes)
    vad = vb.preprocess_and_vad(samples_f64, sr=sr)
    if vad["voiced_duration_s"] < 0.25:
        return {"text": "", "voiced_duration_s": vad["voiced_duration_s"], "confidence": 0.0}

    # Normalize full waveform softly for Whisper (keeping natural short pauses intact)
    audio_f32 = samples_f64.astype(np.float32)
    peak = float(np.max(np.abs(audio_f32)) + 1e-8)
    if peak > 0.01:
        audio_f32 = np.clip(audio_f32 * (0.85 / peak), -1.0, 1.0)

    prompt = (
        f"{assistant_name}. Lista de compras: queijo, papel higiênico, açúcar, café, leite, pão, arroz, feijão. "
        f"Contas: aluguel, luz, água, internet, boleto, reais. Despertador, lembrete, janeiro, fevereiro."
    )

    model = get_whisper_model()
    segments, info = model.transcribe(
        audio_f32,
        language="pt",
        beam_size=1,
        best_of=1,
        temperature=0.0,
        repetition_penalty=1.18,
        no_repeat_ngram_size=3,
        compression_ratio_threshold=2.0,
        no_speech_threshold=0.65,
        vad_filter=True,
        vad_parameters={"min_silence_duration_ms": 380, "speech_pad_ms": 240},
        initial_prompt=prompt,
        condition_on_previous_text=False,
    )

    collected = []
    probs = []
    for seg in segments:
        if getattr(seg, "no_speech_prob", 0.0) > 0.72:
            continue
        if getattr(seg, "compression_ratio", 0.0) > 2.2:
            continue
        txt = (seg.text or "").strip()
        if txt:
            collected.append(txt)
            avg_lp = getattr(seg, "avg_logprob", -0.5)
            probs.append(float(math.exp(max(-3.0, min(0.0, avg_lp)))))

    full_text = " ".join(collected).strip()
    # Collapse any residual exact phrase repetition loops from Whisper (e.g. "Oi Fernanda. Oi Fernanda.")
    full_text = re.sub(r"\b(.{3,40}?)(?:[.!?,]?\s+\1){2,}\b", r"\1", full_text, flags=re.IGNORECASE).strip()

    low = full_text.lower()
    if any(h in low for h in HALLUCINATION_PHRASES) and len(low) < 40:
        full_text = ""

    conf = round(float(np.mean(probs)), 3) if probs and full_text else 0.0
    # Drop ultra-low-confidence background mumble hallucinations
    if conf < 0.25 and len(full_text.split()) <= 6:
        full_text = ""
        conf = 0.0

    return {
        "text": full_text,
        "voiced_duration_s": vad["voiced_duration_s"],
        "confidence": conf,
    }


# ==================== DSP PHASE-VOCODER VOICE MORPHING (AGE / GENDER / ACCENT) ====================

def _phase_vocoder_time_stretch(x: np.ndarray, rate: float, n_fft: int = 1024, hop: int = 256) -> np.ndarray:
    """
    Stretch or compress signal duration by factor `1/rate` (`rate > 1` = faster, `rate < 1` = slower)
    without altering pitch, using an STFT phase vocoder in NumPy/SciPy.
    """
    if abs(rate - 1.0) < 0.015 or x.size < n_fft * 2:
        return x

    _, _, stft_mat = signal.stft(x, nperseg=n_fft, noverlap=n_fft - hop, window="hann")
    n_bins, n_frames = stft_mat.shape
    if n_frames < 3:
        return x

    time_steps = np.arange(0, n_frames - 1, rate, dtype=np.float64)
    omega = 2.0 * np.pi * hop * np.arange(n_bins) / n_fft

    stretched = np.zeros((n_bins, len(time_steps)), dtype=np.complex128)
    phase_acc = np.angle(stft_mat[:, 0])

    for i, step in enumerate(time_steps):
        idx = int(step)
        frac = step - idx
        c0 = stft_mat[:, idx]
        c1 = stft_mat[:, min(idx + 1, n_frames - 1)]

        mag = (1.0 - frac) * np.abs(c0) + frac * np.abs(c1)
        dphi = np.angle(c1) - np.angle(c0) - omega
        # Wrap phase difference to [-pi, pi]
        dphi = dphi - 2.0 * np.pi * np.round(dphi / (2.0 * np.pi))

        stretched[:, i] = mag * np.exp(1j * phase_acc)
        phase_acc = phase_acc + omega + dphi

    _, y = signal.istft(stretched, nperseg=n_fft, noverlap=n_fft - hop, window="hann")
    return y.astype(np.float64)


def morph_voice_dsp(
    samples: np.ndarray,
    sr: int,
    gender: str = "Feminino",
    age: int = 42,
    accent: str = "Mineiro",
) -> Tuple[np.ndarray, int]:
    """
    Apply subtle, natural vocal-tract and pitch transformation to match configured
    gender, age, and regional cadence when base offline voice is adult female pt-BR.
    """
    g = (gender or "Feminino").strip().lower()
    age = int(age or 42)

    # 1. Pitch / Vocal-tract factor `pitch_ratio` (>1 higher/younger, <1 deeper/male/mature)
    if g.startswith("masc"):
        if age < 26:
            pitch_ratio = 0.81
        elif age < 55:
            pitch_ratio = 0.77
        else:
            pitch_ratio = 0.74
    elif g.startswith("neut"):
        pitch_ratio = 0.89
    else:
        # Female base voice
        if age < 25:
            pitch_ratio = 1.07
        elif age <= 50:
            pitch_ratio = 1.00
        else:
            pitch_ratio = 0.93

    # 2. Regional & age speaking cadence (`speed_ratio` > 1 brisker, < 1 calmer)
    accent_speed = {
        "Mineiro": 0.98,
        "Baiano": 0.96,
        "Nordestino": 1.01,
        "Carioca": 1.03,
        "Paulista": 1.05,
        "Gaúcho": 0.99,
        "Nortista": 0.99,
        "Neutro": 1.00,
    }.get(accent, 1.00)

    age_speed = 1.05 if age < 26 else (0.94 if age >= 56 else 1.00)
    speed_ratio = accent_speed * age_speed

    y = samples.astype(np.float64)

    # Fast path when close to natural adult female baseline
    if abs(pitch_ratio - 1.0) < 0.02 and abs(speed_ratio - 1.0) < 0.03:
        return y, sr

    # To shift pitch by `pitch_ratio` AND overall speed by `speed_ratio`:
    # Step A: Phase-vocoder time-stretch with rate = speed_ratio / pitch_ratio
    pv_rate = speed_ratio / pitch_ratio
    y_stretched = _phase_vocoder_time_stretch(y, rate=pv_rate, n_fft=1024, hop=256)

    # Step B: Polyphase resampling by `1 / pitch_ratio` shifts pitch & formants cleanly!
    if abs(pitch_ratio - 1.0) >= 0.015:
        up = 100
        down = max(40, int(round(100 * pitch_ratio)))
        gcd = math.gcd(up, down)
        y_out = signal.resample_poly(y_stretched, up // gcd, down // gcd)
    else:
        y_out = y_stretched

    # Step C: Gentle chest-warmth EQ for Male / Mature voices to remove any synthetic sharpness
    if pitch_ratio < 0.95 and sr >= 16000:
        sos_lp = signal.butter(2, min(0.92, 6800.0 / (sr / 2.0)), btype="lowpass", output="sos")
        y_out = signal.sosfiltfilt(sos_lp, y_out)

    peak = float(np.max(np.abs(y_out)) + 1e-8)
    if peak > 0.01:
        y_out = y_out * (0.88 / peak)

    return y_out, sr


# ==================== WORKER PERSISTENTE DE SÍNTESE SAPI5 OFFLINE ====================

class PersistentWindowsTtsWorker:
    """
    Keeps a warm background PowerShell System.Speech synthesizer alive so offline
    pt-BR WAV synthesis takes ~35 ms per call with zero thread/COM issues.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._proc: Optional[subprocess.Popen] = None

    def _ensure_proc(self) -> Optional[subprocess.Popen]:
        if os.name != "nt":
            return None
        if self._proc is not None and self._proc.poll() is None:
            return self._proc

        ps_script = (
            "[Console]::InputEncoding = [System.Text.Encoding]::UTF8; "
            "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; "
            "Add-Type -AssemblyName System.Speech; "
            "$synth = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
            "$ptVoice = $synth.GetInstalledVoices() | Where-Object { $_.VoiceInfo.Culture.Name -like 'pt*' } | Select-Object -First 1; "
            "if ($ptVoice) { $synth.SelectVoice($ptVoice.VoiceInfo.Name) }; "
            "while ($null -ne ($line = [Console]::In.ReadLine())) { "
            "  if ($line -eq 'EXIT') { break }; "
            "  try { "
            "    $req = $line | ConvertFrom-Json; "
            "    $synth.Rate = [int]$req.rate; "
            "    $synth.SetOutputToWaveFile($req.out_path); "
            "    $synth.Speak($req.text); "
            "    $synth.SetOutputToNull(); "
            "    Write-Output 'OK' "
            "  } catch { "
            "    try { $synth.SetOutputToNull() } catch {}; "
            "    Write-Output ('ERR:' + $_.Exception.Message) "
            "  } "
            "}"
        )
        try:
            self._proc = subprocess.Popen(
                ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", ps_script],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                encoding="utf-8",
                bufsize=1,
            )
            return self._proc
        except Exception:
            self._proc = None
            return None

    def synthesize_raw_wav(self, text: str, sAPI_rate: int = 0) -> Optional[bytes]:
        with self._lock:
            proc = self._ensure_proc()
            if proc is None or proc.stdin is None or proc.stdout is None:
                return None

            fd, tmp_path = tempfile.mkstemp(suffix=".wav", prefix="creuza_tts_")
            os.close(fd)
            try:
                payload = json.dumps({"text": text, "rate": max(-4, min(4, int(sAPI_rate))), "out_path": tmp_path}, ensure_ascii=False)
                proc.stdin.write(payload + "\n")
                proc.stdin.flush()
                status = (proc.stdout.readline() or "").strip()
                if status == "OK" and os.path.exists(tmp_path):
                    data = Path(tmp_path).read_bytes()
                    return data if len(data) > 100 else None
                return None
            except Exception:
                self._proc = None
                return None
            finally:
                try:
                    if os.path.exists(tmp_path):
                        os.remove(tmp_path)
                except Exception:
                    pass


_TTS_WORKER = PersistentWindowsTtsWorker()


# ==================== SÍNTESE NEURAL LOCAL KOKORO-82M (PT-BR 24 kHz) ====================

_HOUR_WORDS_PT = {
    0: "meia-noite",
    1: "uma",
    2: "duas",
    3: "três",
    4: "quatro",
    5: "cinco",
    6: "seis",
    7: "sete",
    8: "oito",
    9: "nove",
    10: "dez",
    11: "onze",
    12: "meio-dia",
    13: "treze",
    14: "catorze",
    15: "quinze",
    16: "dezesseis",
    17: "dezessete",
    18: "dezoito",
    19: "dezenove",
    20: "vinte",
    21: "vinte e uma",
    22: "vinte e duas",
    23: "vinte e três",
}


def normalize_text_for_pt_tts(text: str) -> str:
    """
    Prepare Brazilian Portuguese text for natural neural pronunciation:
    expands currency (R$), clock times (07:30), percentages, units, and cleans symbols.
    """
    t = (text or "").strip()
    if not t:
        return ""

    # Clean markdown/emoji/decorative symbols that confuse phonemizers
    t = re.sub(r"[*_`#~•✓✔★☆🔔⏰🛒💰🧠🎙️✨]+", " ", t)
    t = t.replace("—", ", ").replace("–", ", ").replace(";", ", ")

    # Currency: R$ 129,50 -> 129 reais e 50 centavos
    def _fmt_currency(m: re.Match) -> str:
        reais_str = m.group(1).replace(".", "")
        cents_str = m.group(2)
        reais = int(reais_str)
        cents = int(cents_str) if cents_str else 0
        r_unit = "real" if reais == 1 else "reais"
        if cents > 0:
            c_unit = "centavo" if cents == 1 else "centavos"
            if reais == 0:
                return f"{cents} {c_unit}"
            return f"{reais} {r_unit} e {cents} {c_unit}"
        return f"{reais} {r_unit}"

    t = re.sub(r"R\$\s*(\d{1,3}(?:\.\d{3})*|\d+)(?:,(\d{2}))?", _fmt_currency, t)

    # Clock times: 07:30 -> sete e meia; 07:00 -> sete horas; 14:15 -> catorze e quinze
    def _fmt_time(m: re.Match) -> str:
        hh = int(m.group(1))
        mm = int(m.group(2))
        if hh > 23 or mm > 59:
            return m.group(0)
        h_word = _HOUR_WORDS_PT.get(hh, str(hh))
        if hh in (0, 12):
            if mm == 0:
                return h_word
            if mm == 30:
                return f"{h_word} e meia"
            return f"{h_word} e {mm}"
        if mm == 0:
            return "uma hora" if hh == 1 else f"{h_word} horas"
        if mm == 30:
            return f"{h_word} e meia"
        return f"{h_word} e {mm}"

    t = re.sub(r"\b(\d{1,2}):(\d{2})\b", _fmt_time, t)

    # Percentages and common units
    t = re.sub(r"(\d+)\s*%", r"\1 por cento", t)
    t = re.sub(r"\b1\s+un\.?\b", "uma unidade", t, flags=re.IGNORECASE)
    t = re.sub(r"\b(\d+)\s+un\.?\b", r"\1 unidades", t, flags=re.IGNORECASE)
    t = re.sub(r"\b(\d+)\s*kg\b", r"\1 quilos", t, flags=re.IGNORECASE)
    t = re.sub(r"\b(\d+)\s*ml\b", r"\1 mililitros", t, flags=re.IGNORECASE)

    # Normalize spacing and repeated punctuation
    t = re.sub(r"\s+([,.!?])", r"\1", t)
    t = re.sub(r"\s{2,}", " ", t).strip()
    return t


def get_kokoro_tts() -> Any:
    """Lazy-load and cache Kokoro-82M ONNX neural TTS model from `backend/models/kokoro/`."""
    global _KOKORO_MODEL
    if _KOKORO_MODEL is not None:
        return _KOKORO_MODEL

    if not KOKORO_MODEL_PATH.exists() or not KOKORO_VOICES_PATH.exists():
        return None

    with _TTS_LOCK:
        if _KOKORO_MODEL is None:
            import onnxruntime as ort
            from kokoro_onnx import Kokoro

            opts = ort.SessionOptions()
            opts.intra_op_num_threads = max(4, min(8, (os.cpu_count() or 6)))
            opts.inter_op_num_threads = 1
            opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL

            session = ort.InferenceSession(
                str(KOKORO_MODEL_PATH),
                sess_options=opts,
                providers=["CPUExecutionProvider"],
            )
            _KOKORO_MODEL = Kokoro.from_session(session, str(KOKORO_VOICES_PATH))
    return _KOKORO_MODEL


def warmup_local_tts_async() -> None:
    """Pre-load Kokoro neural TTS model and pre-cache short ack replies for 0ms response."""
    def _loader():
        try:
            k = get_kokoro_tts()
            if k is not None:
                print("[LocalTTS] Motor neural Kokoro-82M pt-BR carregado (24 kHz).")
                from . import database as _db
                cfg = _db.get_assistant_config(include_secret=False)
                for ack_txt in ("Feito!", "OK!", "Beleza!", "Pronto!", "Combinado!"):
                    synthesize_speech_locally(ack_txt, cfg)
                print("[LocalTTS] Cache de respostas rápidas pré-aquecido.")
        except Exception as exc:
            print(f"[LocalTTS] Aviso ao pré-carregar Kokoro TTS: {exc}")

    threading.Thread(target=_loader, daemon=True).start()


def _blend_kokoro_voices(kokoro: Any, weighted_names: list[tuple[str, float]]) -> Any:
    """Smoothly blend Kokoro style embeddings so age/gender sound organic without DSP artifacts."""
    available = set(kokoro.get_voices())
    acc = None
    total_w = 0.0
    for name, w in weighted_names:
        if name in available and w > 0:
            vec = kokoro.get_voice_style(name).astype(np.float32)
            acc = vec * w if acc is None else (acc + vec * w)
            total_w += w
    if acc is None or total_w <= 0:
        return "pf_dora" if "pf_dora" in available else next(iter(available))
    return (acc / total_w).astype(np.float32)


def _resolve_kokoro_voice_and_speed(kokoro: Any, cfg: Dict[str, Any]) -> Tuple[Any, float]:
    """Select natural pt-BR neural voice blend and speaking cadence for gender, age, and accent."""
    gender = (cfg.get("gender") or "Feminino").strip().lower()
    age = int(cfg.get("age") or 42)
    accent = (cfg.get("accent") or "Mineiro").strip()

    if gender.startswith("masc"):
        if age < 30:
            voice = _blend_kokoro_voices(kokoro, [("pm_alex", 0.92), ("am_michael", 0.08)])
        elif age <= 52:
            voice = _blend_kokoro_voices(kokoro, [("pm_alex", 0.74), ("pm_santa", 0.26)])
        else:
            voice = _blend_kokoro_voices(kokoro, [("pm_alex", 0.32), ("pm_santa", 0.68)])
    elif gender.startswith("neut"):
        voice = _blend_kokoro_voices(kokoro, [("pf_dora", 0.55), ("pm_alex", 0.45)])
    else:
        if age < 26:
            voice = _blend_kokoro_voices(kokoro, [("pf_dora", 0.78), ("af_bella", 0.22)])
        elif age <= 52:
            voice = _blend_kokoro_voices(kokoro, [("pf_dora", 0.90), ("af_heart", 0.10)])
        else:
            voice = _blend_kokoro_voices(kokoro, [("pf_dora", 0.86), ("af_aoede", 0.14)])

    accent_speed = {
        "Mineiro": 0.96,
        "Baiano": 0.94,
        "Nordestino": 0.99,
        "Carioca": 1.01,
        "Paulista": 1.03,
        "Gaúcho": 0.98,
        "Nortista": 0.98,
        "Neutro": 0.99,
    }.get(accent, 0.99)

    age_speed = 1.04 if age < 26 else (0.94 if age >= 55 else 1.00)
    speed = max(0.85, min(1.12, round(accent_speed * age_speed, 3)))
    return voice, speed


def _master_tts_wav_bytes(samples: np.ndarray, sr: int) -> bytes:
    """Apply clean studio mastering (DC/rumble removal, gentle limiter, smooth silence padding) to PCM16 WAV."""
    y = np.asarray(samples, dtype=np.float64)
    if y.ndim > 1:
        y = np.mean(y, axis=1)
    if y.size == 0:
        return b""

    # Remove DC offset and subtle sub-55Hz rumble
    y = y - float(np.mean(y))
    if sr >= 16000 and y.size > 256:
        sos_hp = signal.butter(2, 55.0 / (sr / 2.0), btype="highpass", output="sos")
        y = signal.sosfiltfilt(sos_hp, y)

    # Gentle normalization with transparent soft-knee headroom
    peak = float(np.max(np.abs(y)) + 1e-8)
    if peak > 0.005:
        y = y * (0.86 / peak)
    y = np.tanh(y * 1.05) / np.tanh(1.05) * 0.90

    # Short anti-click fade-in/fade-out and clean silence padding
    fade_len = min(int(sr * 0.008), y.size // 4)
    if fade_len > 1:
        y[:fade_len] *= np.linspace(0.0, 1.0, fade_len)
        y[-fade_len:] *= np.linspace(1.0, 0.0, fade_len)

    pad_start = np.zeros(int(sr * 0.05), dtype=np.float64)
    pad_end = np.zeros(int(sr * 0.12), dtype=np.float64)
    y = np.concatenate([pad_start, y, pad_end])

    pcm16 = np.clip(y * 32767.0, -32768, 32767).astype(np.int16)
    out_bio = io.BytesIO()
    with wave.open(out_bio, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(int(sr))
        wf.writeframes(pcm16.tobytes())
    return out_bio.getvalue()


def synthesize_speech_locally(spoken_text: str, cfg: Dict[str, Any]) -> Optional[str]:
    """
    Synthesize natural offline Brazilian Portuguese speech WAV (base64).
    Primary engine: Kokoro-82M Neural ONNX (24 kHz, human-like prosody, zero robotic artifacts).
    Fallback: Windows SAPI5 offline synthesizer if neural model files are unavailable.
    """
    clean = normalize_text_for_pt_tts(spoken_text)
    if not clean:
        return None

    cache_key = (
        clean,
        str(cfg.get("gender", "Feminino")),
        int(cfg.get("age", 42)),
        str(cfg.get("accent", "Mineiro")),
    )
    cached = _TTS_CACHE.get(cache_key)
    if cached:
        return cached

    # 1. Primary: Kokoro-82M Neural ONNX TTS (pt-BR)
    try:
        kokoro = get_kokoro_tts()
        if kokoro is not None:
            voice_style, speed = _resolve_kokoro_voice_and_speed(kokoro, cfg)
            with _KOKORO_SYNTH_LOCK:
                samples, sr = kokoro.create(
                    clean,
                    voice=voice_style,
                    speed=speed,
                    lang="pt-br",
                    trim=True,
                    sentence_pause=0.22,
                    clause_pause=0.09,
                )
            wav_bytes = _master_tts_wav_bytes(samples, int(sr))
            if len(wav_bytes) > 100:
                b64 = base64.b64encode(wav_bytes).decode("ascii")
                if len(_TTS_CACHE) >= _TTS_CACHE_MAX:
                    _TTS_CACHE.pop(next(iter(_TTS_CACHE)), None)
                _TTS_CACHE[cache_key] = b64
                return b64
    except Exception as exc:
        print(f"[LocalTTS] Fallback para SAPI5 devido a erro no Kokoro: {exc}")

    # 2. Fallback: Persistent offline Windows SAPI5 (clean, without destructive metallic vocoder)
    raw_wav = _TTS_WORKER.synthesize_raw_wav(clean, sAPI_rate=0)
    if not raw_wav:
        return None
    return base64.b64encode(raw_wav).decode("ascii")
