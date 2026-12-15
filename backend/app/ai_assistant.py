"""
Orquestrador 100% Local da Assistente Creuza (Zero Créditos / Offline)
======================================================================
Integra em um único pipeline local:
  1. Reconhecimento de Fala Local (`local_speech.transcribe_wav_locally`)
  2. Detecção Fonética Tolerante da Palavra de Ativação (Wake Word)
  3. Inteligência Conversacional & NLU Semântico Local (`local_intelligence.run_local_brain`)
  4. Execução Estruturada no Banco SQLite Isolado por Locutor (`database.py`)
  5. Síntese de Voz Local com Modelagem DSP de Idade, Gênero e Sotaque (`local_speech.synthesize_speech_locally`)
"""

from __future__ import annotations

import difflib
import re
from typing import Any, Dict, List, Optional

from . import database as db
from . import local_intelligence as li
from . import local_speech as ls


def contains_wake_word_fuzzy(transcript: str, assistant_name: str) -> bool:
    """
    Check if `transcript` contains the configured `assistant_name`, tolerating
    natural phonetic spelling variations (e.g. 'Creusa' / 'Creuza' / 'Cleuza').
    """
    if not transcript or not assistant_name:
        return False
    norm_t = li.normalize_pt(transcript)
    norm_name = li.normalize_pt(assistant_name)
    if not norm_name:
        return True
    if norm_name in norm_t:
        return True

    # Phonetic normalization for Portuguese (z/s, c/k, l/r swaps common in accents)
    def _phonetic_key(w: str) -> str:
        return w.replace("z", "s").replace("k", "c").replace("y", "i").replace("w", "v").replace("h", "")

    p_name = _phonetic_key(norm_name)
    words = norm_t.split()
    name_word_count = len(norm_name.split())

    for i in range(len(words)):
        candidate = " ".join(words[i : i + name_word_count])
        p_cand = _phonetic_key(candidate)
        if p_cand == p_name:
            return True
        ratio = difflib.SequenceMatcher(None, p_name, p_cand).ratio()
        if ratio >= 0.76:
            return True
    return False


def strip_wake_word(transcript: str, assistant_name: str) -> str:
    """Remove leading greeting + wake word (including close phonetic spellings like Creusa/Creuza)."""
    if not transcript:
        return ""
    words = transcript.strip().split()
    if not words:
        return ""

    norm_name = li.normalize_pt(assistant_name)
    greetings = {"oi", "ola", "ei", "hey", "fala", "escuta", "bom", "dia", "boa", "tarde", "noite"}

    cut_idx = 0
    for i in range(min(4, len(words))):
        w_clean = li.normalize_pt(words[i].strip(",.!?-;:"))
        if w_clean in greetings:
            continue
        ratio = difflib.SequenceMatcher(
            None,
            norm_name.replace("z", "s"),
            w_clean.replace("z", "s"),
        ).ratio()
        if ratio >= 0.75:
            cut_idx = i + 1
            break

    if cut_idx > 0:
        remainder = " ".join(words[cut_idx:]).lstrip(" ,.:;!?-")
        return remainder if remainder else transcript.strip()

    name_esc = re.escape(assistant_name.strip())
    pattern = rf"^\s*(?:oi|olá|ola|ei|hey|fala|escuta|por favor)?\s*,?\s*{name_esc}\b[\s,.:;!?-]*"
    cleaned = re.sub(pattern, "", transcript, flags=re.IGNORECASE).strip()
    return cleaned if cleaned else transcript.strip()


def compute_browser_tts_params(cfg: Dict[str, Any]) -> Dict[str, Any]:
    """Fallback Web Speech parameters tuned to configured gender and age."""
    gender = (cfg.get("gender") or "Feminino").lower()
    age = int(cfg.get("age") or 42)

    if gender.startswith("masc"):
        base_pitch = 0.82
    elif gender.startswith("neut"):
        base_pitch = 0.96
    else:
        base_pitch = 1.08

    if age < 26:
        pitch = base_pitch + 0.08
        rate = 1.06
    elif age < 52:
        pitch = base_pitch
        rate = 1.00
    else:
        pitch = max(0.72, base_pitch - 0.08)
        rate = 0.93

    return {
        "lang": "pt-BR",
        "pitch": round(pitch, 2),
        "rate": round(rate, 2),
        "gender": cfg.get("gender", "Feminino"),
    }


