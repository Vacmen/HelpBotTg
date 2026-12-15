import sqlite3
import time

def init_db():
    conn = sqlite3.connect("tutor.db")
    c = conn.cursor()
    c.execute("""CREATE TABLE IF NOT EXISTS triggers (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        keyword TEXT UNIQUE,
        answer TEXT,
        button_text TEXT DEFAULT '',
        button_url TEXT DEFAULT ''
    )""")
    c.execute("""CREATE TABLE IF NOT EXISTS context (
        user_id INTEGER PRIMARY KEY,
        last_trigger TEXT,
        ts REAL
    )""")
    c.execute("""CREATE TABLE IF NOT EXISTS spam (
        user_id INTEGER,
        chat_id INTEGER,
        ts REAL,
        PRIMARY KEY (user_id, chat_id)
    )""")
    c.execute("""CREATE TABLE IF NOT EXISTS users (
        user_id INTEGER,
        chat_id INTEGER,
        username TEXT,
        first_name TEXT,
        messages INTEGER DEFAULT 0,
        last_seen REAL,
        PRIMARY KEY (user_id, chat_id)
    )""")
    c.execute("""CREATE TABLE IF NOT EXISTS roles (
        user_id INTEGER,
        chat_id INTEGER,
        role TEXT,
        until REAL,
        PRIMARY KEY (user_id, chat_id)
    )""")
    c.execute("""CREATE TABLE IF NOT EXISTS warns (
        user_id INTEGER,
        chat_id INTEGER,
        count INTEGER DEFAULT 0,
        PRIMARY KEY (user_id, chat_id)
    )""")
    c.execute("""CREATE TABLE IF NOT EXISTS msg_log (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        chat_id INTEGER,
        ts REAL
    )""")
    c.execute("""CREATE TABLE IF NOT EXISTS punishments (
        user_id INTEGER,
        chat_id INTEGER,
        first_name TEXT,
        type TEXT,
        until REAL,
        PRIMARY KEY (user_id, chat_id, type)
    )""")
    conn.commit()
    conn.close()

# --- триггеры ---
def add_trigger(keyword, answer, button_text="", button_url=""):
    conn = sqlite3.connect("tutor.db")
    c = conn.cursor()
    c.execute("INSERT OR REPLACE INTO triggers (keyword, answer, button_text, button_url) VALUES (?, ?, ?, ?)",
              (keyword.lower(), answer, button_text, button_url))
    conn.commit()
    conn.close()

def del_trigger(keyword):
    conn = sqlite3.connect("tutor.db")
    c = conn.cursor()
    c.execute("DELETE FROM triggers WHERE keyword = ?", (keyword.lower(),))
    conn.commit()
    conn.close()

def normalize(text: str) -> str:
    text = text.lower()
    for suf in ["иал", "тор", "ы", "а", "у", "е", "и", "ом", "ам", "ами"]:
        text = text.replace(suf, "")
    return text

def find_trigger(text: str):
    conn = sqlite3.connect("tutor.db")
    c = conn.cursor()
    c.execute("SELECT keyword, answer, button_text, button_url FROM triggers")
    rows = c.fetchall()
    conn.close()
    t_norm = normalize(text)
    for kw, ans, bt, bu in rows:
        if normalize(kw) in t_norm or kw in text.lower():
            return {"keyword": kw, "answer": ans, "button_text": bt, "button_url": bu}
    return None

# --- контекст / антиспам ---
def set_context(user_id, keyword):
    conn = sqlite3.connect("tutor.db")
    c = conn.cursor()
    c.execute("INSERT OR REPLACE INTO context (user_id, last_trigger, ts) VALUES (?, ?, ?)",
              (user_id, keyword, time.time()))
    conn.commit()
    conn.close()

def get_context(user_id, ttl=30):
    conn = sqlite3.connect("tutor.db")
    c = conn.cursor()
    c.execute("SELECT last_trigger, ts FROM context WHERE user_id = ?", (user_id,))
    row = c.fetchone()
    conn.close()
    if row and time.time() - row[1] <= ttl:
        return row[0]
    return None

def is_spam(user_id, chat_id, cooldown=15) -> bool:
    conn = sqlite3.connect("tutor.db")
    c = conn.cursor()
    c.execute("SELECT ts FROM spam WHERE user_id = ? AND chat_id = ?", (user_id, chat_id))
    row = c.fetchone()
    if row and time.time() - row[0] < cooldown:
        conn.close()
        return True
    c.execute("INSERT OR REPLACE INTO spam (user_id, chat_id, ts) VALUES (?, ?, ?)",
              (user_id, chat_id, time.time()))
    conn.commit()
    conn.close()
    return False

