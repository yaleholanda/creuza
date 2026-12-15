import json
import os
import sqlite3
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
                paid INTEGER NOT NULL DEFAULT 0,
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_memories_user ON memories(user_id);
            CREATE INDEX IF NOT EXISTS idx_messages_user ON messages(user_id);
            CREATE INDEX IF NOT EXISTS idx_alarms_user ON alarms(user_id);
            CREATE INDEX IF NOT EXISTS idx_reminders_user ON reminders(user_id);
            CREATE INDEX IF NOT EXISTS idx_shopping_user ON shopping_items(user_id);
            CREATE INDEX IF NOT EXISTS idx_bills_user ON bills(user_id);
            """
        )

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


# -------------------- MEMORIES & MESSAGES --------------------

def list_memories(user_id: str) -> List[Dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM memories WHERE user_id = ? ORDER BY importance DESC, id DESC",
            (user_id,),
        ).fetchall()
        return [dict(r) for r in rows]


def add_memory(user_id: str, fact: str, category: str = "pessoal", importance: int = 3) -> Dict[str, Any]:
    clean_fact = fact.strip()
    if not clean_fact:
        return {}
    with get_conn() as conn:
        # Prevent exact duplicate memory for same user
        existing = conn.execute(
            "SELECT * FROM memories WHERE user_id = ? AND lower(fact) = lower(?)",
            (user_id, clean_fact),
        ).fetchone()
        if existing:
            return dict(existing)
        cur = conn.execute(
            """
            INSERT INTO memories (user_id, category, fact, importance, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (user_id, category, clean_fact, max(1, min(5, int(importance))), now_iso()),
        )
        row = conn.execute("SELECT * FROM memories WHERE id = ?", (cur.lastrowid,)).fetchone()
        return dict(row) if row else {}


def delete_memory(memory_id: int, user_id: Optional[str] = None) -> bool:
    with get_conn() as conn:
        if user_id:
            cur = conn.execute("DELETE FROM memories WHERE id = ? AND user_id = ?", (memory_id, user_id))
        else:
            cur = conn.execute("DELETE FROM memories WHERE id = ?", (memory_id,))
        return cur.rowcount > 0


def list_messages(user_id: str, limit: int = 40) -> List[Dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT * FROM (
                SELECT * FROM messages WHERE user_id = ? ORDER BY id DESC LIMIT ?
            ) sub ORDER BY id ASC
            """,
            (user_id, limit),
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
        cur = conn.execute(
            """
            INSERT INTO messages (user_id, role, content, speaker_confidence, ui_action_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                user_id,
                role,
                content,
                speaker_confidence,
                json.dumps(ui_action or {}),
                now_iso(),
            ),
        )
        row = conn.execute("SELECT * FROM messages WHERE id = ?", (cur.lastrowid,)).fetchone()
        d = dict(row)
        d["ui_action"] = json.loads(d.pop("ui_action_json", "{}") or "{}")
        return d


# -------------------- PERSONAL ASSISTANT ENTITIES --------------------

def get_user_workspace(user_id: str) -> Dict[str, Any]:
    """Return full isolated personal workspace for a user."""
    user = get_user(user_id) or get_user(COMMON_USER_ID)
    uid = user["id"]
    return {
        "user": user,
        "alarms": list_alarms(uid),
        "reminders": list_reminders(uid),
        "shopping": list_shopping(uid),
        "bills": list_bills(uid),
        "memories": list_memories(uid),
        "messages": list_messages(uid, limit=35),
    }


