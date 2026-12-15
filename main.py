import asyncio
import threading
import os
import re
import time
from datetime import datetime, timedelta
from flask import Flask
from aiogram import Bot, Dispatcher, F, types
from aiogram.filters import Command
from aiogram.types import (
    Message, InlineKeyboardMarkup, InlineKeyboardButton,
    ChatPermissions
)

from config import BOT_TOKEN, MAIN_ADMIN_ID
from database import (
    init_db, add_trigger, del_trigger, find_trigger,
    set_context, get_context, is_spam,
    log_message, get_top_period, get_info,
    set_role, get_role, get_all_roles,
    get_warns, add_warn, reset_warns,
    add_punishment, get_expired_punishments
)

ANSWER_DELETE_SECONDS = 30
USER_MSG_DELETE_SECONDS = 30

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()
app = Flask(__name__)

@app.route('/')
def index():
    return "CoreHelp alive"

def run_flask():
    from waitress import serve
    port = int(os.environ.get('PORT', 8080))
    serve(app, host='0.0.0.0', port=port)

# --- утилиты ---
async def delete_later(msg: Message, seconds: int):
    await asyncio.sleep(seconds)
    try:
        await msg.delete()
    except Exception:
        pass

def parse_duration(text: str):
    m = re.search(r"(\d+)\s*([мчд])", text.lower())
    if not m:
        return None
    val, unit = int(m.group(1)), m.group(2)
    return val * 60 if unit == 'м' else val * 3600 if unit == 'ч' else val * 86400

def build_top(chat_id, seconds):
    rows = get_top_period(chat_id, seconds)
    if not rows:
        text = "Пока нет данных."
    else:
        lines = [f"{i+1}. {r[1] or r[2] or '—'} — {r[3]}" for i, r in enumerate(rows)]
        titles = {86400: "за день", 7*86400: "за неделю", 30*86400: "за месяц"}
        title = titles.get(seconds, "")
        text = f"🏆 Топ {title}:\n" + "\n".join(lines)
    kb = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="📆 День", callback_data="top_day"),
        InlineKeyboardButton(text="🗓 Неделя", callback_data="top_week"),
        InlineKeyboardButton(text="📅 Месяц", callback_data="top_month"),
    ]])
    return text, kb

# --- фоновый чекер наказаний ---
async def punishment_checker():
    while True:
        try:
            expired = get_expired_punishments()
            for user_id, chat_id, first_name, ptype in expired:
                try:
                    if ptype == "mute":
                        await bot.restrict_chat_member(
                            chat_id, user_id,
                            permissions=ChatPermissions(
                                can_send_messages=True,
                                can_send_media_messages=True,
                                can_send_other_messages=True,
                                can_add_web_page_previews=True
                            )
                        )
                        await bot.send_message(chat_id, f"🔊 {first_name}, мут снят. Больше не нарушай!")
                    elif ptype == "ban":
                        await bot.unban_chat_member(chat_id, user_id)
                        await bot.send_message(chat_id, f"🔨 {first_name}, бан истёк. Больше не нарушай!")
                except Exception as e:
                    print(f"UNPUNISH FAILED: {e}")
        except Exception as e:
            print(f"CHECKER ERROR: {e}")
        await asyncio.sleep(60)

# --- ЛС управление ---
@dp.message(Command("start"), F.chat.type == "private")
async def start_private(message: Message):
    if message.from_user.id != MAIN_ADMIN_ID:
        await message.answer("⛔ Нет доступа.")
        return
    await message.answer("CoreHelp.\n/add слово | ответ | кнопка | ссылка\n/del слово")

@dp.message(Command("add"), F.chat.type == "private")
async def add_cmd(message: Message):
    if message.from_user.id != MAIN_ADMIN_ID:
        return
    try:
        payload = message.text.split(" ", 1)[1]
        parts = [x.strip() for x in payload.split("|")]
        add_trigger(parts[0], parts[1],
                    parts[2] if len(parts) > 2 else "",
                    parts[3] if len(parts) > 3 else "")
        await message.answer(f"✅ {parts[0]} добавлен")
    except Exception:
        await message.answer("Формат: /add слово | ответ | кнопка | ссылка")

