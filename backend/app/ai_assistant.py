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


_WAKE_GREETING_TOKENS = {
    "oi", "ola", "ei", "hey", "fala", "escuta", "ouve", "psiu", "alo",
    "bom", "boa", "dia", "tarde", "noite", "por", "favor", "licenca",
    "com", "ai", "e", "a", "o", "dona", "senhora", "senhor", "meu", "minha",
    "querida", "querido", "amiga", "amigo", "tudo", "bem", "assistente",
}

_WAKE_TRAILING_FILLERS = {
    "", "oi", "ola", "ei", "alo", "por favor", "ta ai", "esta ai",
    "voce ta ai", "voce esta ai", "me escuta", "me ouve", "escuta",
    "escuta aqui", "vem ca", "fala comigo", "pode ouvir", "tudo bem",
    "assistente", "assistente pessoal", "e ai",
}


def _phonetic_key(w: str) -> str:
    return (
        (w or "")
        .replace("z", "s")
        .replace("k", "c")
        .replace("y", "i")
        .replace("w", "v")
        .replace("h", "")
    )


def extract_command_after_wake_word(transcript: str, assistant_name: str) -> tuple[bool, str]:
    """
    Detect whether `transcript` called `assistant_name` (phonetically tolerant) and
    extract ONLY the substantive command text, returning `(has_wake_word, command_text)`.

    When the user ONLY calls the assistant by name (e.g. 'Creuza', 'Oi Creuza',
    'Bom dia Creuza', 'Creuza, por favor'), returns `(True, '')` so the system can
    enter armed listening mode and wait for the user's command instead of replying.
    """
    raw = (transcript or "").strip()
    if not raw or not (assistant_name or "").strip():
        return False, raw

    raw_words = raw.split()
    norm_words = [li.normalize_pt(w.strip(",.!?-;:()\"'")) for w in raw_words]
    norm_name = li.normalize_pt(assistant_name)
    name_tokens = [t for t in norm_name.split() if t]
    if not name_tokens:
        return True, raw

    p_name = _phonetic_key(" ".join(name_tokens))
    n_len = len(name_tokens)

    match_start = -1
    match_end = -1
    # Find ALL occurrences of the assistant name (handles repeated calls like "Oi Fernanda. Oi Fernanda.")
    name_spans = []
    i = 0
    while i <= len(norm_words) - n_len:
        cand_tokens = norm_words[i : i + n_len]
        if any(cand_tokens):
            p_cand = _phonetic_key(" ".join(cand_tokens))
            if p_cand == p_name or difflib.SequenceMatcher(None, p_name, p_cand).ratio() >= 0.76:
                name_spans.append((i, i + n_len))
                i += n_len
                continue
        i += 1

    if name_spans:
        # Use the LAST occurrence of the wake word as the command boundary
        match_start, match_end = name_spans[-1]

    if match_start == -1:
        # Fallback substring check (e.g. glued word without space)
        norm_t = li.normalize_pt(raw)
        if norm_name in norm_t or _phonetic_key(norm_name) in _phonetic_key(norm_t):
            # Remove the name occurrence and check what remains
            name_esc = re.escape(assistant_name.strip())
            rem = re.sub(name_esc, "", raw, count=1, flags=re.IGNORECASE).strip(" ,.:;!?-")
            rem_norm = li.normalize_pt(rem)
            if not rem_norm or rem_norm in _WAKE_TRAILING_FILLERS or all(
                tok in _WAKE_GREETING_TOKENS for tok in rem_norm.split()
            ):
                return True, ""
            return True, rem
        return False, raw

    # Check if every non-name token before the last wake word is just greeting/filler
    name_indices = set()
    for s_idx, e_idx in name_spans:
        name_indices.update(range(s_idx, e_idx))

    before_raw = [raw_words[k] for k in range(match_start) if k not in name_indices]
    before_norm = [norm_words[k] for k in range(match_start) if k not in name_indices and norm_words[k]]
    after_raw = raw_words[match_end:]
    after_norm = [w for w in norm_words[match_end:] if w]

    before_is_only_greeting = all(w in _WAKE_GREETING_TOKENS for w in before_norm)
    after_joined_norm = " ".join(after_norm)
    after_is_only_filler = (
        not after_norm
        or after_joined_norm in _WAKE_TRAILING_FILLERS
        or all(w in _WAKE_GREETING_TOKENS for w in after_norm)
    )

    # Pure wake-word call (e.g. "Creuza", "Oi Creuza", "Bom dia Creuza", "Creuza, por favor")
    if before_is_only_greeting and after_is_only_filler:
        return True, ""

    # Whenever there is a substantive command AFTER the wake word, use ONLY what comes after
    # (discards ambient chatter/noise captured before the user actually called the assistant!)
    if not after_is_only_filler:
        cmd = " ".join(after_raw).lstrip(" ,.:;!?-")
        return True, cmd

    # Command before the wake word (e.g. "Que horas são, Fernanda?")
    cmd = " ".join(before_raw).rstrip(" ,.:;!?-")
    return True, cmd


