import sqlite3
import time

def init_db():
    conn = sqlite3.connect("tutor.db")
    c = conn.cursor()
    c.execute("""
        CREATE TABLE IF NOT EXISTS triggers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            keyword TEXT UNIQUE,
            answer TEXT,
            button_text TEXT DEFAULT '',
            button_url TEXT DEFAULT ''
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS context (
            user_id INTEGER PRIMARY KEY,
            last_trigger TEXT,
            ts REAL
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS spam (
            user_id INTEGER,
            chat_id INTEGER,
            ts REAL,
            PRIMARY KEY (user_id, chat_id)
        )
    """)
    conn.commit()
    conn.close()

def add_trigger(keyword, answer, button_text="", button_url=""):
    conn = sqlite3.connect("tutor.db")
    c = conn.cursor()
    c.execute("""
        INSERT OR REPLACE INTO triggers (keyword, answer, button_text, button_url)
        VALUES (?, ?, ?, ?)
    """, (keyword.lower(), answer, button_text, button_url))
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
    # убираем типичные окончания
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

def set_context(user_id: int, keyword: str):
    conn = sqlite3.connect("tutor.db")
    c = conn.cursor()
    c.execute("INSERT OR REPLACE INTO context (user_id, last_trigger, ts) VALUES (?, ?, ?)",
              (user_id, keyword, time.time()))
    conn.commit()
    conn.close()

def get_context(user_id: int, ttl: int = 30):
    conn = sqlite3.connect("tutor.db")
    c = conn.cursor()
    c.execute("SELECT last_trigger, ts FROM context WHERE user_id = ?", (user_id,))
    row = c.fetchone()
    conn.close()
    if row and time.time() - row[1] <= ttl:
        return row[0]
    return None

def is_spam(user_id: int, chat_id: int, cooldown: int = 15) -> bool:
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