# Alarms
def list_alarms(user_id: str) -> List[Dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM alarms WHERE user_id = ? ORDER BY time_str ASC, id DESC",
            (user_id,),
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
        cur = conn.execute(
            """
            INSERT INTO alarms (user_id, time_str, label, ringtone, days_json, enabled, created_at)
            VALUES (?, ?, ?, ?, ?, 1, ?)
            """,
            (user_id, time_str.strip(), label.strip() or "Despertador", ringtone.strip() or "aurora", json.dumps(days or []), now_iso()),
        )
        row = conn.execute("SELECT * FROM alarms WHERE id = ?", (cur.lastrowid,)).fetchone()
        d = dict(row)
        d["days"] = json.loads(d.pop("days_json", "[]") or "[]")
        d["enabled"] = bool(d["enabled"])
        return d


def update_alarm(alarm_id: int, user_id: str, payload: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM alarms WHERE id = ? AND user_id = ?", (alarm_id, user_id)).fetchone()
        if not row:
            return None
        cur_data = dict(row)
        time_str = payload.get("time_str", cur_data["time_str"])
        label = payload.get("label", cur_data["label"])
        ringtone = payload.get("ringtone", cur_data["ringtone"])
        days_json = json.dumps(payload["days"]) if "days" in payload else cur_data["days_json"]
        enabled = int(bool(payload["enabled"])) if "enabled" in payload else cur_data["enabled"]
        last_trig = payload.get("last_triggered_date", cur_data["last_triggered_date"])
        conn.execute(
            """
            UPDATE alarms
            SET time_str = ?, label = ?, ringtone = ?, days_json = ?, enabled = ?, last_triggered_date = ?
            WHERE id = ? AND user_id = ?
            """,
            (time_str, label, ringtone, days_json, enabled, last_trig, alarm_id, user_id),
        )
        updated = conn.execute("SELECT * FROM alarms WHERE id = ?", (alarm_id,)).fetchone()
        d = dict(updated)
        d["days"] = json.loads(d.pop("days_json", "[]") or "[]")
        d["enabled"] = bool(d["enabled"])
        return d


def delete_alarm(alarm_id: int, user_id: str) -> bool:
    with get_conn() as conn:
        cur = conn.execute("DELETE FROM alarms WHERE id = ? AND user_id = ?", (alarm_id, user_id))
        return cur.rowcount > 0


# Reminders
def list_reminders(user_id: str) -> List[Dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM reminders WHERE user_id = ? ORDER BY completed ASC, id DESC",
            (user_id,),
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
        cur = conn.execute(
            """
            INSERT INTO reminders (user_id, title, notes, due_at, priority, completed, created_at)
            VALUES (?, ?, ?, ?, ?, 0, ?)
            """,
            (user_id, title.strip(), notes.strip(), due_at.strip(), priority.strip() or "media", now_iso()),
        )
        row = conn.execute("SELECT * FROM reminders WHERE id = ?", (cur.lastrowid,)).fetchone()
        d = dict(row)
        d["completed"] = bool(d["completed"])
        return d


def update_reminder(reminder_id: int, user_id: str, payload: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM reminders WHERE id = ? AND user_id = ?", (reminder_id, user_id)).fetchone()
        if not row:
            return None
        cur_data = dict(row)
        conn.execute(
            """
            UPDATE reminders
            SET title = ?, notes = ?, due_at = ?, priority = ?, completed = ?
            WHERE id = ? AND user_id = ?
            """,
            (
                payload.get("title", cur_data["title"]),
                payload.get("notes", cur_data["notes"]),
                payload.get("due_at", cur_data["due_at"]),
                payload.get("priority", cur_data["priority"]),
                int(bool(payload["completed"])) if "completed" in payload else cur_data["completed"],
                reminder_id,
                user_id,
            ),
        )
        updated = conn.execute("SELECT * FROM reminders WHERE id = ?", (reminder_id,)).fetchone()
        d = dict(updated)
        d["completed"] = bool(d["completed"])
        return d


def delete_reminder(reminder_id: int, user_id: str) -> bool:
    with get_conn() as conn:
        cur = conn.execute("DELETE FROM reminders WHERE id = ? AND user_id = ?", (reminder_id, user_id))
        return cur.rowcount > 0


# Shopping List
def list_shopping(user_id: str) -> List[Dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM shopping_items WHERE user_id = ? ORDER BY checked ASC, id DESC",
            (user_id,),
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
        cur = conn.execute(
            """
            INSERT INTO shopping_items (user_id, item_name, quantity, category, checked, created_at)
            VALUES (?, ?, ?, ?, 0, ?)
            """,
            (user_id, item_name.strip(), quantity.strip() or "1 un", category.strip() or "Mercado", now_iso()),
        )
        row = conn.execute("SELECT * FROM shopping_items WHERE id = ?", (cur.lastrowid,)).fetchone()
        d = dict(row)
        d["checked"] = bool(d["checked"])
        return d


def update_shopping_item(item_id: int, user_id: str, payload: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM shopping_items WHERE id = ? AND user_id = ?", (item_id, user_id)).fetchone()
        if not row:
            return None
        cur_data = dict(row)
        conn.execute(
            """
            UPDATE shopping_items
            SET item_name = ?, quantity = ?, category = ?, checked = ?
            WHERE id = ? AND user_id = ?
            """,
            (
                payload.get("item_name", cur_data["item_name"]),
                payload.get("quantity", cur_data["quantity"]),
                payload.get("category", cur_data["category"]),
                int(bool(payload["checked"])) if "checked" in payload else cur_data["checked"],
                item_id,
                user_id,
            ),
        )
        updated = conn.execute("SELECT * FROM shopping_items WHERE id = ?", (item_id,)).fetchone()
        d = dict(updated)
        d["checked"] = bool(d["checked"])
        return d


def delete_shopping_item(item_id: int, user_id: str) -> bool:
    with get_conn() as conn:
        cur = conn.execute("DELETE FROM shopping_items WHERE id = ? AND user_id = ?", (item_id, user_id))
        return cur.rowcount > 0


# Bills
def list_bills(user_id: str) -> List[Dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM bills WHERE user_id = ? ORDER BY paid ASC, due_date ASC, id DESC",
            (user_id,),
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
) -> Dict[str, Any]:
    with get_conn() as conn:
        cur = conn.execute(
            """
            INSERT INTO bills (user_id, title, amount, due_date, category, paid, notes, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                user_id,
                title.strip(),
                float(amount or 0.0),
                due_date.strip(),
                category.strip() or "Contas Fixas",
                int(bool(paid)),
                notes.strip(),
                now_iso(),
            ),
        )
        row = conn.execute("SELECT * FROM bills WHERE id = ?", (cur.lastrowid,)).fetchone()
        d = dict(row)
        d["paid"] = bool(d["paid"])
        return d


def update_bill(bill_id: int, user_id: str, payload: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM bills WHERE id = ? AND user_id = ?", (bill_id, user_id)).fetchone()
        if not row:
            return None
        cur_data = dict(row)
        conn.execute(
            """
            UPDATE bills
            SET title = ?, amount = ?, due_date = ?, category = ?, paid = ?, notes = ?
            WHERE id = ? AND user_id = ?
            """,
            (
                payload.get("title", cur_data["title"]),
                float(payload["amount"]) if "amount" in payload else cur_data["amount"],
                payload.get("due_date", cur_data["due_date"]),
                payload.get("category", cur_data["category"]),
                int(bool(payload["paid"])) if "paid" in payload else cur_data["paid"],
                payload.get("notes", cur_data["notes"]),
                bill_id,
                user_id,
            ),
        )
        updated = conn.execute("SELECT * FROM bills WHERE id = ?", (bill_id,)).fetchone()
        d = dict(updated)
        d["paid"] = bool(d["paid"])
        return d


def delete_bill(bill_id: int, user_id: str) -> bool:
    with get_conn() as conn:
        cur = conn.execute("DELETE FROM bills WHERE id = ? AND user_id = ?", (bill_id, user_id))
        return cur.rowcount > 0
