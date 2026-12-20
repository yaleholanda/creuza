from __future__ import annotations

import socket
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import ai_assistant as ai
from . import database as db
from . import local_speech as ls
from . import nfce_parser as nfce
from . import voice_biometrics as vb

app = FastAPI(
    title="Creuza — Assistente Pessoal 100% Local de Intranet (Zero Créditos)",
    version="2.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def on_startup() -> None:
    db.init_db()
    cfg = db.get_assistant_config(include_secret=False)
    db.add_log(
        category="sistema",
        level="info",
        message=f"Servidor iniciado na intranet (Assistente: {cfg.get('name', 'Creuza')}, {cfg.get('gender')}, {cfg.get('age')} anos, sotaque {cfg.get('accent')}).",
        details={"lan_ip": get_lan_ip(), "hostname": socket.gethostname()},
    )
    ls.warmup_local_stt_async()
    ls.warmup_local_tts_async()


def get_lan_ip() -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.settimeout(0.2)
        s.connect(("10.255.255.255", 1))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


# -------------------- PYDANTIC MODELS --------------------

class ConfigUpdateModel(BaseModel):
    name: Optional[str] = None
    age: Optional[int] = None
    accent: Optional[str] = None
    gender: Optional[str] = None
    speaker_threshold: Optional[float] = None
    is_configured: Optional[bool] = None


class VoicePreviewModel(BaseModel):
    name: str = "Creuza"
    age: int = 42
    accent: str = "Mineiro"
    gender: str = "Feminino"


class CreateUserModel(BaseModel):
    name: str
    department: str = ""
    avatar_color: str = ""


class AlarmCreateModel(BaseModel):
    time_str: str
    label: str = "Despertador"
    ringtone: str = "aurora"
    days: List[str] = []


class ReminderCreateModel(BaseModel):
    title: str
    due_at: str = ""
    priority: str = "media"
    notes: str = ""


class ShoppingCreateModel(BaseModel):
    item_name: str
    quantity: str = "1 un"
    category: str = "Mercado"


class PantryCreateModel(BaseModel):
    item_name: str
    quantity: float = 1.0
    unit: str = "un"
    min_quantity: Optional[float] = 1.0
    category: str = "Mercado"
    mode: str = "set"


class BillCreateModel(BaseModel):
    title: str
    amount: float
    due_date: str = ""
    category: str = "Contas Fixas"
    recurrence: str = ""
    paid: bool = False
    notes: str = ""


class MemoryCreateModel(BaseModel):
    fact: str
    category: str = "pessoal"
    importance: int = 3


class NfceParseModel(BaseModel):
    qr_url: str


class NfceApplyItemModel(BaseModel):
    nfce_name: str
    quantity: str = "1 un"
    shopping_item_id: Optional[int] = None
    product_name: str = ""
    category: str = "Mercado"
    mark_checked: bool = True
    save_to_catalog: bool = True


class NfceApplyModel(BaseModel):
    store_name: str = ""
    items: List[NfceApplyItemModel] = []


# -------------------- BOOTSTRAP & CONFIG --------------------

@app.get("/api/bootstrap")
def api_bootstrap(user_id: str = db.COMMON_USER_ID) -> Dict[str, Any]:
    cfg = db.get_assistant_config(include_secret=False)
    cfg.pop("has_api_key", None)
    cfg.pop("gemini_api_key_masked", None)
    cfg["local_mode"] = True
    users = db.list_users(include_vectors=False)
    workspace = db.get_user_workspace(user_id)
    lan_ip = get_lan_ip()
    return {
        "config": cfg,
        "home_layout": db.get_home_layout(),
        "users": users,
        "calibration_passages": vb.CALIBRATION_PASSAGES,
        "workspace": workspace,
        "network": {
            "lan_ip": lan_ip,
            "http_port": 8000,
            "https_port": 8443,
            "hostname": socket.gethostname(),
            "engine": "100% Local (STT INT8 + Biometria DSP + NLU Semântico + Voz Neural Kokoro)",
        },
    }


@app.get("/api/config")
def api_get_config() -> Dict[str, Any]:
    cfg = db.get_assistant_config(include_secret=False)
    cfg.pop("has_api_key", None)
    cfg.pop("gemini_api_key_masked", None)
    cfg["local_mode"] = True
    return cfg


@app.put("/api/config")
def api_update_config(body: ConfigUpdateModel) -> Dict[str, Any]:
    payload = body.model_dump(exclude_none=True)
    if "is_configured" in payload:
        payload["is_configured"] = 1 if payload["is_configured"] else 0
    cfg = db.update_assistant_config(payload)
    cfg.pop("has_api_key", None)
    cfg.pop("gemini_api_key_masked", None)
    cfg["local_mode"] = True
    db.add_log(
        category="sistema",
        level="success",
        message=f"Configuração atualizada: {cfg.get('name')} ({cfg.get('gender')}, {cfg.get('age')} anos, sotaque {cfg.get('accent')}, rigor {round(float(cfg.get('speaker_threshold', 0.72))*100)}%).",
        details=payload,
    )
    return cfg


@app.put("/api/home-layout")
def api_update_home_layout(body: Dict[str, Any]) -> Dict[str, Any]:
    return db.update_home_layout(body)


_WEATHER_CACHE: Dict[str, Dict[str, Any]] = {}
_WEATHER_CACHE_TTL_S = 900  # 15 minutes


def _wmo_weather_pt(code: int) -> Dict[str, str]:
    if code == 0:
        return {"label": "Céu limpo", "icon": "sun"}
    if code in (1, 2):
        return {"label": "Parcialmente nublado", "icon": "partly_cloudy"}
    if code == 3:
        return {"label": "Nublado", "icon": "cloud"}
    if code in (45, 48):
        return {"label": "Neblina", "icon": "fog"}
    if code in (51, 53, 55, 56, 57):
        return {"label": "Garoa", "icon": "drizzle"}
    if code in (61, 63, 65, 66, 67, 80, 81, 82):
        return {"label": "Chuva", "icon": "rain"}
    if code in (95, 96, 99):
        return {"label": "Tempestade", "icon": "storm"}
    return {"label": "Tempo estável", "icon": "partly_cloudy"}


@app.get("/api/weather")
def api_get_weather(city: str = "São Paulo") -> Dict[str, Any]:
    import requests as _req

    q = (city or "São Paulo").strip()
    cache_key = q.lower()
    now_ts = time.time()
    cached = _WEATHER_CACHE.get(cache_key)
    if cached and (now_ts - cached["ts"]) < _WEATHER_CACHE_TTL_S:
        return cached["data"]

    orig_gai = socket.getaddrinfo

    def _ipv4_only(*args, **kwargs):
        res = orig_gai(*args, **kwargs)
        v4 = [r for r in res if r[0] == socket.AF_INET]
        return v4 or res

    socket.getaddrinfo = _ipv4_only
    try:
        geo = _req.get(
            "https://geocoding-api.open-meteo.com/v1/search",
            params={"name": q, "count": 1, "language": "pt", "format": "json"},
            timeout=6,
        ).json()
        results = geo.get("results") or []
        if not results:
            return {"error": f"Cidade '{q}' não encontrada.", "city": q}
        loc = results[0]
        lat, lon = loc["latitude"], loc["longitude"]
        resolved_city = loc.get("name", q)
        admin = loc.get("admin1", "")

        fc = _req.get(
            "https://api.open-meteo.com/v1/forecast",
            params={
                "latitude": lat,
                "longitude": lon,
                "current": "temperature_2m,relative_humidity_2m,apparent_temperature,is_day,weather_code,wind_speed_10m",
                "daily": "temperature_2m_max,temperature_2m_min",
                "timezone": "auto",
                "forecast_days": 1,
            },
            timeout=6,
        ).json()
        cur = fc.get("current") or {}
        daily = fc.get("daily") or {}
        wmo = _wmo_weather_pt(int(cur.get("weather_code", 1)))
        data = {
            "city": resolved_city,
            "region": admin,
            "temperature": round(float(cur.get("temperature_2m", 0.0)), 1),
            "feels_like": round(float(cur.get("apparent_temperature", 0.0)), 1),
            "humidity": int(cur.get("relative_humidity_2m", 0)),
            "wind_kmh": round(float(cur.get("wind_speed_10m", 0.0)), 1),
            "is_day": bool(cur.get("is_day", 1)),
            "temp_max": round(float((daily.get("temperature_2m_max") or [0])[0]), 1),
            "temp_min": round(float((daily.get("temperature_2m_min") or [0])[0]), 1),
            "condition": wmo["label"],
            "icon": wmo["icon"],
        }
        _WEATHER_CACHE[cache_key] = {"ts": now_ts, "data": data}
        return data
    except Exception as exc:
        return {"error": f"Clima indisponível offline: {exc}", "city": q}
    finally:
        socket.getaddrinfo = orig_gai


@app.post("/api/config/preview-voice")
def api_preview_voice(body: VoicePreviewModel) -> Dict[str, Any]:
    temp_cfg = {
        "name": body.name,
        "age": body.age,
        "accent": body.accent,
        "gender": body.gender,
    }

    greeting_by_accent = {
        "Mineiro": f"Oi! Eu sou {body.name}, tenho {body.age} anos. Uai, rodo cem por cento local na sua intranet sem gastar nenhum crédito!",
        "Nordestino": f"Olá! Eu sou {body.name}, tenho {body.age} anos. Oxe, estou pronta pra cuidar dos seus lembretes e contas localmente, visse?",
        "Baiano": f"Oi, minha joia! Eu sou {body.name}, tenho {body.age} anos e funciono todinha aqui na rede local.",
        "Carioca": f"Fala! Eu sou {body.name}, tenho {body.age} anos. Beleza? Só me chamar pelo nome que eu resolvo tudo offline!",
        "Paulista": f"Olá! Eu sou {body.name}, tenho {body.age} anos. Combinado? É só me chamar que organizo tudo localmente.",
        "Gaúcho": f"Olá! Eu sou {body.name}, tenho {body.age} anos. Bah, tudo certo pra te ajudar aqui na intranet!",
        "Nortista": f"Olá! Eu sou {body.name}, tenho {body.age} anos. Égua, pode contar comigo pra organizar toda a sua rotina!",
        "Neutro": f"Olá! Eu sou {body.name}, tenho {body.age} anos e opero cem por cento localmente na sua intranet.",
    }
    sample_text = greeting_by_accent.get(body.accent, greeting_by_accent["Neutro"])
    t0 = time.perf_counter()
    tts_b64 = ls.synthesize_speech_locally(sample_text, temp_cfg)
    ms = int((time.perf_counter() - t0) * 1000)
    db.add_log(
        category="tts",
        level="success" if tts_b64 else "warning",
        message=f"Teste de voz executado ({body.name}, {body.gender}, {body.age} anos, {body.accent}).",
        details={
            "engine": "Kokoro-82M pt-BR (24 kHz)" if ls._KOKORO_MODEL is not None else "SAPI5 Fallback",
            "sample_text": sample_text,
        },
        duration_ms=ms,
    )
    return {
        "text": sample_text,
        "tts_wav_base64": tts_b64,
        "browser_tts": ai.compute_browser_tts_params(temp_cfg),
    }


# -------------------- USERS & VOICE CALIBRATION --------------------

@app.get("/api/users")
def api_list_users() -> List[Dict[str, Any]]:
    return db.list_users(include_vectors=False)


@app.post("/api/users")
def api_create_user(body: CreateUserModel) -> Dict[str, Any]:
    if not body.name.strip():
        raise HTTPException(status_code=400, detail="Informe o nome da pessoa.")
    return db.create_user(body.name, body.department, body.avatar_color)


@app.delete("/api/users/{user_id}")
def api_delete_user(user_id: str) -> Dict[str, Any]:
    if user_id == db.COMMON_USER_ID:
        raise HTTPException(status_code=400, detail="O perfil de Usuário Comum é fixo do sistema.")
    ok = db.delete_user(user_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Usuário não encontrado.")
    return {"deleted": True, "users": db.list_users(include_vectors=False)}


@app.post("/api/users/{user_id}/calibrate")
async def api_calibrate_user_voice(
    user_id: str,
    audio: UploadFile = File(...),
    refine: bool = Form(False),
) -> Dict[str, Any]:
    if user_id == db.COMMON_USER_ID:
        raise HTTPException(
            status_code=400,
            detail="O Usuário Comum não exige sintonia. Crie ou selecione seu perfil pessoal para calibrar a voz.",
        )
    user_full = db.get_user(user_id, include_vectors=True)
    if not user_full:
        raise HTTPException(status_code=404, detail="Usuário não encontrado.")

    audio_bytes = await audio.read()
    existing_vp = user_full.get("voice_profile") if refine else None

    try:
        t_cal = time.perf_counter()
        min_sec = 2.0 if refine else 2.8
        new_profile = vb.build_or_update_voice_profile(
            audio_bytes=audio_bytes,
            existing_profile=existing_vp,
            min_voiced_seconds=min_sec,
        )
        cal_ms = int((time.perf_counter() - t_cal) * 1000)
    except ValueError as exc:
        db.add_log(
            category="biometria",
            level="warning",
            message=f"Sintonia vocal recusada para {user_full.get('name', user_id)}: {exc}",
            user_id=user_id,
            user_name=user_full.get("name", ""),
        )
        raise HTTPException(status_code=422, detail=str(exc))
    except Exception as exc:
        db.add_log(
            category="biometria",
            level="error",
            message=f"Erro na sintonia vocal de {user_full.get('name', user_id)}: {exc}",
            user_id=user_id,
            user_name=user_full.get("name", ""),
        )
        raise HTTPException(status_code=500, detail=f"Falha ao processar áudio de sintonia: {exc}")

    updated_user = db.save_user_voice_profile(user_id, new_profile)
    db.add_log(
        category="biometria",
        level="success",
        message=f"Sintonia vocal {'refinada' if refine else 'calibrada'} para {updated_user.get('name')} ({new_profile['sample_count']} amostra(s)).",
        details=new_profile.get("metrics", {}),
        user_id=user_id,
        user_name=updated_user.get("name", ""),
        duration_ms=cal_ms,
    )
    return {
        "user": updated_user,
        "users": db.list_users(include_vectors=False),
        "metrics": new_profile["metrics"],
        "sample_count": new_profile["sample_count"],
    }


@app.post("/api/users/{user_id}/reset-voice")
def api_reset_user_voice(user_id: str) -> Dict[str, Any]:
    updated = db.reset_user_voice_profile(user_id)
    return {"user": updated, "users": db.list_users(include_vectors=False)}


@app.post("/api/voice/identify")
async def api_identify_voice(audio: UploadFile = File(...)) -> Dict[str, Any]:
    audio_bytes = await audio.read()
    cfg = db.get_assistant_config(include_secret=False)
    all_users = db.list_users(include_vectors=True)
    try:
        return vb.identify_speaker_from_wav(
            audio_bytes=audio_bytes,
            enrolled_users=all_users,
            threshold=float(cfg.get("speaker_threshold", 0.72)),
            common_user_id=db.COMMON_USER_ID,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


# -------------------- CONVERSATION (100% LOCAL STT + BIOMETRICS + LOCAL BRAIN + LOCAL TTS) --------------------

_AUDIO_EXECUTOR = ThreadPoolExecutor(max_workers=2)


@app.post("/api/converse")
async def api_converse(
    transcript: str = Form(""),
    fallback_user_id: str = Form(db.COMMON_USER_ID),
    lock_user: bool = Form(False),
    generate_tts: bool = Form(True),
    require_wake_word: bool = Form(False),
    from_armed_wake: bool = Form(False),
    audio: Optional[UploadFile] = File(None),
) -> Dict[str, Any]:
    cfg = db.get_assistant_config(include_secret=False)
    assistant_name = cfg.get("name", "Creuza")

    wav_bytes: Optional[bytes] = None
    if audio is not None:
        raw = await audio.read()
        if len(raw) > 100:
            wav_bytes = raw

    # Step 1 & 3 (PARALLEL): Run Local STT + Speaker Biometrics simultaneously!
    effective_transcript = transcript.strip()
    stt_info: Optional[Dict[str, Any]] = None
    stt_ms: Optional[int] = None
    bio_future = None
    t_bio_start = time.perf_counter()

    if wav_bytes and not lock_user:
        all_users = db.list_users(include_vectors=True)
        bio_future = _AUDIO_EXECUTOR.submit(
            vb.identify_speaker_from_wav,
            wav_bytes,
            all_users,
            float(cfg.get("speaker_threshold", 0.72)),
            db.COMMON_USER_ID,
        )

    if wav_bytes and not effective_transcript:
        t_stt = time.perf_counter()
        stt_info = ls.transcribe_wav_locally(wav_bytes, assistant_name=assistant_name)
        stt_ms = int((time.perf_counter() - t_stt) * 1000)
        effective_transcript = stt_info["text"].strip()
        if effective_transcript:
            db.add_log(
                category="stt",
                level="info",
                message=f"Fala transcrita: \"{effective_transcript}\"",
                details={
                    "confidence": stt_info.get("confidence"),
                    "voiced_duration_s": round(float(stt_info.get("voiced_duration_s") or 0.0), 2),
                    "require_wake_word": require_wake_word,
                    "from_armed_wake": from_armed_wake,
                },
                duration_ms=stt_ms,
            )

    if not effective_transcript:
        if require_wake_word or from_armed_wake:
            return {"ignored_no_wake_word": True, "raw_stt_transcript": ""}
        db.add_log(
            category="stt",
            level="warning",
            message="Áudio recebido sem fala inteligível.",
            details={"audio_bytes": len(wav_bytes) if wav_bytes else 0},
            duration_ms=stt_ms,
        )
        raise HTTPException(
            status_code=422,
            detail="Não consegui captar nenhuma fala clara no áudio. Fale um pouquinho mais perto do microfone!",
        )

    # Step 2: Check wake word and separate any substantive command from the name call
    has_wake_word, command_after_wake = ai.extract_command_after_wake_word(
        effective_transcript, assistant_name
    )

    # If in continuous hands-free mode (not yet armed), ignore speech that didn't call her name
    if require_wake_word and not has_wake_word:
        db.add_log(
            category="stt",
            level="info",
            message=f"Fala ambiente ignorada (sem \"{assistant_name}\"): \"{effective_transcript}\"",
            details={"raw_transcript": effective_transcript, "expected_wake_word": assistant_name},
            duration_ms=stt_ms,
        )
        return {
            "ignored_no_wake_word": True,
            "raw_stt_transcript": effective_transcript,
        }

    # Step 3: Collect parallel Biometric Speaker Identification result (already ran during STT!)
    if bio_future is not None:
        try:
            speaker_info = bio_future.result(timeout=10)
            bio_ms = int((time.perf_counter() - t_bio_start) * 1000)
            target_user_id = speaker_info["matched_user_id"]
            db.add_log(
                category="biometria",
                level="info" if speaker_info.get("is_common_fallback") else "success",
                message=(
                    f"Locutor identificado: {speaker_info.get('matched_user_name')} "
                    f"({round(float(speaker_info.get('confidence') or 0) * 100)}%)"
                ),
                details={
                    "reason": speaker_info.get("reason"),
                    "confidence": speaker_info.get("confidence"),
                    "is_common_fallback": speaker_info.get("is_common_fallback"),
                    "rankings": speaker_info.get("rankings", [])[:3],
                },
                user_id=target_user_id,
                user_name=speaker_info.get("matched_user_name", ""),
                duration_ms=bio_ms,
            )
        except Exception as exc:
            target_user_id = db.COMMON_USER_ID
            speaker_info = {
                "matched_user_id": db.COMMON_USER_ID,
                "matched_user_name": "Usuário Comum",
                "is_common_fallback": True,
                "reason": "erro_leitura_audio",
                "confidence": 0.0,
                "rankings": [],
            }
            db.add_log(
                category="biometria",
                level="warning",
                message=f"Fallback para Usuário Comum na identificação vocal: {exc}",
            )
    else:
        u = db.get_user(fallback_user_id) or db.get_user(db.COMMON_USER_ID)
        target_user_id = u["id"]
        speaker_info = {
            "matched_user_id": u["id"],
            "matched_user_name": u["name"],
            "is_common_fallback": bool(u.get("is_common")),
            "reason": "modo_texto_ou_fixado",
            "confidence": 1.0 if not u.get("is_common") else 0.0,
            "rankings": [],
        }

    # Step 3.5: Wake-only call ("Creuza", "Oi Creuza", etc.) -> wait for command instead of interacting!
    if has_wake_word and not command_after_wake and (wav_bytes is not None or require_wake_word):
        db.add_log(
            category="wake",
            level="success",
            message=f"Chamada pelo nome \"{assistant_name}\" detectada — aguardando comando.",
            details={"raw_transcript": effective_transcript, "mode": "hands_free" if require_wake_word else "push_to_talk"},
            user_id=target_user_id,
            user_name=speaker_info.get("matched_user_name", ""),
            duration_ms=stt_ms,
        )
        return {
            "ignored_no_wake_word": False,
            "wake_only": True,
            "awaiting_command": True,
            "speaker": speaker_info,
            "raw_stt_transcript": effective_transcript,
            "workspace": db.get_user_workspace(target_user_id),
        }

    # Step 4: Run isolated 100% Local Intelligence Turn
    return ai.process_conversation_turn(
        user_id=target_user_id,
        raw_transcript=effective_transcript,
        speaker_info=speaker_info,
        generate_tts=generate_tts,
    )


# -------------------- WORKSPACE CRUD ENDPOINTS --------------------

@app.get("/api/workspace/{user_id}")
def api_get_workspace(user_id: str) -> Dict[str, Any]:
    return db.get_user_workspace(user_id)


@app.post("/api/workspace/{user_id}/alarms")
def api_create_alarm(user_id: str, body: AlarmCreateModel) -> Dict[str, Any]:
    return db.create_alarm(user_id, body.time_str, body.label, body.ringtone, body.days)


@app.patch("/api/workspace/{user_id}/alarms/{alarm_id}")
def api_update_alarm(user_id: str, alarm_id: int, body: Dict[str, Any]) -> Dict[str, Any]:
    upd = db.update_alarm(alarm_id, user_id, body)
    if not upd:
        raise HTTPException(status_code=404, detail="Despertador não encontrado.")
    return upd


@app.delete("/api/workspace/{user_id}/alarms/{alarm_id}")
def api_delete_alarm(user_id: str, alarm_id: int) -> Dict[str, Any]:
    db.delete_alarm(alarm_id, user_id)
    return {"deleted": True}


@app.post("/api/workspace/{user_id}/reminders")
def api_create_reminder(user_id: str, body: ReminderCreateModel) -> Dict[str, Any]:
    return db.create_reminder(user_id, body.title, body.due_at, body.priority, body.notes)


@app.patch("/api/workspace/{user_id}/reminders/{reminder_id}")
def api_update_reminder(user_id: str, reminder_id: int, body: Dict[str, Any]) -> Dict[str, Any]:
    upd = db.update_reminder(reminder_id, user_id, body)
    if not upd:
        raise HTTPException(status_code=404, detail="Lembrete não encontrado.")
    return upd


@app.delete("/api/workspace/{user_id}/reminders/{reminder_id}")
def api_delete_reminder(user_id: str, reminder_id: int) -> Dict[str, Any]:
    db.delete_reminder(reminder_id, user_id)
    return {"deleted": True}


@app.post("/api/workspace/{user_id}/shopping")
def api_create_shopping(user_id: str, body: ShoppingCreateModel) -> Dict[str, Any]:
    return db.create_shopping_item(user_id, body.item_name, body.quantity, body.category)


@app.patch("/api/workspace/{user_id}/shopping/{item_id}")
def api_update_shopping(user_id: str, item_id: int, body: Dict[str, Any]) -> Dict[str, Any]:
    upd = db.update_shopping_item(item_id, user_id, body)
    if not upd:
        raise HTTPException(status_code=404, detail="Item não encontrado.")
    return upd


@app.delete("/api/workspace/{user_id}/shopping/{item_id}")
def api_delete_shopping(user_id: str, item_id: int) -> Dict[str, Any]:
    db.delete_shopping_item(item_id, user_id)
    return {"deleted": True}


@app.delete("/api/workspace/{user_id}/known-products/{product_id}")
def api_delete_known_product(user_id: str, product_id: int) -> Dict[str, Any]:
    db.delete_known_product(product_id, user_id)
    return {"deleted": True}


@app.post("/api/workspace/{user_id}/pantry")
def api_upsert_pantry(user_id: str, body: PantryCreateModel) -> Dict[str, Any]:
    res = db.upsert_pantry_item(
        user_id=user_id,
        item_name=body.item_name,
        quantity=body.quantity,
        unit=body.unit,
        category=body.category,
        min_quantity=body.min_quantity,
        mode=body.mode,
    )
    if not res:
        raise HTTPException(status_code=400, detail="Informe o nome do item da despensa.")
    return res


@app.patch("/api/workspace/{user_id}/pantry/{item_id}")
def api_update_pantry(user_id: str, item_id: int, body: Dict[str, Any]) -> Dict[str, Any]:
    upd = db.update_pantry_item(item_id, user_id, body)
    if not upd:
        raise HTTPException(status_code=404, detail="Item da despensa não encontrado.")
    return upd


@app.delete("/api/workspace/{user_id}/pantry/{item_id}")
def api_delete_pantry(user_id: str, item_id: int) -> Dict[str, Any]:
    db.delete_pantry_item(item_id, user_id)
    return {"deleted": True}


@app.post("/api/workspace/{user_id}/nfce/parse")
def api_parse_nfce(user_id: str, body: NfceParseModel) -> Dict[str, Any]:
    t0 = time.perf_counter()
    try:
        html_text = nfce.fetch_nfce_html(body.qr_url)
        parsed = nfce.parse_nfce_html(html_text)
        if not parsed["items"]:
            raise ValueError("Nenhum item foi encontrado na página da NFC-e informada.")
        shopping_items = db.list_shopping(user_id)
        known_products = db.list_known_products(user_id)
        parsed["items"] = nfce.suggest_associations_for_nfce_items(
            parsed["items"], shopping_items, known_products
        )
        ms = int((time.perf_counter() - t0) * 1000)
        db.add_log(
            category="sistema",
            level="success",
            message=f"NFC-e importada: {parsed['store_name']} ({len(parsed['items'])} itens).",
            details={"store_name": parsed["store_name"], "total_amount": parsed["total_amount"], "items_count": len(parsed["items"])},
            user_id=user_id,
            duration_ms=ms,
        )
        return parsed
    except ValueError as exc:
        db.add_log(
            category="sistema",
            level="warning",
            message=f"Falha ao importar NFC-e: {exc}",
            user_id=user_id,
        )
        raise HTTPException(status_code=422, detail=str(exc))


@app.post("/api/workspace/{user_id}/nfce/apply")
def api_apply_nfce(user_id: str, body: NfceApplyModel) -> Dict[str, Any]:
    checked_count = 0
    catalog_count = 0

    for entry in body.items:
        target_name = entry.product_name.strip()
        target_cat = entry.category.strip() or "Mercado"

        if entry.shopping_item_id and entry.mark_checked:
            upd = db.update_shopping_item(
                int(entry.shopping_item_id),
                user_id,
                {"checked": True},
            )
            if upd:
                checked_count += 1
                if not target_name:
                    target_name = upd["item_name"]
                target_cat = upd.get("category") or target_cat

        if entry.save_to_catalog and (target_name or entry.nfce_name):
            kp = db.upsert_known_product(
                user_id=user_id,
                name=target_name or entry.nfce_name.title(),
                quantity=entry.quantity or "1 un",
                category=target_cat,
                nfce_alias=entry.nfce_name,
                increment=True,
            )
            if kp:
                catalog_count += 1

    db.add_log(
        category="comando",
        level="success",
        message=f"Baixa de NFC-e ({body.store_name or 'Nota Fiscal'}): {checked_count} item(ns) baixado(s) da lista, {catalog_count} produto(s) salvo(s) no catálogo.",
        user_id=user_id,
    )
    return {
        "checked_count": checked_count,
        "catalog_count": catalog_count,
        "workspace": db.get_user_workspace(user_id),
    }


@app.post("/api/workspace/{user_id}/bills")
def api_create_bill(user_id: str, body: BillCreateModel) -> Dict[str, Any]:
    return db.create_bill(
        user_id,
        body.title,
        body.amount,
        body.due_date,
        body.category,
        body.paid,
        body.notes,
        body.recurrence,
    )


@app.patch("/api/workspace/{user_id}/bills/{bill_id}")
def api_update_bill(user_id: str, bill_id: int, body: Dict[str, Any]) -> Dict[str, Any]:
    upd = db.update_bill(bill_id, user_id, body)
    if not upd:
        raise HTTPException(status_code=404, detail="Conta não encontrada.")
    return upd


@app.delete("/api/workspace/{user_id}/bills/{bill_id}")
def api_delete_bill(user_id: str, bill_id: int) -> Dict[str, Any]:
    db.delete_bill(bill_id, user_id)
    return {"deleted": True}


@app.post("/api/workspace/{user_id}/memories")
def api_create_memory(user_id: str, body: MemoryCreateModel) -> Dict[str, Any]:
    return db.add_memory(user_id, body.fact, body.category, body.importance)


@app.delete("/api/workspace/{user_id}/memories/{memory_id}")
def api_delete_memory(user_id: str, memory_id: int) -> Dict[str, Any]:
    db.delete_memory(memory_id, user_id)
    return {"deleted": True}


# -------------------- SYSTEM & PIPELINE LOGS ENDPOINTS --------------------

@app.get("/api/logs")
def api_list_logs(
    limit: int = 200,
    category: str = "",
    level: str = "",
    search: str = "",
) -> Dict[str, Any]:
    return {
        "logs": db.list_logs(limit=limit, category=category, level=level, search=search),
        "stats": db.get_log_stats(),
    }


@app.delete("/api/logs")
def api_clear_logs() -> Dict[str, Any]:
    removed = db.clear_logs()
    db.add_log(
        category="sistema",
        level="info",
        message=f"Histórico de logs limpo ({removed} registro(s) removido(s)).",
    )
    return {
        "cleared": removed,
        "logs": db.list_logs(limit=200),
        "stats": db.get_log_stats(),
    }


# -------------------- STATIC FRONTEND HOSTING FOR INTRANET --------------------

FRONTEND_DIST = Path(__file__).resolve().parent.parent.parent / "frontend" / "dist"
if FRONTEND_DIST.exists():
    assets_dir = FRONTEND_DIST / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/{full_path:path}")
    def serve_spa(full_path: str):
        candidate = FRONTEND_DIST / full_path
        if full_path and candidate.exists() and candidate.is_file():
            return FileResponse(str(candidate))
        return FileResponse(str(FRONTEND_DIST / "index.html"))
