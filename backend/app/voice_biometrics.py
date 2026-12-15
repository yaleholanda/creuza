"""
Motor Biométrico de Identificação e Verificação de Locutor (Creuza Voice ID)
===========================================================================
Implementa um pipeline completo de Processamento Digital de Sinais (DSP) para
calibração ("sintonia vocal") e reconhecimento em conjunto aberto (Open-Set
Speaker Identification), separando locutores calibrados de um Usuário Comum:

1. Pré-processamento & Filtragem:
   - Decodificação WAV PCM / IEEE Float, conversão mono e reamostragem polifásica para 16 kHz.
   - Remoção DC + Filtro Butterworth Passa-Alta de 4ª ordem (55 Hz) contra ruído de rede/mesa.
   - Detecção de Atividade de Voz (VAD) adaptativa combinando Energia Logarítmica e
     Entropia Espectral (Spectral Flatness) com dilatação morfológica (hangover).
   - Normalização RMS invariante à distância do microfone.

2. Extração Multi-Domínio de Características Vocais:
   - Trato Vocal (Timbre): 20 MFCCs (40 filtros Mel 75–7600 Hz, liftering senoidal),
     CMVN (Cepstral Mean Normalization), Δ-MFCC e ΔΔ-MFCC (dinâmica articulatória)
     e Contraste Espectral em 6 sub-bandas de oitava (72 dimensões).
   - Ressonâncias Anatômicas (Formantes F1, F2, F3): Predição Linear (LPC ordem 18 via
     recursão de Levinson-Durbin) e extração das raízes complexas do trato vocal nos
     quadros sonoros (8 dimensões).
   - Fonte Glotal e Prosódia: Frequência Fundamental (F0 / Pitch) com interpolação
     parabólica na Autocorrelação Normalizada (NACF), Jitter local (%), Shimmer local (%)
     e Relação Harmônico-Ruído (HNR dB) (8 dimensões).
   - Morfologia Espectral: Centroide, Largura de Banda, Rolloff 85% e Inclinação Espectral (8 dimensões).

3. Modelagem Multi-Centroide + Decisão Open-Set:
   - Banco de sub-segmentos deslizantes (1.8s / hop 0.6s) durante a leitura do texto padrão.
   - Score híbrido ponderando Similaridade Padronizada do Trato Vocal, Casamento Top-K
     de Sub-segmentos Fonéticos, Kernel Gaussiano em Semitons Glotais (ln F0) e Formantes.
   - Rejeição automática para "Usuário Comum" quando abaixo do limiar de sintonia.
"""

from __future__ import annotations

import io
import math
import wave
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from scipy import signal
from scipy.fft import dct

TARGET_SR = 16000
N_FFT = 512
FRAME_LEN = 400   # 25 ms @ 16 kHz
FRAME_HOP = 160   # 10 ms @ 16 kHz
N_MELS = 40
N_MFCC = 20       # Excluindo C0 (energia), usamos C1..C20

# Texto padrão foneticamente balanceado para o Português Brasileiro:
# Cobre todas as vogais orais/nasais, encontros consonantais, fricativas sonoras/surdas,
# líquidas, vibrantes e variações de entonação afirmativa e interrogativa.
CALIBRATION_PASSAGES: List[Dict[str, str]] = [
    {
        "id": "padrao_completo",
        "title": "Texto Padrão de Sintonia Vocal (Foneticamente Balanceado)",
        "duration_hint": "15 a 25 segundos em tom natural",
        "text": (
            "Olá! Hoje o dia amanheceu tranquilo, com vento leve soprando pelas janelas da nossa sala. "
            "Cada pessoa tem um jeito próprio de conversar, um ritmo na fala e um timbre único na voz. "
            "Você pode anotar meus lembretes, organizar as compras da semana e avisar quando alguma conta vencer? "
            "A partir de agora, sempre que eu chamar pelo seu nome, reconheça minha voz com clareza e atenção."
        ),
    },
    {
        "id": "refinamento_curto",
        "title": "Trecho Rápido de Refinamento (Comandos Naturais)",
        "duration_hint": "8 a 12 segundos",
        "text": (
            "Bom dia! Me mostra o painel de despertadores para amanhã às sete e meia, "
            "adiciona café, pão de queijo e frutas na lista de compras e confere minhas tarefas pendentes."
        ),
    },
]


# Escalas típicas inter-locutor para normalização Z-score física (evita que uma dimensão domine o cosseno/distância)
TRACT_FEATURE_SCALES = np.array(
    # 20 MFCC raw means
    [14.0, 11.0, 9.5, 8.5, 7.5, 7.0, 6.5, 6.0, 5.5, 5.2, 4.8, 4.5, 4.2, 4.0, 3.8, 3.6, 3.5, 3.3, 3.2, 3.0]
    # 20 MFCC stds (CMVN dynamics)
    + [6.5, 5.8, 5.2, 4.8, 4.4, 4.1, 3.9, 3.6, 3.4, 3.2, 3.0, 2.9, 2.8, 2.7, 2.6, 2.5, 2.4, 2.3, 2.2, 2.1]
    # 20 Delta-MFCC stds
    + [2.2, 1.9, 1.7, 1.6, 1.5, 1.4, 1.3, 1.25, 1.2, 1.15, 1.1, 1.05, 1.0, 0.95, 0.9, 0.88, 0.85, 0.82, 0.8, 0.78]
    # 12 Octave Spectral Contrast (6 peaks-valleys + 6 valley levels)
    + [4.5, 4.5, 4.5, 4.5, 4.8, 5.2, 6.0, 6.0, 6.0, 6.0, 6.5, 7.0],
    dtype=np.float64,
)

