import asyncio
from datetime import datetime, UTC
from pyrogram import Client, filters, enums
from pyrogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from pyrogram.errors import FloodWait, RPCError
from motor.motor_asyncio import AsyncIOMotorClient
from config import (
    API_ID, API_HASH, BOT_TOKEN, MONGO_URI,
    LOGGER_ID, OWNER_ID, SUPPORT_CHAT, START_IMG, BOT_USERNAME
)

bot = Client("lishiya", api_id=API_ID, api_hash=API_HASH, bot_token=BOT_TOKEN)
mongo = AsyncIOMotorClient(MONGO_URI)
db = mongo["lishiya"]
users_col = db["users"]
groups_col = db["groups"]
sudo_col = db["sudo"]
logs_col = db["logs"]
stats_col = db["stats"]
broadcasts_col = db["broadcasts"]
edit_alert_cache = {}

async def is_sudo(user_id: int) -> bool:
    return user_id == OWNER_ID or await sudo_col.find_one({"user_id": user_id}) is not None

async def add_user_record(user):
    await users_col.update_one(
        {"user_id": user.id},
        {"$set": {
            "user_id": user.id,
            "first_name": user.first_name or "",
            "username": user.username or "",
            "last_seen": datetime.now(UTC)
        }},
        upsert=True
    )

async def add_group_record(chat):
    await groups_col.update_one(
        {"chat_id": chat.id},
        {"$set": {
            "chat_id": chat.id,
            "title": getattr(chat, "title", "") or "",
            "type": str(chat.type),
            "added_on": datetime.now(UTC)
        }},
        upsert=True
    )

async def log_event(kind: str, payload: dict):
    def safe(v):
        if isinstance(v, enums.ChatType):
            return str(v)
        if isinstance(v, datetime):
            return v.isoformat()
        return v

    payload = {k: safe(v) for k, v in payload.items()}

    text = (
        f"📝 <b>Log Event</b>\n"
        f"🔹 <b>Type:</b> <code>{kind}</code>\n"
        f"⏰ <b>Time:</b> <code>{datetime.now(UTC).strftime('%Y-%m-%d %H:%M:%S')}</code>\n"
        f"📦 <b>Payload:</b> <code>{payload}</code>"
    )

    await logs_col.insert_one({"kind": kind, "payload": payload, "time": datetime.now(UTC)})
    try:
        await bot.send_message(LOGGER_ID, text, parse_mode=enums.ParseMode.HTML)
    except:
        pass

async def increment_stat(name: str, by: int = 1):
    await stats_col.update_one({"_id": name}, {"$inc": {"value": by}}, upsert=True)

async def safe_send(method, peer_id, *args, **kwargs):
    try:
        return await method(peer_id, *args, **kwargs)
    except FloodWait as e:
        await asyncio.sleep(e.x)
        return await safe_send(method, peer_id, *args, **kwargs)
    except:
        return None

def start_keyboard():
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("💬 Support", url=SUPPORT_CHAT),
            InlineKeyboardButton("🌐 Source", url="https://github.com/Nexusbhai/Lishiya")
        ],
        [
            InlineKeyboardButton("➕ Add to Group", url=f"https://t.me/{BOT_USERNAME}?startgroup=true"),
            InlineKeyboardButton("👑 Owner", url="https://t.me/TheErenYeager")
        ]
    ])

def help_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("👑 Contact Owner", url="https://t.me/TheErenYeager")],
        [InlineKeyboardButton("💬 Support", url=SUPPORT_CHAT)]
    ])

@bot.on_message(filters.command("start") & filters.private)
async def start_cmd(client, message):
    user = message.from_user
    await add_user_record(user)
    await log_event("user_started", {"user_id": user.id, "name": user.first_name, "username": user.username})

    await client.send_photo(
        message.chat.id,
        START_IMG,
        caption=(
            f"👋 Hey {user.mention}!\n\n"
            "✨ Welcome to <b>Edit Guardian Bot</b>\n"
            "🛡 I auto-remove all edited messages to keep your group clean.\n\n"
            "⚙ Features:\n"
            "• 🚫 Auto-delete edits\n"
            "• 📊 Stats tracking\n"
            "• 👑 Owner & sudo control\n\n"
            "Type <code>/help</code> to explore commands!"
        ),
        reply_markup=start_keyboard(),
        parse_mode=enums.ParseMode.HTML
    )