def contains_wake_word_fuzzy(transcript: str, assistant_name: str) -> bool:
    """
    Check if `transcript` contains the configured `assistant_name`, tolerating
    natural phonetic spelling variations (e.g. 'Creusa' / 'Creuza' / 'Cleuza').
    """
    has_wake, _ = extract_command_after_wake_word(transcript, assistant_name)
    return has_wake


def strip_wake_word(transcript: str, assistant_name: str) -> str:
    """Remove leading greeting + wake word (including close phonetic spellings like Creusa/Creuza)."""
    if not transcript:
        return ""
    has_wake, cmd = extract_command_after_wake_word(transcript, assistant_name)
    if has_wake:
        return cmd if cmd else transcript.strip()
    return transcript.strip()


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

            elif atype in ("pantry_set", "pantry_add", "pantry_consume"):
                iname = act.get("item_name") or act.get("title")
                if iname:
                    mode = atype.split("_", 1)[1]
                    upd = db.upsert_pantry_item(
                        user_id=user_id,
                        item_name=iname,
                        quantity=float(act.get("quantity") if act.get("quantity") is not None else 1.0),
                        unit=str(act.get("unit") or "un"),
                        category=act.get("category") or "Mercado",
                        mode=mode,
                    )
                    if upd:
                        executed.append({"type": atype, "panel": "pantry", "entity_id": upd.get("id"), "item": upd})

            elif atype == "delete_pantry_item" and act.get("id"):
                db.delete_pantry_item(int(act["id"]), user_id)
                executed.append({"type": atype, "panel": "pantry", "entity_id": int(act["id"])})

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
                        recurrence=act.get("recurrence") or "",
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

            elif atype == "delete_memory" and act.get("id"):
                db.delete_memory(int(act["id"]), user_id)
                executed.append({"type": atype, "panel": "memories", "entity_id": int(act["id"])})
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
    tts_ms = None
    if generate_tts:
        import time as _time
        _t_tts = _time.perf_counter()
        tts_wav_b64 = ls.synthesize_speech_locally(spoken_reply, cfg)
        tts_ms = int((_time.perf_counter() - _t_tts) * 1000)
        db.add_log(
            category="tts",
            level="success" if tts_wav_b64 else "warning",
            message=f"Voz sintetizada ({cfg.get('gender', 'Feminino')}, {cfg.get('age', 42)} anos, {cfg.get('accent', 'Neutro')})",
            details={
                "engine": "Kokoro-82M pt-BR (24 kHz)" if ls._KOKORO_MODEL is not None else "SAPI5 Fallback",
                "text_length": len(spoken_reply),
                "spoken_preview": spoken_reply[:160],
            },
            user_id=user_id,
            user_name=speaker_info.get("matched_user_name", ""),
            duration_ms=tts_ms,
        )

    db.add_log(
        category="comando",
        level="success",
        message=f"Comando processado: \"{final_user_text}\"",
        details={
            "raw_transcript": raw_transcript,
            "clean_command": final_user_text,
            "spoken_reply": spoken_reply,
            "target_panel": target_panel or "",
            "actions_executed": [a.get("type") for a in executed_actions],
            "speaker_confidence": speaker_info.get("confidence"),
        },
        user_id=user_id,
        user_name=speaker_info.get("matched_user_name", ""),
        duration_ms=tts_ms,
    )

    updated_workspace = db.get_user_workspace(user_id)

    return {
        "ignored_no_wake_word": False,
        "expect_followup": bool(parsed_result.get("expect_followup")),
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