def execute_structured_actions(user_id: str, actions: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Apply assistant actions to the identified user's SQLite workspace and return execution receipts."""
    executed: List[Dict[str, Any]] = []
    for act in actions or []:
        atype = (act.get("type") or "").strip()
        try:
            if atype == "create_alarm":
                t_str = (act.get("time_str") or "07:00").strip()
                ring = (act.get("ringtone") or "aurora").strip().lower()
                if ring not in {"aurora", "classico", "cristal", "marimba", "radar", "bossa"}:
                    ring = "aurora"
                created = db.create_alarm(
                    user_id=user_id,
                    time_str=t_str,
                    label=act.get("label") or "Despertador",
                    ringtone=ring,
                    days=act.get("days") if isinstance(act.get("days"), list) else [],
                )
                executed.append({"type": atype, "panel": "alarms", "entity_id": created.get("id"), "item": created})

            elif atype == "toggle_alarm" and act.get("id"):
                alarms = db.list_alarms(user_id)
                target = next((a for a in alarms if a["id"] == int(act["id"])), None)
                if target:
                    upd = db.update_alarm(int(act["id"]), user_id, {"enabled": not target["enabled"]})
                    executed.append({"type": atype, "panel": "alarms", "entity_id": int(act["id"]), "item": upd})

            elif atype == "delete_alarm" and act.get("id"):
                db.delete_alarm(int(act["id"]), user_id)
                executed.append({"type": atype, "panel": "alarms", "entity_id": int(act["id"])})

            elif atype == "create_reminder":
                title = act.get("title") or act.get("label")
                if title:
                    created = db.create_reminder(
                        user_id=user_id,
                        title=title,
                        due_at=act.get("due_at") or "",
                        priority=act.get("priority") or "media",
                        notes=act.get("notes") or "",
                    )
                    executed.append({"type": atype, "panel": "reminders", "entity_id": created.get("id"), "item": created})

            elif atype == "complete_reminder" and act.get("id"):
                upd = db.update_reminder(int(act["id"]), user_id, {"completed": True})
                executed.append({"type": atype, "panel": "reminders", "entity_id": int(act["id"]), "item": upd})

            elif atype == "delete_reminder" and act.get("id"):
                db.delete_reminder(int(act["id"]), user_id)
                executed.append({"type": atype, "panel": "reminders", "entity_id": int(act["id"])})

            elif atype == "add_shopping_item":
                iname = act.get("item_name") or act.get("title")
                if iname:
                    created = db.create_shopping_item(
                        user_id=user_id,
                        item_name=iname,
                        quantity=str(act.get("quantity") or "1 un"),
                        category=act.get("category") or "Mercado",
                    )
                    executed.append({"type": atype, "panel": "shopping", "entity_id": created.get("id"), "item": created})

            elif atype == "check_shopping_item" and act.get("id"):
                upd = db.update_shopping_item(int(act["id"]), user_id, {"checked": True})
                executed.append({"type": atype, "panel": "shopping", "entity_id": int(act["id"]), "item": upd})

            elif atype == "delete_shopping_item" and act.get("id"):
                db.delete_shopping_item(int(act["id"]), user_id)
                executed.append({"type": atype, "panel": "shopping", "entity_id": int(act["id"])})

            elif atype == "add_bill":
                btitle = act.get("title") or act.get("label")
                if btitle:
                    created = db.create_bill(
                        user_id=user_id,
                        title=btitle,
                        amount=float(act.get("amount") or 0.0),
                        due_date=act.get("due_date") or "",
                        category=act.get("category") or "Contas Fixas",
                        paid=bool(act.get("paid", False)),
                    )
                    executed.append({"type": atype, "panel": "bills", "entity_id": created.get("id"), "item": created})

            elif atype == "pay_bill" and act.get("id"):
                upd = db.update_bill(int(act["id"]), user_id, {"paid": True})
                executed.append({"type": atype, "panel": "bills", "entity_id": int(act["id"]), "item": upd})

            elif atype == "delete_bill" and act.get("id"):
                db.delete_bill(int(act["id"]), user_id)
                executed.append({"type": atype, "panel": "bills", "entity_id": int(act["id"])})

            elif atype == "save_memory":
                fact = act.get("fact") or act.get("title")
                if fact:
                    created = db.add_memory(
                        user_id=user_id,
                        fact=fact,
                        category=act.get("category") or "pessoal",
                        importance=int(act.get("importance") or 3),
                    )
                    executed.append({"type": atype, "panel": "memories", "entity_id": created.get("id"), "item": created})
        except Exception:
            continue
    return executed


def process_conversation_turn(
    user_id: str,
    raw_transcript: str,
    speaker_info: Dict[str, Any],
    generate_tts: bool = True,
) -> Dict[str, Any]:
    """
    Execute a 100% local conversational turn isolated to `user_id`:
    - Strip wake word
    - Run `local_intelligence.run_local_brain` (TF-IDF NLU + Slot Extraction + Memory Search + Regional NLG)
    - Persist executed actions & conversation history
    - Synthesize natural voice locally via SAPI5 + DSP Phase-Vocoder morphing
    """
    cfg = db.get_assistant_config(include_secret=False)
    workspace = db.get_user_workspace(user_id)

    clean_text = strip_wake_word(raw_transcript, cfg.get("name", "Creuza"))
    parsed_result = li.run_local_brain(
        utterance=clean_text,
        cfg=cfg,
        workspace=workspace,
        speaker_info=speaker_info,
    )

    final_user_text = (parsed_result.get("user_transcript") or clean_text or raw_transcript).strip()
    spoken_reply = (parsed_result.get("spoken_reply") or "Prontinho!").strip()
    target_panel = parsed_result.get("target_panel")
    gesture_reason = (parsed_result.get("panel_gesture_reason") or "").strip()
    actions = parsed_result.get("actions") or []

    executed_actions = execute_structured_actions(user_id, actions)

    if not target_panel and executed_actions:
        target_panel = executed_actions[-1].get("panel")

    highlighted_ids = [
        {"panel": ea.get("panel"), "id": ea.get("entity_id"), "type": ea.get("type")}
        for ea in executed_actions
        if ea.get("entity_id")
    ]

    ui_action = {
        "target_panel": target_panel,
        "gesture_reason": gesture_reason or (f"Manipulando {target_panel}" if target_panel else ""),
        "highlighted_items": highlighted_ids,
    }

    db.add_message(
        user_id=user_id,
        role="user",
        content=final_user_text,
        speaker_confidence=speaker_info.get("confidence"),
    )
    assistant_msg = db.add_message(
        user_id=user_id,
        role="assistant",
        content=spoken_reply,
        speaker_confidence=speaker_info.get("confidence"),
        ui_action=ui_action,
    )

    tts_wav_b64 = None
    if generate_tts:
        tts_wav_b64 = ls.synthesize_speech_locally(spoken_reply, cfg)

    updated_workspace = db.get_user_workspace(user_id)

    return {
        "ignored_no_wake_word": False,
        "engine": "creuza-local-brain-v2",
        "speaker": speaker_info,
        "user_transcript": final_user_text,
        "raw_stt_transcript": raw_transcript,
        "spoken_reply": spoken_reply,
        "ui_action": ui_action,
        "executed_actions": executed_actions,
        "tts_wav_base64": tts_wav_b64,
        "browser_tts": compute_browser_tts_params(cfg),
        "assistant_message": assistant_msg,
        "workspace": updated_workspace,
    }
