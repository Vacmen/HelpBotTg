import asyncio
import threading
import os
from flask import Flask
from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command
from aiogram.types import Message, InlineKeyboardMarkup, InlineKeyboardButton

from config import BOT_TOKEN, MAIN_ADMIN_ID
from database import (
    init_db, add_trigger, del_trigger, find_trigger,
    set_context, get_context, is_spam
)

ANSWER_DELETE_SECONDS = 60
USER_MSG_DELETE_SECONDS = 60

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()
app = Flask(__name__)

@app.route('/')
def index():
    return "TutorBot alive"

def run_flask():
    from waitress import serve
    port = int(os.environ.get('PORT', 8080))
    serve(app, host='0.0.0.0', port=port)

# --- ЛС: УПРАВЛЕНИЕ ---
@dp.message(Command("start"), F.chat.type == "private")
async def start_private(message: Message):
    if message.from_user.id != MAIN_ADMIN_ID:
        await message.answer("⛔ Нет доступа.")
        return
    await message.answer(
        "Бот-автоответчик.\n"
        "`/add слово | ответ | текст_кнопки | ссылка`\n"
        "`/del слово`"
    )

@dp.message(Command("add"), F.chat.type == "private")
async def add_cmd(message: Message):
    if message.from_user.id != MAIN_ADMIN_ID: return
    try:
        payload = message.text.split(" ", 1)[1]
        parts = [x.strip() for x in payload.split("|")]
        kw = parts[0]
        ans = parts[1]
        btn_text = parts[2] if len(parts) > 2 else ""
        btn_url = parts[3] if len(parts) > 3 else ""
        add_trigger(kw, ans, btn_text, btn_url)
        await message.answer(f"✅ `{kw}` добавлен")
    except Exception:
        await message.answer("Формат: `/add слово | ответ | кнопка | ссылка`")

@dp.message(Command("del"), F.chat.type == "private")
async def del_cmd(message: Message):
    if message.from_user.id != MAIN_ADMIN_ID: return
    try:
        kw = message.text.split(" ", 1)[1].strip()
        del_trigger(kw)
        await message.answer(f"🗑 `{kw}` удалён")
    except Exception:
        await message.answer("Формат: `/del слово`")

# --- УТИЛИТЫ ---
async def delete_later(msg: Message, seconds: int):
    await asyncio.sleep(seconds)
    try:
        await msg.delete()
    except Exception:
        pass

# --- ОСНОВНОЙ ОТВЕТ В ЧАТЕ ---
@dp.message(F.chat.type.in_({"group", "supergroup"}))
async def auto_answer(message: Message):
    if not message.text or message.from_user.is_bot:
        return

    # 1) Проверка на спам
    if is_spam(message.from_user.id, message.chat.id, cooldown=15):
        warn = await message.reply("⛔ Не спамь триггерами, дай боту отдохнуть 15 секунд.")
        asyncio.create_task(delete_later(warn, 15))
        asyncio.create_task(delete_later(message, USER_MSG_DELETE_SECONDS))
        return

    # 2) Поиск триггера
    data = find_trigger(message.text)
    if not data:
        # 3) Контекст (если человек продолжает диалог)
        ctx = get_context(message.from_user.id, ttl=30)
        if ctx:
            data = find_trigger(ctx + " " + message.text)
        if not data:
            return

    # 4) Формируем кнопку
    kb = None
    if data["button_text"] and data["button_url"]:
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text=data["button_text"], url=data["button_url"])]
        ])

    # 5) Отвечаем
    try:
        sent = await message.reply(data["answer"], reply_markup=kb)
        set_context(message.from_user.id, data["keyword"])
        asyncio.create_task(delete_later(sent, ANSWER_DELETE_SECONDS))
        asyncio.create_task(delete_later(message, USER_MSG_DELETE_SECONDS))
    except Exception:
        pass

# --- ЗАПУСК ---
if __name__ == '__main__':
    init_db()
    threading.Thread(target=run_flask, daemon=True).start()
    print("TutorBot запущен...")
    asyncio.run(dp.start_polling(bot))