@bot.on_message(filters.command("help"))
async def help_cmd(client, message):
    await message.reply_text(
        "<b>📖 Help Menu</b>\n\n"
        "⚙ <code>/ping</code> — Check bot speed\n"
        "📊 <code>/stats</code> — Bot statistics\n"
        "📣 <code>/broadcast</code> — Broadcast a replied message\n"
        "📝 <code>/broadcast_text type text</code>\n"
        "👑 <code>/addsudo id</code> — Add sudo\n"
        "❌ <code>/remsudo id</code> — Remove sudo\n"
        "📜 <code>/sudolist</code> — Show sudo users\n\n"
        "Enjoy smooth moderation! 🚀",
        reply_markup=help_keyboard(),
        parse_mode=enums.ParseMode.HTML
    )

@bot.on_message(filters.command("ping"))
async def ping_cmd(client, message):
    start = datetime.now(UTC)
    sent = await message.reply_text("🏓 Pinging…")
    ms = (datetime.now(UTC) - start).total_seconds() * 1000

    await sent.edit_text(
        f"🏓 <b>Pong!</b>\n"
        f"⏱️ <code>{int(ms)}ms</code>\n\n"
        f"👤 Users: <code>{await users_col.count_documents({})}</code>\n"
        f"👥 Groups: <code>{await groups_col.count_documents({})}</code>",
        parse_mode=enums.ParseMode.HTML
    )

@bot.on_message(filters.command("addsudo"))
async def addsudo_cmd(client, message):
    if message.from_user.id != OWNER_ID:
        return await message.reply_text("❌ Only owner can use this.")

    parts = message.text.split()
    if len(parts) < 2:
        return await message.reply_text("Usage: /addsudo user_id")

    uid = int(parts[1])
    if await sudo_col.find_one({"user_id": uid}):
        return await message.reply_text("⚠ Already sudo.")

    await sudo_col.insert_one({"user_id": uid, "added_on": datetime.now(UTC)})
    await message.reply_text(f"✅ Added sudo: <code>{uid}</code>", parse_mode=enums.ParseMode.HTML)

@bot.on_message(filters.command("remsudo"))
async def remsudo_cmd(client, message):
    if message.from_user.id != OWNER_ID:
        return await message.reply_text("❌ Only owner can use this.")

    parts = message.text.split()
    if len(parts) < 2:
        return await message.reply_text("Usage: /remsudo user_id")

    uid = int(parts[1])
    res = await sudo_col.delete_one({"user_id": uid})
    if res.deleted_count:
        await message.reply_text(f"🗑️ Removed sudo: <code>{uid}</code>", parse_mode=enums.ParseMode.HTML)
    else:
        await message.reply_text("⚠ User not sudo.")

@bot.on_message(filters.command("sudolist"))
async def sudolist_cmd(client, message):
    users = [f"• <code>{u['user_id']}</code>" async for u in sudo_col.find({})]
    text = "<b>👑 Sudo Users</b>\n" + ("\n".join(users) if users else "No sudo users.")
    await message.reply_text(text, parse_mode=enums.ParseMode.HTML)

async def broadcast_message(client, targets, msg_type, message_obj=None, text=None):
    total = sent = failed = 0
    sem = asyncio.Semaphore(20)

    async def send(peer):
        nonlocal sent, failed
        async with sem:
            try:
                if msg_type == "reply":
                    await safe_send(client.copy_message, peer, message_obj.chat.id, message_obj.message_id)
                else:
                    await safe_send(client.send_message, peer, text)
                sent += 1
            except:
                failed += 1

    tasks = [asyncio.create_task(send(t)) for t in set(targets)]
    total = len(tasks)
    await asyncio.gather(*tasks)
    return total, sent, failed