# --- статистика ---
def log_message(user_id, chat_id, username, first_name):
    conn = sqlite3.connect("tutor.db")
    c = conn.cursor()
    c.execute("SELECT messages FROM users WHERE user_id = ? AND chat_id = ?", (user_id, chat_id))
    row = c.fetchone()
    if row:
        c.execute("UPDATE users SET messages = messages + 1, last_seen = ?, username = ?, first_name = ? WHERE user_id = ? AND chat_id = ?",
                  (time.time(), username, first_name, user_id, chat_id))
    else:
        c.execute("INSERT INTO users (user_id, chat_id, username, first_name, messages, last_seen) VALUES (?, ?, ?, ?, 1, ?)",
                  (user_id, chat_id, username, first_name, time.time()))
    c.execute("INSERT INTO msg_log (user_id, chat_id, ts) VALUES (?, ?, ?)",
              (user_id, chat_id, time.time()))
    conn.commit()
    conn.close()

def get_top_period(chat_id, seconds):
    conn = sqlite3.connect("tutor.db")
    c = conn.cursor()
    since = time.time() - seconds
    c.execute("""
        SELECT m.user_id, u.first_name, u.username, COUNT(*) as cnt
        FROM msg_log m
        LEFT JOIN users u ON u.user_id = m.user_id AND u.chat_id = m.chat_id
        WHERE m.chat_id = ? AND m.ts >= ?
        GROUP BY m.user_id
        ORDER BY cnt DESC
        LIMIT 10
    """, (chat_id, since))
    rows = c.fetchall()
    conn.close()
    return rows

def get_info(user_id, chat_id):
    conn = sqlite3.connect("tutor.db")
    c = conn.cursor()
    c.execute("SELECT username, first_name, messages, last_seen FROM users WHERE user_id = ? AND chat_id = ?",
              (user_id, chat_id))
    row = c.fetchone()
    conn.close()
    return row

# --- роли ---
def set_role(user_id, chat_id, role, days):
    until = time.time() + days * 86400
    conn = sqlite3.connect("tutor.db")
    c = conn.cursor()
    c.execute("INSERT OR REPLACE INTO roles (user_id, chat_id, role, until) VALUES (?, ?, ?, ?)",
              (user_id, chat_id, role, until))
    conn.commit()
    conn.close()

def get_role(user_id, chat_id):
    conn = sqlite3.connect("tutor.db")
    c = conn.cursor()
    c.execute("SELECT role, until FROM roles WHERE user_id = ? AND chat_id = ?", (user_id, chat_id))
    row = c.fetchone()
    conn.close()
    if row and (row[1] is None or row[1] > time.time()):
        return row[0]
    return None

def get_all_roles(chat_id):
    conn = sqlite3.connect("tutor.db")
    c = conn.cursor()
    c.execute("SELECT user_id, role, until FROM roles WHERE chat_id = ?", (chat_id,))
    rows = c.fetchall()
    conn.close()
    now = time.time()
    return [(u, r, u2) for u, r, u2 in rows if u2 is None or u2 > now]

# --- варны ---
def get_warns(user_id, chat_id):
    conn = sqlite3.connect("tutor.db")
    c = conn.cursor()
    c.execute("SELECT count FROM warns WHERE user_id = ? AND chat_id = ?", (user_id, chat_id))
    row = c.fetchone()
    conn.close()
    return row[0] if row else 0

def add_warn(user_id, chat_id):
    conn = sqlite3.connect("tutor.db")
    c = conn.cursor()
    cnt = get_warns(user_id, chat_id) + 1
    c.execute("INSERT OR REPLACE INTO warns (user_id, chat_id, count) VALUES (?, ?, ?)",
              (user_id, chat_id, cnt))
    conn.commit()
    conn.close()
    return cnt

def reset_warns(user_id, chat_id):
    conn = sqlite3.connect("tutor.db")
    c = conn.cursor()
    c.execute("DELETE FROM warns WHERE user_id = ? AND chat_id = ?", (user_id, chat_id))
    conn.commit()
    conn.close()

# --- наказания ---
def add_punishment(user_id, chat_id, first_name, ptype, until_ts):
    conn = sqlite3.connect("tutor.db")
    c = conn.cursor()
    c.execute("INSERT OR REPLACE INTO punishments (user_id, chat_id, first_name, type, until) VALUES (?, ?, ?, ?, ?)",
              (user_id, chat_id, first_name, ptype, until_ts))
    conn.commit()
    conn.close()

def get_expired_punishments():
    conn = sqlite3.connect("tutor.db")
    c = conn.cursor()
    now = time.time()
    c.execute("SELECT user_id, chat_id, first_name, type FROM punishments WHERE until <= ?", (now,))
    rows = c.fetchall()
    c.execute("DELETE FROM punishments WHERE until <= ?", (now,))
    conn.commit()
    conn.close()
    return rows
