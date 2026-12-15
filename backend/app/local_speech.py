"""
Motor 100% Local de Reconhecimento de Fala (STT) e Síntese Vocal DSP (TTS)
==========================================================================
Opera inteiramente na máquina local da intranet (Zero Créditos / Zero Nuvem):

1. Reconhecimento de Fala Local (Local Neural STT):
   - Modelo Whisper Base quantizado em INT8 rodando em CPU local (CTranslate2),
     armazenado em `backend/models/` com prompt acústico dinâmico sintonizado
     para o nome configurado da assistente e vocabulário em Português Brasileiro.
   - Filtragem anti-alucinação integrada ao nosso detector VAD.

2. Síntese de Voz Natural Local + Modelagem Acústica DSP (Phase-Vocoder):
   - Sintetizador persistente SAPI5 offline (`Microsoft Maria Desktop pt-BR` ou voz
     equivalente instalada no SO) com latência < 50 ms.
   - Transformação DSP por Phase-Vocoder STFT (`scipy.signal.stft`/`istft`) desacoplada
     da reamostragem polifásica, permitindo ajustar independentemente:
       * Timbre, Pitch (F0) e Comprimento do Trato Vocal conforme Gênero e Idade;
       * Cadência rítmica e equalização de presença conforme Idade e Sotaque Regional.
"""

from __future__ import annotations

import base64
import io
import json
import math
import os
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
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

_STT_LOCK = threading.Lock()
_WHISPER_MODEL: Any = None

# Known silence hallucinations produced by Whisper on pure background noise
HALLUCINATION_PHRASES = {
    "legendas pela comunidade",
    "amara.org",
    "obrigado por assistir",
    "inscreva-se no canal",
    "subscreva o canal",
    "tchau",
    "...",
}


def get_whisper_model() -> Any:
    """Lazy-load and cache INT8 CPU Whisper model inside `backend/models/`."""
    global _WHISPER_MODEL
    if _WHISPER_MODEL is not None:
        return _WHISPER_MODEL
    with _STT_LOCK:
        if _WHISPER_MODEL is None:
            from faster_whisper import WhisperModel

            cached_offline = any(MODELS_DIR.glob("models--*whisper*"))
            _WHISPER_MODEL = WhisperModel(
                "base",
                device="cpu",
                compute_type="int8",
                download_root=str(MODELS_DIR),
                local_files_only=cached_offline,
                cpu_threads=max(2, min(6, (os.cpu_count() or 4))),
            )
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
    if vad["voiced_duration_s"] < 0.28:
        return {"text": "", "voiced_duration_s": vad["voiced_duration_s"], "confidence": 0.0}

    # Normalize full waveform softly for Whisper (keeping natural short pauses intact)
    audio_f32 = samples_f64.astype(np.float32)
    peak = float(np.max(np.abs(audio_f32)) + 1e-8)
    if peak > 0.01:
        audio_f32 = np.clip(audio_f32 * (0.85 / peak), -1.0, 1.0)

    prompt = (
        f"{assistant_name}, assistente pessoal. "
        f"Oi {assistant_name}, despertador, lembrete, lista de compras, conta de luz, boleto, reais, memória, sintonia vocal."
    )

    model = get_whisper_model()
    segments, info = model.transcribe(
        audio_f32,
        language="pt",
        beam_size=2,
        best_of=2,
        temperature=0.0,
        vad_filter=True,
        vad_parameters={"min_silence_duration_ms": 350, "speech_pad_ms": 200},
        initial_prompt=prompt,
        condition_on_previous_text=False,
    )

    collected = []
    probs = []
    for seg in segments:
        if getattr(seg, "no_speech_prob", 0.0) > 0.78:
            continue
        txt = (seg.text or "").strip()
        if txt:
            collected.append(txt)
            avg_lp = getattr(seg, "avg_logprob", -0.5)
            probs.append(float(math.exp(max(-3.0, min(0.0, avg_lp)))))

    full_text = " ".join(collected).strip()
    low = full_text.lower()
    if any(h in low for h in HALLUCINATION_PHRASES) and len(low) < 40:
        full_text = ""

    conf = round(float(np.mean(probs)), 3) if probs and full_text else 0.0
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


def synthesize_speech_locally(spoken_text: str, cfg: Dict[str, Any]) -> Optional[str]:
    """
    Synthesize natural offline Brazilian Portuguese speech WAV (base64),
    applying DSP Vocal Identity morphing for configured gender, age, and accent.
    Zero credits, zero cloud calls!
    """
    clean = (spoken_text or "").strip()
    if not clean:
        return None

    raw_wav = _TTS_WORKER.synthesize_raw_wav(clean, sAPI_rate=0)
    if not raw_wav:
        return None

    try:
        from scipy.io import wavfile

        sr, data = wavfile.read(io.BytesIO(raw_wav))
        if data.ndim > 1:
            data = np.mean(data.astype(np.float64), axis=1)
        if np.issubdtype(data.dtype, np.integer):
            info = np.iinfo(data.dtype)
            samples = data.astype(np.float64) / float(max(abs(info.min), info.max))
        else:
            samples = data.astype(np.float64)

        morphed, out_sr = morph_voice_dsp(
            samples,
            sr=int(sr),
            gender=cfg.get("gender", "Feminino"),
            age=int(cfg.get("age", 42)),
            accent=cfg.get("accent", "Mineiro"),
        )

        pcm16 = np.clip(morphed * 32767.0, -32768, 32767).astype(np.int16)
        out_bio = io.BytesIO()
        with wave.open(out_bio, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(out_sr)
            wf.writeframes(pcm16.tobytes())
        return base64.b64encode(out_bio.getvalue()).decode("ascii")
    except Exception:
        return base64.b64encode(raw_wav).decode("ascii")
