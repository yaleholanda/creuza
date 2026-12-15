from __future__ import annotations

import socket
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
    ls.warmup_local_stt_async()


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


class BillCreateModel(BaseModel):
    title: str
    amount: float
    due_date: str = ""
    category: str = "Contas Fixas"
    paid: bool = False
    notes: str = ""


class MemoryCreateModel(BaseModel):
    fact: str
    category: str = "pessoal"
    importance: int = 3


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
        "users": users,
        "calibration_passages": vb.CALIBRATION_PASSAGES,
        "workspace": workspace,
        "network": {
            "lan_ip": lan_ip,
            "hostname": socket.gethostname(),
            "engine": "100% Local (STT INT8 + Biometria DSP + NLU Semântico + TTS DSP)",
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
    return cfg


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
    tts_b64 = ls.synthesize_speech_locally(sample_text, temp_cfg)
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
        min_sec = 2.0 if refine else 2.8
        new_profile = vb.build_or_update_voice_profile(
            audio_bytes=audio_bytes,
            existing_profile=existing_vp,
            min_voiced_seconds=min_sec,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Falha ao processar áudio de sintonia: {exc}")

    updated_user = db.save_user_voice_profile(user_id, new_profile)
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

@app.post("/api/converse")
async def api_converse(
    transcript: str = Form(""),
    fallback_user_id: str = Form(db.COMMON_USER_ID),
    lock_user: bool = Form(False),
    generate_tts: bool = Form(True),
    require_wake_word: bool = Form(False),
    audio: Optional[UploadFile] = File(None),
) -> Dict[str, Any]:
    cfg = db.get_assistant_config(include_secret=False)
    assistant_name = cfg.get("name", "Creuza")

    wav_bytes: Optional[bytes] = None
    if audio is not None:
        raw = await audio.read()
        if len(raw) > 100:
            wav_bytes = raw

    # Step 1: Local Speech-to-Text on WAV audio (zero external cloud calls!)
    effective_transcript = transcript.strip()
    if wav_bytes and not effective_transcript:
        stt_info = ls.transcribe_wav_locally(wav_bytes, assistant_name=assistant_name)
        effective_transcript = stt_info["text"].strip()

    if not effective_transcript:
        if require_wake_word:
            return {"ignored_no_wake_word": True, "raw_stt_transcript": ""}
        raise HTTPException(
            status_code=422,
            detail="Não consegui captar nenhuma fala clara no áudio. Fale um pouquinho mais perto do microfone!",
        )

    # Step 2: If in continuous hands-free mode, only respond when wake word (assistant name) was spoken!
    if require_wake_word and not ai.contains_wake_word_fuzzy(effective_transcript, assistant_name):
        return {
            "ignored_no_wake_word": True,
            "raw_stt_transcript": effective_transcript,
        }

    # Step 3: Biometric Speaker Identification from WAV audio!
    if wav_bytes and not lock_user:
        all_users = db.list_users(include_vectors=True)
        try:
            speaker_info = vb.identify_speaker_from_wav(
                audio_bytes=wav_bytes,
                enrolled_users=all_users,
                threshold=float(cfg.get("speaker_threshold", 0.72)),
                common_user_id=db.COMMON_USER_ID,
            )
            target_user_id = speaker_info["matched_user_id"]
        except Exception:
            target_user_id = db.COMMON_USER_ID
            speaker_info = {
                "matched_user_id": db.COMMON_USER_ID,
                "matched_user_name": "Usuário Comum",
                "is_common_fallback": True,
                "reason": "erro_leitura_audio",
                "confidence": 0.0,
                "rankings": [],
            }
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


@app.post("/api/workspace/{user_id}/bills")
def api_create_bill(user_id: str, body: BillCreateModel) -> Dict[str, Any]:
    return db.create_bill(user_id, body.title, body.amount, body.due_date, body.category, body.paid, body.notes)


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
