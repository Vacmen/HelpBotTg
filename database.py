import sqlite3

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

def find_trigger(text):
    conn = sqlite3.connect("tutor.db")
    c = conn.cursor()
    c.execute("SELECT keyword, answer, button_text, button_url FROM triggers")
    rows = c.fetchall()
    conn.close()
    text_lower = text.lower()
    for kw, ans, bt, bu in rows:
        if kw in text_lower:
            return {"answer": ans, "button_text": bt, "button_url": bu}
    return None