FORMANT_SCALES = np.array(
    # F1 med, F2 med, F3 med, F1 iqr, F2 iqr, F3 iqr, F2/F1, F3/F2
    [95.0, 195.0, 240.0, 85.0, 160.0, 200.0, 0.45, 0.30],
    dtype=np.float64,
)

GLOTTAL_SCALES = np.array(
    # ln(F0_med), ln(F0_p15), ln(F0_p85), F0_semitone_std, jitter_pct, shimmer_pct, hnr_db, voiced_ratio
    [0.24, 0.25, 0.26, 1.8, 1.1, 3.2, 4.2, 0.18],
    dtype=np.float64,
)

SPECTRAL_SCALES = np.array(
    # centroid_mean, centroid_std, bw_mean, bw_std, rolloff_mean, rolloff_std, tilt_mean, tilt_std
    [380.0, 220.0, 290.0, 160.0, 680.0, 420.0, 2.2, 1.2],
    dtype=np.float64,
)


def _hz_to_mel(hz: np.ndarray | float) -> np.ndarray | float:
    return 2595.0 * np.log10(1.0 + np.asarray(hz) / 700.0)


def _mel_to_hz(mel: np.ndarray | float) -> np.ndarray | float:
    return 700.0 * (10.0 ** (np.asarray(mel) / 2595.0) - 1.0)


