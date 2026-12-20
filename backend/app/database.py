import json
import os
import re
import sqlite3
import unicodedata
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH = DATA_DIR / "creuza.db"

COMMON_USER_ID = "common"


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


@contextmanager
def get_conn():
    conn = sqlite3.connect(str(DB_PATH), timeout=20.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def row_to_dict(row: Optional[sqlite3.Row]) -> Optional[Dict[str, Any]]:
    if row is None:
        return None
    return dict(row)


def init_db() -> None:
    with get_conn() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS assistant_config (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                name TEXT NOT NULL DEFAULT 'Creuza',
                age INTEGER NOT NULL DEFAULT 42,
                accent TEXT NOT NULL DEFAULT 'Mineiro',
                gender TEXT NOT NULL DEFAULT 'Feminino',
                voice_name TEXT NOT NULL DEFAULT 'Aoede',
                speaker_threshold REAL NOT NULL DEFAULT 0.72,
                gemini_api_key TEXT NOT NULL DEFAULT '',
                is_configured INTEGER NOT NULL DEFAULT 0,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS users (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                department TEXT NOT NULL DEFAULT '',
                avatar_color TEXT NOT NULL DEFAULT '#14b8a6',
                is_common INTEGER NOT NULL DEFAULT 0,
                is_calibrated INTEGER NOT NULL DEFAULT 0,
                voice_profile_json TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS memories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                category TEXT NOT NULL DEFAULT 'geral',
                fact TEXT NOT NULL,
                importance INTEGER NOT NULL DEFAULT 3,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                speaker_confidence REAL,
                ui_action_json TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS alarms (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                time_str TEXT NOT NULL,
                label TEXT NOT NULL DEFAULT 'Despertador',
                ringtone TEXT NOT NULL DEFAULT 'aurora',
                days_json TEXT NOT NULL DEFAULT '[]',
                enabled INTEGER NOT NULL DEFAULT 1,
                last_triggered_date TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS reminders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                title TEXT NOT NULL,
                notes TEXT NOT NULL DEFAULT '',
                due_at TEXT NOT NULL DEFAULT '',
                priority TEXT NOT NULL DEFAULT 'media',
                completed INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS shopping_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                item_name TEXT NOT NULL,
                quantity TEXT NOT NULL DEFAULT '1 un',
                category TEXT NOT NULL DEFAULT 'Geral',
                checked INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS bills (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                title TEXT NOT NULL,
                amount REAL NOT NULL DEFAULT 0.0,
                due_date TEXT NOT NULL DEFAULT '',
                category TEXT NOT NULL DEFAULT 'Contas Fixas',
                recurrence TEXT NOT NULL DEFAULT '',
                paid INTEGER NOT NULL DEFAULT 0,
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS system_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                level TEXT NOT NULL DEFAULT 'info',
                category TEXT NOT NULL DEFAULT 'sistema',
                message TEXT NOT NULL,
                details_json TEXT NOT NULL DEFAULT '{}',
                user_id TEXT NOT NULL DEFAULT '',
                user_name TEXT NOT NULL DEFAULT '',
                duration_ms INTEGER,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS known_products (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                name TEXT NOT NULL,
                norm_name TEXT NOT NULL,
                default_quantity TEXT NOT NULL DEFAULT '1 un',
                category TEXT NOT NULL DEFAULT 'Mercado',
                nfce_aliases_json TEXT NOT NULL DEFAULT '[]',
                purchase_count INTEGER NOT NULL DEFAULT 1,
                last_purchased_at TEXT NOT NULL,
                created_at TEXT NOT NULL,
                UNIQUE(user_id, norm_name)
            );

            CREATE TABLE IF NOT EXISTS pantry_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                item_name TEXT NOT NULL,
                norm_name TEXT NOT NULL UNIQUE,
                quantity REAL NOT NULL DEFAULT 1.0,
                unit TEXT NOT NULL DEFAULT 'un',
                min_quantity REAL NOT NULL DEFAULT 1.0,
                category TEXT NOT NULL DEFAULT 'Mercado',
                created_by_name TEXT NOT NULL DEFAULT '',
                updated_by_name TEXT NOT NULL DEFAULT '',
                updated_at TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_memories_user ON memories(user_id);
            CREATE INDEX IF NOT EXISTS idx_messages_user ON messages(user_id);
            CREATE INDEX IF NOT EXISTS idx_alarms_user ON alarms(user_id);
            CREATE INDEX IF NOT EXISTS idx_reminders_user ON reminders(user_id);
            CREATE INDEX IF NOT EXISTS idx_shopping_user ON shopping_items(user_id);
            CREATE INDEX IF NOT EXISTS idx_bills_user ON bills(user_id);
            CREATE INDEX IF NOT EXISTS idx_logs_created ON system_logs(created_at DESC);
            CREATE INDEX IF NOT EXISTS idx_logs_category ON system_logs(category);
            CREATE INDEX IF NOT EXISTS idx_known_products_user ON known_products(user_id);
            """
        )

        # Safe migration for existing databases: ensure bills.recurrence and attribution columns exist
        bill_cols = {r[1] for r in conn.execute("PRAGMA table_info(bills)").fetchall()}
        if "recurrence" not in bill_cols:
            conn.execute("ALTER TABLE bills ADD COLUMN recurrence TEXT NOT NULL DEFAULT ''")

        for tbl in ("alarms", "reminders", "shopping_items", "bills", "memories", "messages"):
            t_cols = {r[1] for r in conn.execute(f"PRAGMA table_info({tbl})").fetchall()}
            if "created_by_name" not in t_cols:
                conn.execute(f"ALTER TABLE {tbl} ADD COLUMN created_by_name TEXT NOT NULL DEFAULT ''")
            if tbl != "messages" and "updated_by_name" not in t_cols:
                conn.execute(f"ALTER TABLE {tbl} ADD COLUMN updated_by_name TEXT NOT NULL DEFAULT ''")

        cfg_cols = {r[1] for r in conn.execute("PRAGMA table_info(assistant_config)").fetchall()}
        if "home_layout_json" not in cfg_cols:
            conn.execute("ALTER TABLE assistant_config ADD COLUMN home_layout_json TEXT NOT NULL DEFAULT ''")

        # Ensure singleton assistant_config
        cfg = conn.execute("SELECT id FROM assistant_config WHERE id = 1").fetchone()
        if not cfg:
            env_key = os.environ.get("GEMINI_API_KEY", "").strip()
            conn.execute(
                """
                INSERT INTO assistant_config
                (id, name, age, accent, gender, voice_name, speaker_threshold, gemini_api_key, is_configured, updated_at)
                VALUES (1, 'Creuza', 42, 'Mineiro', 'Feminino', 'Aoede', 0.72, ?, 0, ?)
                """,
                (env_key, now_iso()),
            )

        # Ensure Common User profile always exists
        common = conn.execute("SELECT id FROM users WHERE id = ?", (COMMON_USER_ID,)).fetchone()
        if not common:
            conn.execute(
                """
                INSERT INTO users (id, name, department, avatar_color, is_common, is_calibrated, voice_profile_json, created_at)
                VALUES (?, 'Usuário Comum', 'Acesso Geral (Sem Sintonia Vocal)', '#64748b', 1, 0, '{}', ?)
                """,
                (COMMON_USER_ID, now_iso()),
            )


DEFAULT_HOME_LAYOUT: Dict[str, Any] = {
    "prefs": {
        "weather_city": "São Paulo",
        "clock_24h": True,
        "show_seconds": True,
    },
    "widgets": [
        {"id": "clock", "label": "Relógio & Data", "visible": True, "wide": False},
        {"id": "weather", "label": "Clima Agora", "visible": True, "wide": False},
        {"id": "kpis", "label": "Resumo da Casa", "visible": True, "wide": True},
        {"id": "pantry_alerts", "label": "Despensa (Acabando)", "visible": True, "wide": False},
        {"id": "reminders", "label": "Próximos Lembretes", "visible": True, "wide": False},
        {"id": "shopping", "label": "Lista de Compras", "visible": True, "wide": False},
        {"id": "bills", "label": "Contas a Pagar", "visible": True, "wide": False},
        {"id": "automation", "label": "Automação", "visible": True, "wide": False},
        {"id": "alarms", "label": "Despertadores", "visible": False, "wide": False},
        {"id": "memories", "label": "Memória da Casa", "visible": True, "wide": True},
    ],
}


def get_home_layout() -> Dict[str, Any]:
    with get_conn() as conn:
        row = conn.execute("SELECT home_layout_json FROM assistant_config WHERE id = 1").fetchone()
        raw = row["home_layout_json"] if row else ""
    if raw:
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict) and isinstance(parsed.get("widgets"), list):
                # Ensure any newly added default widgets are appended if missing
                existing_ids = {w.get("id") for w in parsed["widgets"] if isinstance(w, dict)}
                merged_widgets = list(parsed["widgets"])
                for dw in DEFAULT_HOME_LAYOUT["widgets"]:
                    if dw["id"] not in existing_ids:
                        merged_widgets.append(dict(dw))
                merged_prefs = {**DEFAULT_HOME_LAYOUT["prefs"], **(parsed.get("prefs") or {})}
                return {"prefs": merged_prefs, "widgets": merged_widgets}
        except Exception:
            pass
    return json.loads(json.dumps(DEFAULT_HOME_LAYOUT))


def update_home_layout(layout: Dict[str, Any]) -> Dict[str, Any]:
    clean = {
        "prefs": {**DEFAULT_HOME_LAYOUT["prefs"], **(layout.get("prefs") or {})},
        "widgets": layout.get("widgets") or DEFAULT_HOME_LAYOUT["widgets"],
    }
    with get_conn() as conn:
        conn.execute(
            "UPDATE assistant_config SET home_layout_json = ?, updated_at = ? WHERE id = 1",
            (json.dumps(clean, ensure_ascii=False), now_iso()),
        )
    return get_home_layout()


def select_gemini_voice(gender: str, age: int) -> str:
    g = (gender or "Feminino").strip().lower()
    if g.startswith("masc"):
        if age < 28:
            return "Puck"
        elif age < 52:
            return "Orus"
        return "Charon"
    elif g.startswith("neut"):
        return "Zephyr"
    else:
        if age < 26:
            return "Leda"
        elif age < 50:
            return "Aoede"
        return "Kore"


def get_assistant_config(include_secret: bool = False) -> Dict[str, Any]:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM assistant_config WHERE id = 1").fetchone()
        data = row_to_dict(row) or {}
        raw_key = data.get("gemini_api_key", "") or os.environ.get("GEMINI_API_KEY", "")
        data["has_api_key"] = bool(raw_key.strip())
        if not include_secret:
            if raw_key:
                masked = raw_key[:4] + "..." + raw_key[-4:] if len(raw_key) > 10 else "********"
                data["gemini_api_key_masked"] = masked
            else:
                data["gemini_api_key_masked"] = ""
            data.pop("gemini_api_key", None)
        else:
            data["gemini_api_key"] = raw_key.strip()
        return data


def update_assistant_config(payload: Dict[str, Any]) -> Dict[str, Any]:
    current = get_assistant_config(include_secret=True)
    name = (payload.get("name") or current.get("name") or "Creuza").strip()
    age = int(payload.get("age") if payload.get("age") is not None else current.get("age", 42))
    age = max(14, min(95, age))
    accent = (payload.get("accent") or current.get("accent") or "Mineiro").strip()
    gender = (payload.get("gender") or current.get("gender") or "Feminino").strip()
    voice_name = payload.get("voice_name") or select_gemini_voice(gender, age)
    threshold = float(
        payload.get("speaker_threshold")
        if payload.get("speaker_threshold") is not None
        else current.get("speaker_threshold", 0.72)
    )
    threshold = max(0.50, min(0.95, threshold))

    api_key = current.get("gemini_api_key", "")
    if "gemini_api_key" in payload and payload["gemini_api_key"] is not None:
        candidate = str(payload["gemini_api_key"]).strip()
        # Allow clearing explicitly with "__CLEAR__" or setting a new real key
        if candidate == "__CLEAR__":
            api_key = ""
        elif candidate != "":
            api_key = candidate

    is_configured = int(
        payload.get("is_configured")
        if payload.get("is_configured") is not None
        else 1
    )

    with get_conn() as conn:
        conn.execute(
            """
            UPDATE assistant_config
            SET name = ?, age = ?, accent = ?, gender = ?, voice_name = ?,
                speaker_threshold = ?, gemini_api_key = ?, is_configured = ?, updated_at = ?
            WHERE id = 1
            """,
            (name, age, accent, gender, voice_name, threshold, api_key, is_configured, now_iso()),
        )
    return get_assistant_config(include_secret=False)


# -------------------- USERS & VOICE PROFILES --------------------

AVATAR_PALETTE = [
    "#06b6d4",
    "#8b5cf6",
    "#10b981",
    "#f59e0b",
    "#ec4899",
    "#3b82f6",
    "#f97316",
    "#14b8a6",
]


def _serialize_user(row: sqlite3.Row, include_vectors: bool = False) -> Dict[str, Any]:
    d = dict(row)
    try:
        vp = json.loads(d.pop("voice_profile_json", "{}") or "{}")
    except Exception:
        vp = {}
    if include_vectors:
        d["voice_profile"] = vp
    else:
        # Expose biometric summary metrics without sending heavy raw matrices
        d["voice_summary"] = vp.get("metrics", {}) if vp else {}
        d["calibration_samples"] = vp.get("sample_count", 0) if vp else 0
        d["calibrated_at"] = vp.get("calibrated_at", "") if vp else ""
    d["is_common"] = bool(d.get("is_common"))
    d["is_calibrated"] = bool(d.get("is_calibrated"))
    return d


def list_users(include_vectors: bool = False) -> List[Dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM users ORDER BY is_common ASC, is_calibrated DESC, name COLLATE NOCASE ASC"
        ).fetchall()
        return [_serialize_user(r, include_vectors=include_vectors) for r in rows]


def get_user(user_id: str, include_vectors: bool = False) -> Optional[Dict[str, Any]]:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        if not row:
            return None
        return _serialize_user(row, include_vectors=include_vectors)


def create_user(name: str, department: str = "", avatar_color: str = "") -> Dict[str, Any]:
    uid = str(uuid.uuid4())[:8]
    existing = list_users(include_vectors=False)
    color = avatar_color or AVATAR_PALETTE[len(existing) % len(AVATAR_PALETTE)]
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO users (id, name, department, avatar_color, is_common, is_calibrated, voice_profile_json, created_at)
            VALUES (?, ?, ?, ?, 0, 0, '{}', ?)
            """,
            (uid, name.strip(), department.strip(), color, now_iso()),
        )
    return get_user(uid) or {}


def save_user_voice_profile(user_id: str, profile_data: Dict[str, Any]) -> Dict[str, Any]:
    if user_id == COMMON_USER_ID:
        raise ValueError("O Usuário Comum não possui calibração biométrica individual.")
    with get_conn() as conn:
        conn.execute(
            """
            UPDATE users
            SET is_calibrated = 1, voice_profile_json = ?
            WHERE id = ?
            """,
            (json.dumps(profile_data), user_id),
        )
    return get_user(user_id) or {}


def reset_user_voice_profile(user_id: str) -> Dict[str, Any]:
    with get_conn() as conn:
        conn.execute(
            "UPDATE users SET is_calibrated = 0, voice_profile_json = '{}' WHERE id = ? AND is_common = 0",
            (user_id,),
        )
    return get_user(user_id) or {}


def delete_user(user_id: str) -> bool:
    if user_id == COMMON_USER_ID:
        return False
    with get_conn() as conn:
        cur = conn.execute("DELETE FROM users WHERE id = ? AND is_common = 0", (user_id,))
        return cur.rowcount > 0


def _resolve_actor_name(conn: sqlite3.Connection, user_id: str) -> str:
    row = conn.execute("SELECT name FROM users WHERE id = ?", (user_id,)).fetchone()
    if row and row["name"]:
        return str(row["name"])
    return "Usuário Comum"


# -------------------- MEMORIES & MESSAGES (SHARED HOUSE) --------------------

def list_memories(user_id: str) -> List[Dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM memories ORDER BY importance DESC, id DESC"
        ).fetchall()
        return [dict(r) for r in rows]


def add_memory(user_id: str, fact: str, category: str = "pessoal", importance: int = 3) -> Dict[str, Any]:
    clean_fact = fact.strip()
    if not clean_fact:
        return {}
    with get_conn() as conn:
        actor = _resolve_actor_name(conn, user_id)
        existing = conn.execute(
            "SELECT * FROM memories WHERE lower(fact) = lower(?)",
            (clean_fact,),
        ).fetchone()
        if existing:
            return dict(existing)
        cur = conn.execute(
            """
            INSERT INTO memories (user_id, category, fact, importance, created_by_name, updated_by_name, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (COMMON_USER_ID, category, clean_fact, max(1, min(5, int(importance))), actor, actor, now_iso()),
        )
        row = conn.execute("SELECT * FROM memories WHERE id = ?", (cur.lastrowid,)).fetchone()
        return dict(row) if row else {}


def delete_memory(memory_id: int, user_id: Optional[str] = None) -> bool:
    with get_conn() as conn:
        cur = conn.execute("DELETE FROM memories WHERE id = ?", (memory_id,))
        return cur.rowcount > 0


def list_messages(user_id: str, limit: int = 40) -> List[Dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT * FROM (
                SELECT * FROM messages ORDER BY id DESC LIMIT ?
            ) sub ORDER BY id ASC
            """,
            (limit,),
        ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            try:
                d["ui_action"] = json.loads(d.pop("ui_action_json", "{}") or "{}")
            except Exception:
                d["ui_action"] = {}
            out.append(d)
        return out


def add_message(
    user_id: str,
    role: str,
    content: str,
    speaker_confidence: Optional[float] = None,
    ui_action: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    with get_conn() as conn:
        actor = _resolve_actor_name(conn, user_id) if role == "user" else "Assistente"
        cur = conn.execute(
            """
            INSERT INTO messages (user_id, role, content, speaker_confidence, ui_action_json, created_by_name, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                COMMON_USER_ID,
                role,
                content,
                speaker_confidence,
                json.dumps(ui_action or {}),
                actor,
                now_iso(),
            ),
        )
        row = conn.execute("SELECT * FROM messages WHERE id = ?", (cur.lastrowid,)).fetchone()
        d = dict(row)
        d["ui_action"] = json.loads(d.pop("ui_action_json", "{}") or "{}")
        return d


# -------------------- SHARED HOUSE ENTITIES --------------------

def get_user_workspace(user_id: str) -> Dict[str, Any]:
    """Return shared household workspace while keeping `user` set to the active identified speaker."""
    user = get_user(user_id) or get_user(COMMON_USER_ID)
    return {
        "user": user,
        "shared_home": True,
        "alarms": list_alarms(COMMON_USER_ID),
        "reminders": list_reminders(COMMON_USER_ID),
        "shopping": list_shopping(COMMON_USER_ID),
        "known_products": list_known_products(COMMON_USER_ID),
        "pantry": list_pantry(COMMON_USER_ID),
        "bills": list_bills(COMMON_USER_ID),
        "memories": list_memories(COMMON_USER_ID),
        "messages": list_messages(COMMON_USER_ID, limit=40),
    }


# Alarms (Shared House + Author Attribution)
def list_alarms(user_id: str) -> List[Dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM alarms ORDER BY time_str ASC, id DESC"
        ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            try:
                d["days"] = json.loads(d.pop("days_json", "[]") or "[]")
            except Exception:
                d["days"] = []
            d["enabled"] = bool(d["enabled"])
            out.append(d)
        return out


def create_alarm(
    user_id: str,
    time_str: str,
    label: str = "Despertador",
    ringtone: str = "aurora",
    days: Optional[List[str]] = None,
) -> Dict[str, Any]:
    with get_conn() as conn:
        actor = _resolve_actor_name(conn, user_id)
        cur = conn.execute(
            """
            INSERT INTO alarms (user_id, time_str, label, ringtone, days_json, enabled, created_by_name, updated_by_name, created_at)
            VALUES (?, ?, ?, ?, ?, 1, ?, ?, ?)
            """,
            (COMMON_USER_ID, time_str.strip(), label.strip() or "Despertador", ringtone.strip() or "aurora", json.dumps(days or []), actor, actor, now_iso()),
        )
        row = conn.execute("SELECT * FROM alarms WHERE id = ?", (cur.lastrowid,)).fetchone()
        d = dict(row)
        d["days"] = json.loads(d.pop("days_json", "[]") or "[]")
        d["enabled"] = bool(d["enabled"])
        return d


def update_alarm(alarm_id: int, user_id: str, payload: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM alarms WHERE id = ?", (alarm_id,)).fetchone()
        if not row:
            return None
        cur_data = dict(row)
        actor = _resolve_actor_name(conn, user_id)
        time_str = payload.get("time_str", cur_data["time_str"])
        label = payload.get("label", cur_data["label"])
        ringtone = payload.get("ringtone", cur_data["ringtone"])
        days_json = json.dumps(payload["days"]) if "days" in payload else cur_data["days_json"]
        enabled = int(bool(payload["enabled"])) if "enabled" in payload else cur_data["enabled"]
        last_trig = payload.get("last_triggered_date", cur_data["last_triggered_date"])
        conn.execute(
            """
            UPDATE alarms
            SET time_str = ?, label = ?, ringtone = ?, days_json = ?, enabled = ?, last_triggered_date = ?, updated_by_name = ?
            WHERE id = ?
            """,
            (time_str, label, ringtone, days_json, enabled, last_trig, actor, alarm_id),
        )
        updated = conn.execute("SELECT * FROM alarms WHERE id = ?", (alarm_id,)).fetchone()
        d = dict(updated)
        d["days"] = json.loads(d.pop("days_json", "[]") or "[]")
        d["enabled"] = bool(d["enabled"])
        return d


def delete_alarm(alarm_id: int, user_id: str) -> bool:
    with get_conn() as conn:
        cur = conn.execute("DELETE FROM alarms WHERE id = ?", (alarm_id,))
        return cur.rowcount > 0


# Reminders (Shared House + Author Attribution)
def list_reminders(user_id: str) -> List[Dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM reminders ORDER BY completed ASC, id DESC"
        ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["completed"] = bool(d["completed"])
            out.append(d)
        return out


def create_reminder(
    user_id: str,
    title: str,
    due_at: str = "",
    priority: str = "media",
    notes: str = "",
) -> Dict[str, Any]:
    with get_conn() as conn:
        actor = _resolve_actor_name(conn, user_id)
        cur = conn.execute(
            """
            INSERT INTO reminders (user_id, title, notes, due_at, priority, completed, created_by_name, updated_by_name, created_at)
            VALUES (?, ?, ?, ?, ?, 0, ?, ?, ?)
            """,
            (COMMON_USER_ID, title.strip(), notes.strip(), due_at.strip(), priority.strip() or "media", actor, actor, now_iso()),
        )
        row = conn.execute("SELECT * FROM reminders WHERE id = ?", (cur.lastrowid,)).fetchone()
        d = dict(row)
        d["completed"] = bool(d["completed"])
        return d


def update_reminder(reminder_id: int, user_id: str, payload: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM reminders WHERE id = ?", (reminder_id,)).fetchone()
        if not row:
            return None
        cur_data = dict(row)
        actor = _resolve_actor_name(conn, user_id)
        conn.execute(
            """
            UPDATE reminders
            SET title = ?, notes = ?, due_at = ?, priority = ?, completed = ?, updated_by_name = ?
            WHERE id = ?
            """,
            (
                payload.get("title", cur_data["title"]),
                payload.get("notes", cur_data["notes"]),
                payload.get("due_at", cur_data["due_at"]),
                payload.get("priority", cur_data["priority"]),
                int(bool(payload["completed"])) if "completed" in payload else cur_data["completed"],
                actor,
                reminder_id,
            ),
        )
        updated = conn.execute("SELECT * FROM reminders WHERE id = ?", (reminder_id,)).fetchone()
        d = dict(updated)
        d["completed"] = bool(d["completed"])
        return d


def delete_reminder(reminder_id: int, user_id: str) -> bool:
    with get_conn() as conn:
        cur = conn.execute("DELETE FROM reminders WHERE id = ?", (reminder_id,))
        return cur.rowcount > 0


# Shopping List (Shared House + Author Attribution)
def list_shopping(user_id: str) -> List[Dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM shopping_items ORDER BY checked ASC, id DESC"
        ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["checked"] = bool(d["checked"])
            out.append(d)
        return out


def create_shopping_item(
    user_id: str,
    item_name: str,
    quantity: str = "1 un",
    category: str = "Mercado",
) -> Dict[str, Any]:
    with get_conn() as conn:
        actor = _resolve_actor_name(conn, user_id)
        cur = conn.execute(
            """
            INSERT INTO shopping_items (user_id, item_name, quantity, category, checked, created_by_name, updated_by_name, created_at)
            VALUES (?, ?, ?, ?, 0, ?, ?, ?)
            """,
            (COMMON_USER_ID, item_name.strip(), quantity.strip() or "1 un", category.strip() or "Mercado", actor, actor, now_iso()),
        )
        row = conn.execute("SELECT * FROM shopping_items WHERE id = ?", (cur.lastrowid,)).fetchone()
        d = dict(row)
        d["checked"] = bool(d["checked"])
        return d


def update_shopping_item(item_id: int, user_id: str, payload: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM shopping_items WHERE id = ?", (item_id,)).fetchone()
        if not row:
            return None
        cur_data = dict(row)
        actor = _resolve_actor_name(conn, user_id)
        new_checked = int(bool(payload["checked"])) if "checked" in payload else cur_data["checked"]
        new_name = payload.get("item_name", cur_data["item_name"])
        new_qty = payload.get("quantity", cur_data["quantity"])
        new_cat = payload.get("category", cur_data["category"])
        conn.execute(
            """
            UPDATE shopping_items
            SET item_name = ?, quantity = ?, category = ?, checked = ?, updated_by_name = ?
            WHERE id = ?
            """,
            (
                new_name,
                new_qty,
                new_cat,
                new_checked,
                actor,
                item_id,
            ),
        )
        updated = conn.execute("SELECT * FROM shopping_items WHERE id = ?", (item_id,)).fetchone()
        d = dict(updated)
        d["checked"] = bool(d["checked"])

    # Whenever an item is marked as purchased, save it into known_products catalog
    if "checked" in payload and bool(payload["checked"]) and not bool(cur_data["checked"]):
        upsert_known_product(
            user_id=COMMON_USER_ID,
            name=new_name,
            quantity=new_qty,
            category=new_cat,
            increment=True,
        )
        qty_num, qty_unit = _parse_qty_and_unit(new_qty)
        upsert_pantry_item(
            user_id=user_id,
            item_name=new_name,
            quantity=qty_num,
            unit=qty_unit,
            category=new_cat,
            mode="add",
        )
    return d


def delete_shopping_item(item_id: int, user_id: str) -> bool:
    with get_conn() as conn:
        cur = conn.execute("DELETE FROM shopping_items WHERE id = ?", (item_id,))
        return cur.rowcount > 0


# Known Products Catalog (Shared House)
def _norm_product_key(name: str) -> str:
    nfd = "".join(
        c for c in unicodedata.normalize("NFD", (name or "").lower()) if unicodedata.category(c) != "Mn"
    )
    nfd = re.sub(r"[^\w\s]", " ", nfd)
    return re.sub(r"\s+", " ", nfd).strip()


def list_known_products(user_id: str) -> List[Dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM known_products ORDER BY purchase_count DESC, last_purchased_at DESC, id DESC"
        ).fetchall()
        out: List[Dict[str, Any]] = []
        for r in rows:
            d = dict(r)
            try:
                d["nfce_aliases"] = json.loads(d.pop("nfce_aliases_json", "[]") or "[]")
            except Exception:
                d["nfce_aliases"] = []
            out.append(d)
        return out


def upsert_known_product(
    user_id: str,
    name: str,
    quantity: str = "1 un",
    category: str = "Mercado",
    nfce_alias: str = "",
    increment: bool = True,
) -> Optional[Dict[str, Any]]:
    clean_name = (name or "").strip()
    norm_key = _norm_product_key(clean_name)
    if not clean_name or len(norm_key) < 2:
        return None
    ts = now_iso()
    alias_clean = (nfce_alias or "").strip()

    with get_conn() as conn:
        existing = conn.execute(
            "SELECT * FROM known_products WHERE norm_name = ? ORDER BY id ASC LIMIT 1",
            (norm_key,),
        ).fetchone()

        if existing:
            ex = dict(existing)
            try:
                aliases = json.loads(ex.get("nfce_aliases_json", "[]") or "[]")
            except Exception:
                aliases = []
            if alias_clean and alias_clean not in aliases:
                aliases.append(alias_clean)
            new_count = int(ex.get("purchase_count", 1)) + (1 if increment else 0)
            conn.execute(
                """
                UPDATE known_products
                SET default_quantity = ?, category = ?, nfce_aliases_json = ?, purchase_count = ?, last_purchased_at = ?
                WHERE id = ?
                """,
                (
                    quantity.strip() or ex.get("default_quantity", "1 un"),
                    category.strip() or ex.get("category", "Mercado"),
                    json.dumps(aliases, ensure_ascii=False),
                    new_count,
                    ts,
                    ex["id"],
                ),
            )
            row = conn.execute("SELECT * FROM known_products WHERE id = ?", (ex["id"],)).fetchone()
        else:
            aliases = [alias_clean] if alias_clean else []
            cur = conn.execute(
                """
                INSERT INTO known_products
                (user_id, name, norm_name, default_quantity, category, nfce_aliases_json, purchase_count, last_purchased_at, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    COMMON_USER_ID,
                    clean_name[0].upper() + clean_name[1:],
                    norm_key,
                    quantity.strip() or "1 un",
                    category.strip() or "Mercado",
                    json.dumps(aliases, ensure_ascii=False),
                    1,
                    ts,
                    ts,
                ),
            )
            row = conn.execute("SELECT * FROM known_products WHERE id = ?", (cur.lastrowid,)).fetchone()

    d = dict(row)
    try:
        d["nfce_aliases"] = json.loads(d.pop("nfce_aliases_json", "[]") or "[]")
    except Exception:
        d["nfce_aliases"] = []
    return d


def delete_known_product(product_id: int, user_id: str) -> bool:
    with get_conn() as conn:
        cur = conn.execute("DELETE FROM known_products WHERE id = ?", (product_id,))
        return cur.rowcount > 0


# Pantry / Despensa (Shared House + Author Attribution)
def _parse_qty_and_unit(raw_qty: str) -> tuple[float, str]:
    s = (raw_qty or "1 un").strip()
    m = re.match(r"^(\d+(?:[.,]\d+)?)\s*(.*)$", s)
    if m:
        val = float(m.group(1).replace(",", "."))
        unit = (m.group(2) or "un").strip() or "un"
        return val, unit
    return 1.0, "un"


def list_pantry(user_id: str = COMMON_USER_ID) -> List[Dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT * FROM pantry_items
            ORDER BY (quantity <= min_quantity) DESC, quantity ASC, item_name ASC
            """
        ).fetchall()
        return [dict(r) for r in rows]


def upsert_pantry_item(
    user_id: str,
    item_name: str,
    quantity: float = 1.0,
    unit: str = "un",
    category: str = "Mercado",
    min_quantity: Optional[float] = None,
    mode: str = "set",
) -> Optional[Dict[str, Any]]:
    """
    Create or update a pantry item in the shared house:
      - mode='set': sets stock to `quantity`
      - mode='add': adds `quantity` to current stock
      - mode='consume': subtracts `quantity` from current stock (clamped >= 0)
    """
    clean_name = (item_name or "").strip()
    norm_key = _norm_product_key(clean_name)
    if not clean_name or len(norm_key) < 2:
        return None
    ts = now_iso()
    qty_val = max(0.0, float(quantity if quantity is not None else 1.0))
    unit_clean = (unit or "un").strip() or "un"

    with get_conn() as conn:
        actor = _resolve_actor_name(conn, user_id)
        existing = conn.execute(
            "SELECT * FROM pantry_items WHERE norm_name = ?",
            (norm_key,),
        ).fetchone()

        if existing:
            ex = dict(existing)
            cur_qty = float(ex.get("quantity") or 0.0)
            if mode == "add":
                new_qty = round(cur_qty + qty_val, 2)
            elif mode == "consume":
                new_qty = round(max(0.0, cur_qty - qty_val), 2)
            else:
                new_qty = round(qty_val, 2)
            new_min = float(min_quantity) if min_quantity is not None else float(ex.get("min_quantity") or 1.0)
            conn.execute(
                """
                UPDATE pantry_items
                SET quantity = ?, unit = ?, min_quantity = ?, category = ?, updated_by_name = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    new_qty,
                    unit_clean if unit_clean != "un" or not ex.get("unit") else ex["unit"],
                    new_min,
                    category.strip() or ex.get("category", "Mercado"),
                    actor,
                    ts,
                    ex["id"],
                ),
            )
            row = conn.execute("SELECT * FROM pantry_items WHERE id = ?", (ex["id"],)).fetchone()
        else:
            init_qty = 0.0 if mode == "consume" else round(qty_val, 2)
            init_min = float(min_quantity) if min_quantity is not None else 1.0
            cur = conn.execute(
                """
                INSERT INTO pantry_items
                (user_id, item_name, norm_name, quantity, unit, min_quantity, category, created_by_name, updated_by_name, updated_at, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    COMMON_USER_ID,
                    clean_name[0].upper() + clean_name[1:],
                    norm_key,
                    init_qty,
                    unit_clean,
                    init_min,
                    category.strip() or "Mercado",
                    actor,
                    actor,
                    ts,
                    ts,
                ),
            )
            row = conn.execute("SELECT * FROM pantry_items WHERE id = ?", (cur.lastrowid,)).fetchone()
        return dict(row) if row else None


def update_pantry_item(item_id: int, user_id: str, payload: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM pantry_items WHERE id = ?", (item_id,)).fetchone()
        if not row:
            return None
        cur_data = dict(row)
        actor = _resolve_actor_name(conn, user_id)
        new_name = payload.get("item_name", cur_data["item_name"])
        new_norm = _norm_product_key(new_name) or cur_data["norm_name"]
        new_qty = max(0.0, float(payload["quantity"])) if "quantity" in payload else float(cur_data["quantity"])
        new_min = max(0.0, float(payload["min_quantity"])) if "min_quantity" in payload else float(cur_data["min_quantity"])
        conn.execute(
            """
            UPDATE pantry_items
            SET item_name = ?, norm_name = ?, quantity = ?, unit = ?, min_quantity = ?, category = ?, updated_by_name = ?, updated_at = ?
            WHERE id = ?
            """,
            (
                new_name,
                new_norm,
                round(new_qty, 2),
                payload.get("unit", cur_data["unit"]),
                round(new_min, 2),
                payload.get("category", cur_data["category"]),
                actor,
                now_iso(),
                item_id,
            ),
        )
        updated = conn.execute("SELECT * FROM pantry_items WHERE id = ?", (item_id,)).fetchone()
        return dict(updated) if updated else None


def delete_pantry_item(item_id: int, user_id: str = COMMON_USER_ID) -> bool:
    with get_conn() as conn:
        cur = conn.execute("DELETE FROM pantry_items WHERE id = ?", (item_id,))
        return cur.rowcount > 0


# Bills (Shared House + Author Attribution)
def list_bills(user_id: str) -> List[Dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM bills ORDER BY paid ASC, due_date ASC, id DESC"
        ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["paid"] = bool(d["paid"])
            out.append(d)
        return out


def create_bill(
    user_id: str,
    title: str,
    amount: float,
    due_date: str = "",
    category: str = "Contas Fixas",
    paid: bool = False,
    notes: str = "",
    recurrence: str = "",
) -> Dict[str, Any]:
    with get_conn() as conn:
        actor = _resolve_actor_name(conn, user_id)
        cur = conn.execute(
            """
            INSERT INTO bills (user_id, title, amount, due_date, category, recurrence, paid, notes, created_by_name, updated_by_name, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                COMMON_USER_ID,
                title.strip(),
                float(amount or 0.0),
                due_date.strip(),
                category.strip() or "Contas Fixas",
                (recurrence or "").strip().lower(),
                int(bool(paid)),
                notes.strip(),
                actor,
                actor,
                now_iso(),
            ),
        )
        row = conn.execute("SELECT * FROM bills WHERE id = ?", (cur.lastrowid,)).fetchone()
        d = dict(row)
        d["paid"] = bool(d["paid"])
        return d


def update_bill(bill_id: int, user_id: str, payload: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM bills WHERE id = ?", (bill_id,)).fetchone()
        if not row:
            return None
        cur_data = dict(row)
        actor = _resolve_actor_name(conn, user_id)
        conn.execute(
            """
            UPDATE bills
            SET title = ?, amount = ?, due_date = ?, category = ?, recurrence = ?, paid = ?, notes = ?, updated_by_name = ?
            WHERE id = ?
            """,
            (
                payload.get("title", cur_data["title"]),
                float(payload["amount"]) if "amount" in payload else cur_data["amount"],
                payload.get("due_date", cur_data["due_date"]),
                payload.get("category", cur_data["category"]),
                str(payload.get("recurrence", cur_data.get("recurrence", "")) or "").strip().lower(),
                int(bool(payload["paid"])) if "paid" in payload else cur_data["paid"],
                payload.get("notes", cur_data["notes"]),
                actor,
                bill_id,
            ),
        )
        updated = conn.execute("SELECT * FROM bills WHERE id = ?", (bill_id,)).fetchone()
        d = dict(updated)
        d["paid"] = bool(d["paid"])
        return d


def delete_bill(bill_id: int, user_id: str) -> bool:
    with get_conn() as conn:
        cur = conn.execute("DELETE FROM bills WHERE id = ?", (bill_id,))
        return cur.rowcount > 0


# -------------------- SYSTEM & PIPELINE LOGS --------------------

MAX_LOG_ROWS = 1000


def add_log(
    category: str,
    message: str,
    level: str = "info",
    details: Optional[Dict[str, Any]] = None,
    user_id: str = "",
    user_name: str = "",
    duration_ms: Optional[int] = None,
) -> Dict[str, Any]:
    """Persist a structured event log entry and prune oldest entries past MAX_LOG_ROWS."""
    lvl = (level or "info").strip().lower()
    if lvl not in {"info", "success", "warning", "error"}:
        lvl = "info"
    cat = (category or "sistema").strip().lower()
    ts = now_iso()
    det_json = json.dumps(details or {}, ensure_ascii=False, default=str)

    try:
        with get_conn() as conn:
            cur = conn.execute(
                """
                INSERT INTO system_logs (level, category, message, details_json, user_id, user_name, duration_ms, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    lvl,
                    cat,
                    (message or "").strip(),
                    det_json,
                    user_id or "",
                    user_name or "",
                    int(duration_ms) if duration_ms is not None else None,
                    ts,
                ),
            )
            log_id = cur.lastrowid
            # Keep log table bounded cleanly
            conn.execute(
                """
                DELETE FROM system_logs
                WHERE id NOT IN (
                    SELECT id FROM system_logs ORDER BY id DESC LIMIT ?
                )
                """,
                (MAX_LOG_ROWS,),
            )
            return {
                "id": log_id,
                "level": lvl,
                "category": cat,
                "message": (message or "").strip(),
                "details": details or {},
                "user_id": user_id or "",
                "user_name": user_name or "",
                "duration_ms": int(duration_ms) if duration_ms is not None else None,
                "created_at": ts,
            }
    except Exception:
        return {}


def list_logs(
    limit: int = 200,
    category: str = "",
    level: str = "",
    search: str = "",
) -> List[Dict[str, Any]]:
    limit = max(1, min(500, int(limit or 200)))
    clauses: List[str] = []
    params: List[Any] = []

    if category and category != "all":
        clauses.append("category = ?")
        params.append(category.strip().lower())
    if level and level != "all":
        clauses.append("level = ?")
        params.append(level.strip().lower())
    if search and search.strip():
        q = f"%{search.strip()}%"
        clauses.append("(message LIKE ? OR user_name LIKE ? OR details_json LIKE ? OR category LIKE ?)")
        params.extend([q, q, q, q])

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    sql = f"SELECT * FROM system_logs {where_sql} ORDER BY id DESC LIMIT ?"
    params.append(limit)

    with get_conn() as conn:
        rows = conn.execute(sql, tuple(params)).fetchall()

    out: List[Dict[str, Any]] = []
    for r in rows:
        d = dict(r)
        try:
            d["details"] = json.loads(d.pop("details_json", "{}") or "{}")
        except Exception:
            d["details"] = {}
        out.append(d)
    return out


def get_log_stats() -> Dict[str, Any]:
    with get_conn() as conn:
        total = conn.execute("SELECT COUNT(*) FROM system_logs").fetchone()[0]
        cat_rows = conn.execute("SELECT category, COUNT(*) AS cnt FROM system_logs GROUP BY category").fetchall()
        lvl_rows = conn.execute("SELECT level, COUNT(*) AS cnt FROM system_logs GROUP BY level").fetchall()
    return {
        "total": int(total),
        "by_category": {r["category"]: int(r["cnt"]) for r in cat_rows},
        "by_level": {r["level"]: int(r["cnt"]) for r in lvl_rows},
    }


def clear_logs() -> int:
    with get_conn() as conn:
        cur = conn.execute("DELETE FROM system_logs")
        return cur.rowcount