@dp.message(Command("del"), F.chat.type == "private")
async def del_cmd(message: Message):
    if message.from_user.id != MAIN_ADMIN_ID:
        return
    try:
        kw = message.text.split(" ", 1)[1].strip()
        del_trigger(kw)
        await message.answer(f"🗑 {kw} удалён")
    except Exception:
        await message.answer("Формат: /del слово")

# --- приветствие ---
@dp.message(F.new_chat_members)
async def welcome(message: Message):
    for user in message.new_chat_members:
        if user.is_bot:
            continue
        await message.answer(
            f"👋 Привет, {user.first_name}! Добро пожаловать.",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
                InlineKeyboardButton(text="📖 Правила", callback_data="show_rules")
            ]])
        )

# --- ЕДИНЫЙ ОБРАБОТЧИК ЧАТА ---
@dp.message(F.chat.type.in_({"group", "supergroup"}), F.text)
async def main_handler(message: Message):
    if message.from_user.is_bot:
        return

    log_message(message.from_user.id, message.chat.id,
                message.from_user.username or "", message.from_user.first_name or "")

    text = message.text.strip()
    lower = text.lower()

    # Топ
    if lower == "топ":
        t, kb = build_top(message.chat.id, 86400)
        sent = await message.answer(t, reply_markup=kb)
        asyncio.create_task(delete_later(sent, ANSWER_DELETE_SECONDS))
        return

    # Админы
    if lower == "админы":
        try:
            admins = await message.chat.get_administrators()
            lines = []
            for admin in admins:
                u = admin.user
                status = admin.status
                role_label = {"creator": "👑 Создатель", "administrator": "🛡 Админ"}.get(status, "❓")
                title = f" — {admin.custom_title}" if getattr(admin, "custom_title", None) else ""
                uname = f"@{u.username}" if u.username else "—"
                lines.append(f"{role_label}: {u.first_name} ({uname}){title}")
            if not lines:
                await message.answer("Админов нет.")
            else:
                await message.answer("👑 Админы чата:\n" + "\n".join(lines))
        except Exception as e:
            await message.answer(f"❌ Ошибка: {e}")
        return

    # Инфо реплаем
    if lower == "инфо" and message.reply_to_message:
        user = message.reply_to_message.from_user
        info = get_info(user.id, message.chat.id)
        role = get_role(user.id, message.chat.id)
        warns = get_warns(user.id, message.chat.id)
        if not info:
            await message.answer("Юзер не найден в базе.")
            return
        username, first_name, messages, last_seen = info
        last = datetime.fromtimestamp(last_seen).strftime("%d.%m.%Y %H:%M") if last_seen else "—"
        await message.answer(
            f"👤 {first_name} (@{username or '—'})\n"
            f"Роль (бот): {role or 'нет'}\n"
            f"Варнов: {warns}\n"
            f"Сообщений: {messages}\n"
            f"Последний раз: {last}"
        )
        return

    # Модерация по реплаю
    if message.reply_to_message:
        target = message.reply_to_message.from_user

        # МУТ
        if lower.startswith("мут"):
            m = re.match(r"мут\s+(\d+\s*[мчд])\s*(.*)", lower)
            if not m:
                await message.reply("Формат: мут 15м причина")
                return
            secs = parse_duration(m.group(1))
            reason = m.group(2) or "не указана"
            until = datetime.now() + timedelta(seconds=secs)
            try:
                await message.chat.restrict(target.id,
                    permissions=ChatPermissions(can_send_messages=False),
                    until_date=until)
                add_punishment(target.id, message.chat.id, target.first_name, "mute", until.timestamp())
                await message.reply(f"🔇 {target.first_name} замучен на {m.group(1)}. Причина: {reason}")
            except Exception:
                await message.reply("❌ Не могу замутить.")
            return

        # РАЗМУТ
        if lower.startswith("размут") or lower.startswith("анмут"):
            try:
                await message.chat.restrict(
                    target.id,
                    permissions=ChatPermissions(
                        can_send_messages=True,
                        can_send_media_messages=True,
                        can_send_other_messages=True,
                        can_add_web_page_previews=True
                    )
                )
                await message.reply(f"🔊 {target.first_name} размучен.")
            except Exception:
                await message.reply("❌ Не могу снять мут.")
            return

        # БАН
        if lower.startswith("бан"):
            m = re.match(r"бан\s+(\d+\s*[мчд])?\s*(.*)", lower)
            secs = parse_duration(m.group(1)) if m and m.group(1) else 0
            reason = (m.group(2) if m else "") or "не указана"
            try:
                if secs:
                    until = datetime.now() + timedelta(seconds=secs)
                    await message.chat.ban(target.id, until_date=until)
                    add_punishment(target.id, message.chat.id, target.first_name, "ban", until.timestamp())
                    await message.reply(f"🔨 {target.first_name} забанен на {m.group(1)}. Причина: {reason}")
                else:
                    await message.chat.ban(target.id)
                    await message.reply(f"🔨 {target.first_name} забанен навсегда. Причина: {reason}")
            except Exception:
                await message.reply("❌ Не могу забанить.")
            return

        # ВАРН
        if lower.startswith("варн"):
            m = re.match(r"варн\s*(.*)", lower)
            reason = m.group(1) or "не указана"
            cnt = add_warn(target.id, message.chat.id)
            await message.reply(f"⚠️ {target.first_name} получил варн {cnt}/3. Причина: {reason}")
            if cnt >= 3:
                try:
                    await message.chat.ban(target.id)
                    await message.reply(f"🔨 {target.first_name} забанен за 3 варна.")
                    reset_warns(target.id, message.chat.id)
                except Exception:
                    pass
            return

        # РОЛЬ
        if lower.startswith("роль"):
            if message.from_user.id != MAIN_ADMIN_ID:
                await message.reply("⛔ Только главный админ может выдавать роли.")
                return
            m = re.match(r"роль\s+(\w+)\s*(\d+\s*[мчд])?", lower)
            if not m:
                await message.reply("Формат: роль мод 7д")
                return
            role = m.group(1)
            secs = parse_duration(m.group(2)) if m.group(2) else 30 * 86400
            set_role(target.id, message.chat.id, role, secs / 86400)
            await message.reply(f"✅ {target.first_name} получил роль {role} на {m.group(2) or '30д'}.")
            return

    # Репорт
    if message.reply_to_message and lower.startswith("репорт"):
        reason = text[len("репорт"):].strip() or "не указана"
        target = message.reply_to_message.from_user
        link = message.reply_to_message.link
        await bot.send_message(
            MAIN_ADMIN_ID,
            f"⚠️ Репорт\nОт: {message.from_user.first_name}\nНа: {target.first_name}\nПричина: {reason}\n{link}"
        )
        await message.reply("✅ Репорт отправлен админу.")
        return

    # Триггеры
    if is_spam(message.from_user.id, message.chat.id, cooldown=15):
        warn = await message.reply("⛔ Не спамь триггерами, дай боту отдохнуть 15 секунд.")
        asyncio.create_task(delete_later(warn, 15))
        asyncio.create_task(delete_later(message, USER_MSG_DELETE_SECONDS))
        return

    data = find_trigger(message.text)
    if not data:
        ctx = get_context(message.from_user.id, ttl=30)
        if ctx:
            data = find_trigger(ctx + " " + message.text)
        if not data:
            return

    kb = None
    if data["button_text"] and data["button_url"]:
        kb = InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text=data["button_text"], url=data["button_url"])
        ]])

    sent = await message.reply(data["answer"], reply_markup=kb)
    set_context(message.from_user.id, data["keyword"])
    asyncio.create_task(delete_later(sent, ANSWER_DELETE_SECONDS))
    asyncio.create_task(delete_later(message, USER_MSG_DELETE_SECONDS))

# --- callback ---
@dp.callback_query(F.data.startswith("top_"))
async def top_callback(callback: types.CallbackQuery):
    period = {"top_day": 86400, "top_week": 7 * 86400, "top_month": 30 * 86400}.get(callback.data, 86400)
    text, kb = build_top(callback.message.chat.id, period)
    await callback.message.edit_text(text, reply_markup=kb)
    await callback.answer()

@dp.callback_query(F.data == "show_rules")
async def show_rules(callback):
    await callback.answer("Правила: читай закреп.", show_alert=True)

# --- запуск ---
if __name__ == '__main__':
    init_db()
    threading.Thread(target=run_flask, daemon=True).start()
    print("CoreHelp запущен...")
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    loop.create_task(punishment_checker())
    loop.run_until_complete(dp.start_polling(bot))