def _build_mel_filterbank(sr: int = TARGET_SR, n_fft: int = N_FFT, n_mels: int = N_MELS) -> np.ndarray:
    f_min = 75.0
    f_max = min(7600.0, sr / 2.0 - 100.0)
    mel_points = np.linspace(_hz_to_mel(f_min), _hz_to_mel(f_max), n_mels + 2)
    hz_points = _mel_to_hz(mel_points)
    bin_points = np.floor((n_fft + 1) * hz_points / sr).astype(int)

    fbank = np.zeros((n_mels, n_fft // 2 + 1), dtype=np.float64)
    for m in range(1, n_mels + 1):
        left, center, right = bin_points[m - 1], bin_points[m], bin_points[m + 1]
        if center <= left:
            center = left + 1
        if right <= center:
            right = center + 1
        for k in range(left, min(center, fbank.shape[1])):
            fbank[m - 1, k] = (k - left) / max(1, center - left)
        for k in range(center, min(right, fbank.shape[1])):
            fbank[m - 1, k] = (right - k) / max(1, right - center)
    # Slaney-style area normalization so high-frequency filters aren't overweighted
    enorm = 2.0 / np.maximum(1e-8, hz_points[2 : n_mels + 2] - hz_points[:n_mels])
    fbank *= enorm[:, np.newaxis]
    return fbank


MEL_FBANK = _build_mel_filterbank()
LIFTER_WEIGHTS = 1.0 + (22.0 / 2.0) * np.sin(np.pi * np.arange(1, N_MFCC + 1) / 22.0)


def decode_wav_bytes(audio_bytes: bytes) -> Tuple[np.ndarray, int]:
    """Decode PCM 16/24/32-bit or float WAV bytes into float64 mono [-1, 1] at TARGET_SR."""
    if not audio_bytes or len(audio_bytes) < 44:
        raise ValueError("Áudio vazio ou cabeçalho WAV inválido.")

    bio = io.BytesIO(audio_bytes)
    try:
        from scipy.io import wavfile
        sr, data = wavfile.read(bio)
    except Exception:
        bio.seek(0)
        with wave.open(bio, "rb") as wf:
            sr = wf.getframerate()
            n_ch = wf.getnchannels()
            sw = wf.getsampwidth()
            raw = wf.readframes(wf.getnframes())
            if sw == 2:
                data = np.frombuffer(raw, dtype=np.int16)
            elif sw == 1:
                data = (np.frombuffer(raw, dtype=np.uint8).astype(np.float64) - 128.0) / 128.0
            else:
                data = np.frombuffer(raw, dtype=np.int32)
            if n_ch > 1:
                data = data.reshape(-1, n_ch)

    if data.ndim > 1:
        data = np.mean(data.astype(np.float64), axis=1)

    if np.issubdtype(data.dtype, np.integer):
        info = np.iinfo(data.dtype)
        max_abs = float(max(abs(info.min), info.max))
        samples = data.astype(np.float64) / max_abs
    else:
        samples = data.astype(np.float64)
        peak = np.max(np.abs(samples)) if samples.size > 0 else 1.0
        if peak > 1.5:
            samples = samples / peak

    samples = np.nan_to_num(samples, nan=0.0, posinf=0.0, neginf=0.0)

    if sr != TARGET_SR and samples.size > 0:
        gcd = math.gcd(int(sr), TARGET_SR)
        up = TARGET_SR // gcd
        down = int(sr) // gcd
        samples = signal.resample_poly(samples, up, down)

    return samples, TARGET_SR


def preprocess_and_vad(samples: np.ndarray, sr: int = TARGET_SR) -> Dict[str, Any]:
    """Filter mains hum, estimate SNR, extract active speech segments via adaptive VAD."""
    total_duration = len(samples) / float(sr)
    if len(samples) < int(0.35 * sr):
        return {
            "clean_speech": np.array([], dtype=np.float64),
            "total_duration_s": round(total_duration, 2),
            "voiced_duration_s": 0.0,
            "snr_db": 0.0,
            "rms_level": 0.0,
        }

    # Remove DC offset & high-pass filter at 55 Hz
    x = samples - np.mean(samples)
    sos = signal.butter(4, 55.0 / (sr / 2.0), btype="highpass", output="sos")
    x = signal.sosfiltfilt(sos, x)

    raw_rms = float(np.sqrt(np.mean(x ** 2) + 1e-12))

    # Frame signal for VAD
    n_frames = max(1, 1 + (len(x) - FRAME_LEN) // FRAME_HOP)
    if len(x) < FRAME_LEN:
        x = np.pad(x, (0, FRAME_LEN - len(x)))
        n_frames = 1

    win = np.hamming(FRAME_LEN)
    energies_db = np.zeros(n_frames, dtype=np.float64)
    flatness = np.zeros(n_frames, dtype=np.float64)

    for i in range(n_frames):
        start = i * FRAME_HOP
        frame = x[start : start + FRAME_LEN]
        if len(frame) < FRAME_LEN:
            frame = np.pad(frame, (0, FRAME_LEN - len(frame)))
        e = np.mean(frame ** 2) + 1e-12
        energies_db[i] = 10.0 * np.log10(e)
        spec = np.abs(np.fft.rfft(frame * win)) ** 2 + 1e-12
        geom_mean = np.exp(np.mean(np.log(spec)))
        arith_mean = np.mean(spec)
        flatness[i] = geom_mean / arith_mean

    min_floor_db = float(np.mean(np.sort(energies_db)[: max(1, n_frames // 25)]))
    p08_db = float(np.percentile(energies_db, 8))
    peak_db = float(np.percentile(energies_db, 95))

    # If the user spoke almost non-stop without long pauses, p08_db may still be speech;
    # cap noise threshold at (peak_db - 18 dB) so active speech is never rejected!
    dynamic_range = peak_db - min_floor_db
    if peak_db - p08_db >= 14.0:
        energy_thresh = min(p08_db + 7.5, peak_db - 18.0)
        snr_db = max(0.0, peak_db - p08_db)
    else:
        energy_thresh = max(-55.0, peak_db - 22.0)
        # Estimate SNR from minimum frame floor (or spectral structure when speech is wall-to-wall)
        flat_med = float(np.median(flatness))
        inferred_snr = max(dynamic_range, (1.0 - flat_med) * 28.0)
        snr_db = max(0.0, inferred_snr)

    active_mask = (energies_db > energy_thresh) & (energies_db > -56.0) & (flatness < 0.78)

    # Hangover dilation (±2 frames = ±20 ms) to preserve plosive/fricative edges
    if np.any(active_mask):
        kernel = np.ones(5, dtype=int)
        active_mask = np.convolve(active_mask.astype(int), kernel, mode="same") > 0

    # Reconstruct active speech samples
    sample_mask = np.zeros(len(x), dtype=bool)
    for i, active in enumerate(active_mask):
        if active:
            s = i * FRAME_HOP
            sample_mask[s : min(len(x), s + FRAME_LEN)] = True

    clean = x[sample_mask]
    voiced_duration = len(clean) / float(sr)

    # Loudness-normalize active speech to target RMS = 0.10
    if clean.size > 0:
        c_rms = float(np.sqrt(np.mean(clean ** 2) + 1e-12))
        if c_rms > 1e-5:
            clean = clean * (0.10 / c_rms)
            clean = np.clip(clean, -0.98, 0.98)

    return {
        "clean_speech": clean,
        "total_duration_s": round(total_duration, 2),
        "voiced_duration_s": round(voiced_duration, 2),
        "snr_db": round(snr_db, 1),
        "rms_level": round(raw_rms, 4),
    }


def _compute_delta(feat_matrix: np.ndarray, width: int = 2) -> np.ndarray:
    """First temporal derivative (regression delta) across frames (T, D)."""
    t_len, dim = feat_matrix.shape
    if t_len < 3:
        return np.zeros_like(feat_matrix)
    padded = np.pad(feat_matrix, ((width, width), (0, 0)), mode="edge")
    denom = 2.0 * sum(n * n for n in range(1, width + 1))
    delta = np.zeros_like(feat_matrix)
    for n in range(1, width + 1):
        delta += n * (padded[width + n : width + n + t_len] - padded[width - n : width - n + t_len])
    return delta / denom


def _levinson_durbin(r: np.ndarray, order: int) -> np.ndarray:
    """Solve Toeplitz Yule-Walker equations for LPC polynomial A(z) = [1, a1, ..., ap]."""
    if r[0] <= 1e-10:
        return np.array([1.0] + [0.0] * order)
    a = np.zeros(order + 1, dtype=np.float64)
    a[0] = 1.0
    e = float(r[0])
    for k in range(1, order + 1):
        acc = r[k] + float(np.dot(a[1:k], r[k - 1 : 0 : -1]))
        lam = -acc / max(e, 1e-12)
        a_prev = a.copy()
        for j in range(1, k):
            a[j] = a_prev[j] + lam * a_prev[k - j]
        a[k] = lam
        e *= max(1e-12, 1.0 - lam * lam)
    return a


def _extract_lpc_formants_frame(frame: np.ndarray, sr: int = TARGET_SR, order: int = 18) -> Optional[Tuple[float, float, float]]:
    """Estimate F1, F2, F3 vocal tract resonances (Hz) for a voiced frame."""
    pre = np.append(frame[0], frame[1:] - 0.97 * frame[:-1]) * np.hamming(len(frame))
    # Autocorrelation up to lag `order`
    corr = np.correlate(pre, pre, mode="full")
    mid = len(corr) // 2
    r = corr[mid : mid + order + 1]
    if r[0] < 1e-8:
        return None
    a = _levinson_durbin(r, order)
    roots = np.roots(a)
    roots = roots[np.imag(roots) > 0.01]
    if roots.size == 0:
        return None

    angles = np.arctan2(np.imag(roots), np.real(roots))
    freqs = angles * (sr / (2.0 * np.pi))
    bws = -0.5 * (sr / np.pi) * np.log(np.maximum(1e-8, np.abs(roots)))

    candidates = []
    for f, bw in zip(freqs, bws):
        if 210.0 <= f <= 4100.0 and bw < 480.0:
            candidates.append(float(f))

    candidates.sort()
    if len(candidates) < 3:
        return None
    f1, f2, f3 = candidates[0], candidates[1], candidates[2]
    # Anatomical sanity check for human speech formants
    if not (210.0 <= f1 <= 1050.0 and 700.0 <= f2 <= 2950.0 and 1600.0 <= f3 <= 4100.0):
        return None
    return (f1, f2, f3)


def _extract_glottal_and_formants(speech: np.ndarray, sr: int = TARGET_SR) -> Dict[str, Any]:
    """Extract F0 contour (pitch), local Jitter, local Shimmer, HNR, and LPC Formants F1..F3."""
    win_len = int(0.038 * sr)   # 38 ms window for reliable low pitch down to 65 Hz
    hop_len = int(0.015 * sr)   # 15 ms hop
    min_lag = int(sr / 400.0)   # 400 Hz max pitch
    max_lag = int(sr / 65.0)    # 65 Hz min pitch

    if len(speech) < win_len:
        speech = np.pad(speech, (0, win_len - len(speech)))

    n_frames = max(1, 1 + (len(speech) - win_len) // hop_len)
    f0_list: List[float] = []
    periods: List[float] = []
    amps: List[float] = []
    voiced_flags: List[bool] = []
    hnr_list: List[float] = []
    formants_list: List[Tuple[float, float, float]] = []

    for idx in range(n_frames):
        s = idx * hop_len
        frame = speech[s : s + win_len]
        if len(frame) < win_len:
            frame = np.pad(frame, (0, win_len - len(frame)))
        frame_z = frame - np.mean(frame)
        energy = float(np.dot(frame_z, frame_z))
        if energy < 1e-6:
            voiced_flags.append(False)
            continue

        # Normalized Autocorrelation Function (NACF) via FFT
        fft_len = 1 << (2 * win_len - 1).bit_length()
        spec = np.fft.rfft(frame_z, n=fft_len)
        acf = np.fft.irfft(spec * np.conj(spec), n=fft_len)[: max_lag + 2]

        # Local energy normalization for accurate lag correlation
        cum_sq = np.cumsum(frame_z ** 2)
        best_lag = -1
        best_r = 0.0
        r_curve = np.zeros(max_lag + 2, dtype=np.float64)

        for lag in range(min_lag, min(max_lag + 1, len(frame_z) - 2)):
            e0 = cum_sq[len(frame_z) - 1 - lag]
            e1 = cum_sq[-1] - cum_sq[lag - 1]
            denom = math.sqrt(max(1e-12, e0 * e1))
            r_val = acf[lag] / denom
            r_curve[lag] = r_val
            if r_val > best_r:
                best_r = r_val
                best_lag = lag

        if best_r >= 0.46 and best_lag > min_lag:
            # Parabolic sub-sample peak interpolation for high-precision F0 & Jitter
            y1, y2, y3 = r_curve[best_lag - 1], r_curve[best_lag], r_curve[best_lag + 1]
            denom_p = y1 - 2.0 * y2 + y3
            shift = 0.5 * (y1 - y3) / denom_p if abs(denom_p) > 1e-9 else 0.0
            shift = max(-0.5, min(0.5, shift))
            true_lag = best_lag + shift
            f0 = sr / true_lag

            if 65.0 <= f0 <= 400.0:
                voiced_flags.append(True)
                f0_list.append(f0)
                periods.append(1.0 / f0)
                amps.append(float(np.percentile(np.abs(frame_z), 95)))
                r_clamped = min(0.992, max(0.05, best_r))
                hnr_db = 10.0 * math.log10(r_clamped / (1.0 - r_clamped))
                hnr_list.append(hnr_db)

                # Extract LPC formants on every 2nd voiced frame for speed & accuracy
                if len(f0_list) % 2 == 1 or len(formants_list) < 6:
                    fm = _extract_lpc_formants_frame(frame_z, sr=sr)
                    if fm is not None:
                        formants_list.append(fm)
                continue

        voiced_flags.append(False)

    voiced_ratio = sum(1 for v in voiced_flags if v) / max(1, len(voiced_flags))

    if len(f0_list) >= 3:
        f0_arr = np.array(f0_list, dtype=np.float64)
        f0_med = float(np.median(f0_arr))
        f0_p15 = float(np.percentile(f0_arr, 15))
        f0_p85 = float(np.percentile(f0_arr, 85))
        # Semitone standard deviation: 12 * log2(f / f_med)
        semitones = 12.0 * np.log2(np.maximum(40.0, f0_arr) / max(40.0, f0_med))
        f0_st_std = float(np.std(semitones))

        # Local Jitter & Shimmer only across contiguous voiced frames
        j_diffs, s_diffs = [], []
        v_idx = 0
        prev_was_voiced = False
        for vf in voiced_flags:
            if vf:
                if prev_was_voiced and v_idx > 0:
                    dp = abs(periods[v_idx] - periods[v_idx - 1]) / max(1e-6, 0.5 * (periods[v_idx] + periods[v_idx - 1]))
                    da = abs(amps[v_idx] - amps[v_idx - 1]) / max(1e-6, 0.5 * (amps[v_idx] + amps[v_idx - 1]))
                    if dp < 0.18:  # exclude octave-jump artifacts
                        j_diffs.append(dp * 100.0)
                        s_diffs.append(da * 100.0)
                v_idx += 1
                prev_was_voiced = True
            else:
                prev_was_voiced = False

        jitter_pct = float(np.median(j_diffs)) if j_diffs else 0.85
        shimmer_pct = float(np.median(s_diffs)) if s_diffs else 4.2
        hnr_med = float(np.median(hnr_list)) if hnr_list else 11.0
    else:
        f0_med, f0_p15, f0_p85, f0_st_std = 155.0, 140.0, 175.0, 1.5
        jitter_pct, shimmer_pct, hnr_med = 1.0, 4.5, 10.0

    if len(formants_list) >= 2:
        fm_arr = np.array(formants_list, dtype=np.float64)
        f1_med, f2_med, f3_med = [float(x) for x in np.median(fm_arr, axis=0)]
        f1_iqr, f2_iqr, f3_iqr = [
            float(np.percentile(fm_arr[:, k], 75) - np.percentile(fm_arr[:, k], 25))
            for k in range(3)
        ]
    else:
        f1_med, f2_med, f3_med = 520.0, 1550.0, 2580.0
        f1_iqr, f2_iqr, f3_iqr = 90.0, 210.0, 240.0

    glottal_vec = np.array(
        [
            math.log(max(50.0, f0_med)),
            math.log(max(50.0, f0_p15)),
            math.log(max(50.0, f0_p85)),
            f0_st_std,
            jitter_pct,
            shimmer_pct,
            hnr_med,
            voiced_ratio,
        ],
        dtype=np.float64,
    )

    formant_vec = np.array(
        [
            f1_med,
            f2_med,
            f3_med,
            f1_iqr,
            f2_iqr,
            f3_iqr,
            f2_med / max(150.0, f1_med),
            f3_med / max(400.0, f2_med),
        ],
        dtype=np.float64,
    )

    return {
        "glottal_vec": glottal_vec,
        "formant_vec": formant_vec,
        "f0_hz": round(f0_med, 1),
        "f0_range_hz": [round(f0_p15, 1), round(f0_p85, 1)],
        "f1_hz": round(f1_med, 0),
        "f2_hz": round(f2_med, 0),
        "f3_hz": round(f3_med, 0),
        "jitter_pct": round(jitter_pct, 2),
        "shimmer_pct": round(shimmer_pct, 2),
        "hnr_db": round(hnr_med, 1),
        "voiced_ratio": round(voiced_ratio, 2),
    }


def _extract_spectral_and_tract(speech: np.ndarray, sr: int = TARGET_SR) -> Tuple[np.ndarray, np.ndarray, float]:
    """Extract 72-dim Tract vector (MFCC + CMVN + Delta + Octave Contrast) & 8-dim Spectral vector."""
    pre = np.append(speech[0], speech[1:] - 0.97 * speech[:-1])
    if len(pre) < FRAME_LEN:
        pre = np.pad(pre, (0, FRAME_LEN - len(pre)))

    n_frames = max(1, 1 + (len(pre) - FRAME_LEN) // FRAME_HOP)
    win = np.hamming(FRAME_LEN)
    freqs = np.linspace(0.0, sr / 2.0, N_FFT // 2 + 1)
    log_freqs = np.log10(np.maximum(50.0, freqs))

    # Octave sub-band edges for 6-band spectral contrast
    band_edges = [90, 200, 400, 800, 1600, 3200, 7600]
    band_bins = [
        np.where((freqs >= band_edges[b]) & (freqs < band_edges[b + 1]))[0]
        for b in range(6)
    ]

    pow_frames = np.zeros((n_frames, N_FFT // 2 + 1), dtype=np.float64)
    centroids = np.zeros(n_frames, dtype=np.float64)
    bandwidths = np.zeros(n_frames, dtype=np.float64)
    rolloffs = np.zeros(n_frames, dtype=np.float64)
    tilts = np.zeros(n_frames, dtype=np.float64)
    contrasts = np.zeros((n_frames, 12), dtype=np.float64)

    for i in range(n_frames):
        s = i * FRAME_HOP
        fr = pre[s : s + FRAME_LEN]
        if len(fr) < FRAME_LEN:
            fr = np.pad(fr, (0, FRAME_LEN - len(fr)))
        mag = np.abs(np.fft.rfft(fr * win, n=N_FFT)) + 1e-9
        ps = (mag ** 2) / N_FFT
        pow_frames[i] = ps

        mag_sum = float(np.sum(mag))
        c = float(np.sum(freqs * mag) / mag_sum)
        centroids[i] = c
        bandwidths[i] = math.sqrt(float(np.sum(((freqs - c) ** 2) * mag) / mag_sum))

        cum_e = np.cumsum(ps)
        idx85 = int(np.searchsorted(cum_e, 0.85 * cum_e[-1]))
        rolloffs[i] = freqs[min(idx85, len(freqs) - 1)]

        log_ps = 10.0 * np.log10(ps + 1e-12)
        # Spectral tilt (dB per decade)
        lf_mean = np.mean(log_freqs[2:])
        lp_mean = np.mean(log_ps[2:])
        tilts[i] = float(
            np.sum((log_freqs[2:] - lf_mean) * (log_ps[2:] - lp_mean))
            / max(1e-8, np.sum((log_freqs[2:] - lf_mean) ** 2))
        )

        # Sub-band spectral contrast
        for b, bins in enumerate(band_bins):
            if bins.size > 0:
                sub_db = np.sort(log_ps[bins])
                q_n = max(1, int(0.2 * len(sub_db)))
                valley = float(np.mean(sub_db[:q_n]))
                peak = float(np.mean(sub_db[-q_n:]))
                contrasts[i, b] = peak - valley
                contrasts[i, 6 + b] = valley - lp_mean

    # Mel Energies -> Liftered MFCCs C1..C20
    mel_energies = np.dot(pow_frames, MEL_FBANK.T)
    log_mel = np.log(np.maximum(1e-10, mel_energies))
    mfcc_all = dct(log_mel, type=2, axis=1, norm="ortho")[:, 1 : N_MFCC + 1]
    mfcc_all = mfcc_all * LIFTER_WEIGHTS[np.newaxis, :]

    mfcc_raw_mean = np.mean(mfcc_all, axis=0)
    mfcc_cmn = mfcc_all - mfcc_raw_mean[np.newaxis, :]
    mfcc_std = np.std(mfcc_cmn, axis=0)
    delta_mfcc = _compute_delta(mfcc_cmn, width=2)
    delta_std = np.std(delta_mfcc, axis=0)
    contrast_mean = np.mean(contrasts, axis=0)

    tract_vec = np.concatenate([mfcc_raw_mean, mfcc_std, delta_std, contrast_mean])
    spectral_vec = np.array(
        [
            float(np.mean(centroids)),
            float(np.std(centroids)),
            float(np.mean(bandwidths)),
            float(np.std(bandwidths)),
            float(np.mean(rolloffs)),
            float(np.std(rolloffs)),
            float(np.mean(tilts)),
            float(np.std(tilts)),
        ],
        dtype=np.float64,
    )
    return tract_vec, spectral_vec, round(float(np.mean(centroids)), 0)


def extract_embedding_from_clean_speech(clean_speech: np.ndarray, sr: int = TARGET_SR) -> Dict[str, Any]:
    """Extract global biometric subspaces + sliding window sub-embeddings."""
    tract_vec, spectral_vec, centroid_hz = _extract_spectral_and_tract(clean_speech, sr=sr)
    gf = _extract_glottal_and_formants(clean_speech, sr=sr)

    # Extract sliding sub-segments (1.75s window, 0.65s hop) for phoneme-robust local matching
    win_samples = int(1.75 * sr)
    hop_samples = int(0.65 * sr)
    sub_segments: List[Dict[str, List[float]]] = []

    if len(clean_speech) >= win_samples:
        max_Windows = 32
        starts = list(range(0, len(clean_speech) - win_samples + 1, hop_samples))
        if len(starts) > max_Windows:
            step = len(starts) / max_Windows
            starts = [starts[int(i * step)] for i in range(max_Windows)]
        for st in starts:
            chunk = clean_speech[st : st + win_samples]
            t_v, _, _ = _extract_spectral_and_tract(chunk, sr=sr)
            gf_chunk = _extract_glottal_and_formants(chunk, sr=sr)
            sub_segments.append(
                {
                    "tract": np.round(t_v, 4).tolist(),
                    "glottal": np.round(gf_chunk["glottal_vec"], 4).tolist(),
                    "formant": np.round(gf_chunk["formant_vec"], 2).tolist(),
                }
            )
    else:
        sub_segments.append(
            {
                "tract": np.round(tract_vec, 4).tolist(),
                "glottal": np.round(gf["glottal_vec"], 4).tolist(),
                "formant": np.round(gf["formant_vec"], 2).tolist(),
            }
        )

    f0_hz = gf["f0_hz"]
    if f0_hz < 135:
        voice_type = "Grave / Barítono-Baixo"
    elif f0_hz < 175:
        voice_type = "Médio / Tenor-Contralto"
    elif f0_hz < 225:
        voice_type = "Médio-Agudo / Mezzo"
    else:
        voice_type = "Agudo / Soprano"

    # 6-axis normalized radar chart profile (0..100) for intuitive UI visualization
    radar = {
        "pitch": int(np.clip((f0_hz - 70.0) / 230.0 * 100.0, 8, 98)),
        "ressonancia": int(np.clip((gf["f2_hz"] - 950.0) / 1400.0 * 100.0, 10, 98)),
        "brilho": int(np.clip((centroid_hz - 700.0) / 2200.0 * 100.0, 10, 98)),
        "pureza_harmonica": int(np.clip((gf["hnr_db"] - 3.0) / 20.0 * 100.0, 12, 98)),
        "estabilidade": int(np.clip(100.0 - gf["jitter_pct"] * 18.0, 15, 98)),
        "articulacao": int(np.clip(np.mean(tract_vec[40:60]) / 2.2 * 100.0, 15, 98)),
    }

    return {
        "tract_vec": np.round(tract_vec, 5).tolist(),
        "formant_vec": np.round(gf["formant_vec"], 3).tolist(),
        "glottal_vec": np.round(gf["glottal_vec"], 5).tolist(),
        "spectral_vec": np.round(spectral_vec, 3).tolist(),
        "sub_segments": sub_segments,
        "metrics": {
            "f0_hz": f0_hz,
            "f0_range_hz": gf["f0_range_hz"],
            "f1_hz": gf["f1_hz"],
            "f2_hz": gf["f2_hz"],
            "f3_hz": gf["f3_hz"],
            "jitter_pct": gf["jitter_pct"],
            "shimmer_pct": gf["shimmer_pct"],
            "hnr_db": gf["hnr_db"],
            "brightness_hz": centroid_hz,
            "voice_type": voice_type,
            "radar": radar,
        },
    }


def build_or_update_voice_profile(
    audio_bytes: bytes,
    existing_profile: Optional[Dict[str, Any]] = None,
    min_voiced_seconds: float = 2.8,
) -> Dict[str, Any]:
    """
    Process a calibration recording (standard text reading) and build or incrementally
    refine a speaker's biometric voiceprint.
    """
    samples, sr = decode_wav_bytes(audio_bytes)
    vad = preprocess_and_vad(samples, sr=sr)

    if vad["voiced_duration_s"] < min_voiced_seconds:
        raise ValueError(
            f"Fala ativa insuficiente ({vad['voiced_duration_s']}s detectados; mínimo recomendado: {min_voiced_seconds}s). "
            "Por favor, leia o texto padrão em voz clara e contínua próximo ao microfone."
        )

    if vad["snr_db"] < 6.0:
        raise ValueError(
            f"Relação sinal-ruído muito baixa ({vad['snr_db']} dB). "
            "Reduza o ruído ambiente ou aproxime-se do microfone para calibrar com precisão."
        )

    extracted = extract_embedding_from_clean_speech(vad["clean_speech"], sr=sr)
    extracted["metrics"]["snr_db"] = vad["snr_db"]
    extracted["metrics"]["voiced_duration_s"] = vad["voiced_duration_s"]
    extracted["metrics"]["total_duration_s"] = vad["total_duration_s"]

    now_str = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")

    # Incremental enrollment fusion if refining an already-calibrated user
    if existing_profile and existing_profile.get("tract_vec"):
        prev_dur = float(existing_profile.get("total_voiced_s", 5.0))
        new_dur = float(vad["voiced_duration_s"])
        w_prev = prev_dur / (prev_dur + new_dur)
        w_new = new_dur / (prev_dur + new_dur)

        def _blend(key: str) -> List[float]:
            a = np.array(existing_profile[key], dtype=np.float64)
            b = np.array(extracted[key], dtype=np.float64)
            return np.round(w_prev * a + w_new * b, 5).tolist()

        combined_subs = list(existing_profile.get("sub_segments", [])) + list(extracted["sub_segments"])
        if len(combined_subs) > 44:
            # Keep evenly distributed sub-segments across both recordings
            step = len(combined_subs) / 44.0
            combined_subs = [combined_subs[int(i * step)] for i in range(44)]

        sample_count = int(existing_profile.get("sample_count", 1)) + 1
        total_voiced = round(prev_dur + new_dur, 2)
        extracted["metrics"]["voiced_duration_s"] = total_voiced

        return {
            "version": "creuza-biometrics-v2",
            "sample_count": sample_count,
            "total_voiced_s": total_voiced,
            "calibrated_at": now_str,
            "tract_vec": _blend("tract_vec"),
            "formant_vec": _blend("formant_vec"),
            "glottal_vec": _blend("glottal_vec"),
            "spectral_vec": _blend("spectral_vec"),
            "sub_segments": combined_subs,
            "metrics": extracted["metrics"],
        }

    return {
        "version": "creuza-biometrics-v2",
        "sample_count": 1,
        "total_voiced_s": vad["voiced_duration_s"],
        "calibrated_at": now_str,
        "tract_vec": extracted["tract_vec"],
        "formant_vec": extracted["formant_vec"],
        "glottal_vec": extracted["glottal_vec"],
        "spectral_vec": extracted["spectral_vec"],
        "sub_segments": extracted["sub_segments"],
        "metrics": extracted["metrics"],
    }


# -------------------- SIMILARITY & SPEAKER IDENTIFICATION --------------------

def _scaled_rbf_and_cosine(v1: np.ndarray, v2: np.ndarray, scales: np.ndarray, sigma: float = 0.85) -> float:
    """
    Combine scale-standardized RBF Gaussian similarity and standardized Cosine similarity.
    Orthogonal vectors get 0 cosine similarity (not 0.5), sharpening impostor rejection.
    """
    z1 = v1 / scales
    z2 = v2 / scales
    diff = z1 - z2
    rms_z_dist = float(np.sqrt(np.mean(diff ** 2)))
    rbf_sim = math.exp(-0.5 * ((rms_z_dist / sigma) ** 2))

    n1 = float(np.linalg.norm(z1))
    n2 = float(np.linalg.norm(z2))
    if n1 > 1e-8 and n2 > 1e-8:
        cos_val = float(np.dot(z1, z2) / (n1 * n2))
        cos_sim = max(0.0, cos_val) ** 1.5
    else:
        cos_sim = 0.0

    return 0.72 * rbf_sim + 0.28 * cos_sim


def _gaussian_subspace_sim(v1: np.ndarray, v2: np.ndarray, scales: np.ndarray, sigma: float = 0.92) -> float:
    diff = (v1 - v2) / scales
    diff = np.clip(diff, -3.5, 3.5)
    rms_dist = float(np.sqrt(np.mean(diff ** 2)))
    return math.exp(-0.5 * ((rms_dist / sigma) ** 2))


def score_against_profile(query_emb: Dict[str, Any], profile: Dict[str, Any]) -> Dict[str, float]:
    """Compute multi-subspace biometric match score in [0.0, 1.0] against one enrolled profile."""
    q_tract = np.array(query_emb["tract_vec"], dtype=np.float64)
    p_tract = np.array(profile["tract_vec"], dtype=np.float64)

    q_formant = np.array(query_emb["formant_vec"], dtype=np.float64)
    p_formant = np.array(profile["formant_vec"], dtype=np.float64)

    q_glottal = np.array(query_emb["glottal_vec"], dtype=np.float64)
    p_glottal = np.array(profile["glottal_vec"], dtype=np.float64)

    q_spec = np.array(query_emb["spectral_vec"], dtype=np.float64)
    p_spec = np.array(profile["spectral_vec"], dtype=np.float64)

    s_tract = _scaled_rbf_and_cosine(q_tract, p_tract, TRACT_FEATURE_SCALES, sigma=0.86)
    s_glottal = _gaussian_subspace_sim(q_glottal, p_glottal, GLOTTAL_SCALES, sigma=0.88)
    s_formant = _gaussian_subspace_sim(q_formant, p_formant, FORMANT_SCALES, sigma=0.95)
    s_spectral = _gaussian_subspace_sim(q_spec, p_spec, SPECTRAL_SCALES, sigma=0.98)

    # Local sub-segment matching: for each query window, find best Top-2 enrolled windows
    q_subs = query_emb.get("sub_segments", [])
    p_subs = profile.get("sub_segments", [])
    if q_subs and p_subs:
        p_t_mat = np.array([s["tract"] for s in p_subs], dtype=np.float64) / TRACT_FEATURE_SCALES[np.newaxis, :]
        p_g_mat = np.array([s["glottal"] for s in p_subs], dtype=np.float64) / GLOTTAL_SCALES[np.newaxis, :]

        seg_scores = []
        for qs in q_subs:
            qt = np.array(qs["tract"], dtype=np.float64) / TRACT_FEATURE_SCALES
            qg = np.array(qs["glottal"], dtype=np.float64) / GLOTTAL_SCALES

            t_dists = np.sqrt(np.mean((p_t_mat - qt[np.newaxis, :]) ** 2, axis=1))
            g_dists = np.sqrt(np.mean(np.clip(p_g_mat - qg[np.newaxis, :], -3.5, 3.5) ** 2, axis=1))
            comb_sims = 0.72 * np.exp(-0.5 * (t_dists / 0.86) ** 2) + 0.28 * np.exp(-0.5 * (g_dists / 0.88) ** 2)
            top_k = np.sort(comb_sims)[-min(2, len(comb_sims)) :]
            seg_scores.append(float(np.mean(top_k)))
        s_sub = float(np.mean(seg_scores))
    else:
        s_sub = s_tract

    # Weighted biometric fusion
    raw_score = (
        0.36 * s_tract
        + 0.24 * s_sub
        + 0.21 * s_glottal
        + 0.13 * s_formant
        + 0.06 * s_spectral
    )

    # Pitch-mismatch gate: > 5.0 semitones (~0.29 in natural log) starts attenuating impostors
    ln_f0_diff = abs(float(q_glottal[0]) - float(p_glottal[0]))
    if ln_f0_diff > 0.28:
        penalty = math.exp(-2.6 * ((ln_f0_diff - 0.28) ** 2))
        raw_score *= penalty

    calibrated_score = float(np.clip(raw_score, 0.0, 0.995))

    return {
        "score": round(calibrated_score, 4),
        "tract_similarity": round(s_tract, 4),
        "segment_similarity": round(s_sub, 4),
        "glottal_similarity": round(s_glottal, 4),
        "formant_similarity": round(s_formant, 4),
        "spectral_similarity": round(s_spectral, 4),
    }


def identify_speaker_from_wav(
    audio_bytes: bytes,
    enrolled_users: List[Dict[str, Any]],
    threshold: float = 0.72,
    common_user_id: str = "common",
) -> Dict[str, Any]:
    """
    Identify which calibrated user is speaking from WAV audio bytes, or fall back
    to `common_user_id` (Usuário Comum) if uncalibrated / confidence below threshold.
    """
    samples, sr = decode_wav_bytes(audio_bytes)
    vad = preprocess_and_vad(samples, sr=sr)

    calibrated_candidates = [
        u for u in enrolled_users
        if u.get("is_calibrated") and not u.get("is_common") and u.get("voice_profile", {}).get("tract_vec")
    ]

    if vad["voiced_duration_s"] < 0.42:
        return {
            "matched_user_id": common_user_id,
            "matched_user_name": "Usuário Comum",
            "is_common_fallback": True,
            "reason": "audio_curto",
            "confidence": 0.0,
            "threshold": threshold,
            "audio_quality": {
                "voiced_duration_s": vad["voiced_duration_s"],
                "snr_db": vad["snr_db"],
            },
            "rankings": [],
        }

    query_emb = extract_embedding_from_clean_speech(vad["clean_speech"], sr=sr)

    if not calibrated_candidates:
        return {
            "matched_user_id": common_user_id,
            "matched_user_name": "Usuário Comum",
            "is_common_fallback": True,
            "reason": "nenhum_perfil_calibrado",
            "confidence": 0.0,
            "threshold": threshold,
            "query_metrics": query_emb["metrics"],
            "audio_quality": {
                "voiced_duration_s": vad["voiced_duration_s"],
                "snr_db": vad["snr_db"],
            },
            "rankings": [],
        }

    rankings = []
    for u in calibrated_candidates:
        breakdown = score_against_profile(query_emb, u["voice_profile"])
        rankings.append(
            {
                "user_id": u["id"],
                "name": u["name"],
                "avatar_color": u.get("avatar_color", "#14b8a6"),
                **breakdown,
            }
        )

    rankings.sort(key=lambda r: r["score"], reverse=True)
    best = rankings[0]
    second_score = rankings[1]["score"] if len(rankings) > 1 else 0.0
    margin = round(best["score"] - second_score, 4)

    # Adaptive slight relaxation for very short commands (0.45s - 1.1s) where variance is slightly higher,
    # bounded carefully to preserve impostor rejection
    effective_threshold = threshold - 0.03 if vad["voiced_duration_s"] < 1.1 else threshold

    # Open-set decision: require exceeding threshold AND if multiple speakers exceed threshold, require margin >= 0.035
    ambiguous = len(rankings) > 1 and second_score >= effective_threshold and margin < 0.035

    if best["score"] >= effective_threshold and not ambiguous:
        return {
            "matched_user_id": best["user_id"],
            "matched_user_name": best["name"],
            "is_common_fallback": False,
            "reason": "voz_reconhecida",
            "confidence": best["score"],
            "margin": margin,
            "threshold": round(effective_threshold, 3),
            "query_metrics": query_emb["metrics"],
            "audio_quality": {
                "voiced_duration_s": vad["voiced_duration_s"],
                "snr_db": vad["snr_db"],
            },
            "rankings": rankings,
        }

    return {
        "matched_user_id": common_user_id,
        "matched_user_name": "Usuário Comum",
        "is_common_fallback": True,
        "reason": "voz_ambigua" if ambiguous else "abaixo_do_limiar",
        "confidence": best["score"],
        "closest_candidate": best["name"],
        "margin": margin,
        "threshold": round(effective_threshold, 3),
        "query_metrics": query_emb["metrics"],
        "audio_quality": {
            "voiced_duration_s": vad["voiced_duration_s"],
            "snr_db": vad["snr_db"],
        },
        "rankings": rankings,
    }