@bot.on_message(filters.command("broadcast"))
async def broadcast_reply_cmd(client, message):
    if not await is_sudo(message.from_user.id):
        return await message.reply_text("❌ Unauthorized.")

    if not message.reply_to_message:
        return await message.reply_text("Reply to a message to broadcast.")

    users = [u["user_id"] async for u in users_col.find({}, {"user_id": 1})]
    groups = [g["chat_id"] async for g in groups_col.find({}, {"chat_id": 1})]
    targets = users + groups

    status = await message.reply_text("📣 Broadcasting…")

    total, sent, failed = await broadcast_message(
        client, targets, "reply", message_obj=message.reply_to_message
    )

    await status.edit_text(
        f"📢 <b>Broadcast Complete</b>\n"
        f"📤 Sent: <code>{sent}</code>\n"
        f"❌ Failed: <code>{failed}</code>\n"
        f"📦 Total: <code>{total}</code>",
        parse_mode=enums.ParseMode.HTML
    )

@bot.on_message(filters.command("broadcast_text"))
async def broadcast_text_cmd(client, message):
    if not await is_sudo(message.from_user.id):
        return await message.reply_text("❌ Unauthorized.")

    parts = message.text.split(None, 2)
    if len(parts) < 3:
        return await message.reply_text("Usage: /broadcast_text users|groups|all text")

    target_type = parts[1].lower()
    text = parts[2]

    targets = []
    if target_type in ("users", "all"):
        targets += [u["user_id"] async for u in users_col.find({}, {"user_id": 1})]
    if target_type in ("groups", "all"):
        targets += [g["chat_id"] async for g in groups_col.find({}, {"chat_id": 1})]

    status = await message.reply_text("📣 Broadcasting text…")

    total, sent, failed = await broadcast_message(client, targets, "text", text=text)

    await status.edit_text(
        f"📨 <b>Broadcast Completed</b>\n"
        f"📤 Sent: <code>{sent}</code>\n"
        f"❌ Failed: <code>{failed}</code>\n"
        f"📦 Total: <code>{total}</code>",
        parse_mode=enums.ParseMode.HTML
    )

@bot.on_message(filters.command("stats"))
async def stats_cmd(client, message):
    if not await is_sudo(message.from_user.id):
        return await message.reply_text("❌ Unauthorized.")

    users = await users_col.count_documents({})
    groups = await groups_col.count_documents({})
    logs = await logs_col.count_documents({})
    bc = await broadcasts_col.count_documents({})
    deleted = (await stats_col.find_one({"_id": "deleted_edits"})) or {"value": 0}

    await message.reply_text(
        f"📊 <b>Bot Statistics</b>\n\n"
        f"👤 Users: <code>{users}</code>\n"
        f"👥 Groups: <code>{groups}</code>\n"
        f"📝 Logs: <code>{logs}</code>\n"
        f"📣 Broadcasts: <code>{bc}</code>\n"
        f"🗑️ Deleted edits: <code>{deleted['value']}</code>",
        parse_mode=enums.ParseMode.HTML
    )

@bot.on_edited_message(filters.group)
async def edited_handler(client, message):
    user = message.from_user
    if not user or await is_sudo(user.id):
        return

    now = datetime.now(UTC)
    last = edit_alert_cache.get((message.chat.id, user.id))
    if last and (now - last).total_seconds() < 5:
        return

    edit_alert_cache[(message.chat.id, user.id)] = now

    preview = message.text or "<media>"
    await log_event("edit_deleted", {"chat_id": message.chat.id, "user_id": user.id, "preview": preview})

    await increment_stat("deleted_edits", 1)

    try:
        await message.delete()
        alert = await client.send_message(
            message.chat.id,
            f"⚠️ <b>{user.first_name}</b> edited a message and it was removed.",
            parse_mode=enums.ParseMode.HTML
        )
        await asyncio.sleep(5)
        await alert.delete()
    except:
        pass

@bot.on_message(filters.group)
async def track_group(client, message):
    await add_group_record(message.chat)

@bot.on_message(filters.private)
async def track_user(client, message):
    await add_user_record(message.from_user)

@bot.on_message(filters.new_chat_members)
async def new_members(client, message):
    for m in message.new_chat_members:
        if m.is_self:
            await add_group_record(message.chat)
            await log_event("bot_added_to_group", {"chat_id": message.chat.id, "title": message.chat.title})
            try:
                await client.send_message(
                    LOGGER_ID,
                    f"➕ Added to group: <b>{message.chat.title}</b> (<code>{message.chat.id}</code>)",
                    parse_mode=enums.ParseMode.HTML
                )
            except:
                pass

bot.run()