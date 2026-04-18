import asyncio
import json
import os
import html
from datetime import datetime
from telegram import Update, ChatJoinRequest, ChatMember
from telegram.ext import (
    ApplicationBuilder,
    MessageHandler,
    CommandHandler,
    ChatJoinRequestHandler,
    ChatMemberHandler,
    ContextTypes,
    filters,
)
from telegram.error import RetryAfter
import redis

# ================= CONFIG =================
TOKEN = "8219656117:AAGhTeVBUkqlEDw6IwMr0F1QoGqUwupESI4"
DESTINATION_CHAT_ID = -1003889779689

REDIS_URL = "redis://localhost:6379/0"

KEYWORDS = []
ALLOWED_USERS = []
ADMINS = [7583614563]

AUTO_DELETE = False
DELAY = 2.0  # VERY SAFE

# ================= REDIS =================
r = redis.Redis.from_url(REDIS_URL, decode_responses=True)

QUEUE_KEY = "msg_queue"
DEDUP_KEY = "msg_dedup"

# ================= STATS =================
stats = {
    "today": 0,
    "total": 0,
    "date": datetime.now().date()
}

# ================= HELPERS =================
def reset_daily():
    today = datetime.now().date()
    if stats["date"] != today:
        stats["today"] = 0
        stats["date"] = today


async def get_destination_info(bot):
    chat = await bot.get_chat(DESTINATION_CHAT_ID)
    title = chat.title
    link = f"https://t.me/{chat.username}" if chat.username else None
    return {"title": title, "link": link}


def is_duplicate(msg_id):
    return r.sismember(DEDUP_KEY, msg_id)


def mark_processed(msg_id):
    r.sadd(DEDUP_KEY, msg_id)
    r.expire(DEDUP_KEY, 86400)  # 24h


def push_queue(data):
    r.rpush(QUEUE_KEY, json.dumps(data))


def pop_queue():
    data = r.lpop(QUEUE_KEY)
    return json.loads(data) if data else None


# ================= ADMIN =================
async def stats_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id not in ADMINS:
        return

    reset_daily()
    queue_size = r.llen(QUEUE_KEY)

    await update.message.reply_text(
        f"📊 Stats\n\n"
        f"Today: {stats['today']}\n"
        f"Total: {stats['total']}\n"
        f"Queue: {queue_size}"
    )


async def clear_queue(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id not in ADMINS:
        return
    r.delete(QUEUE_KEY)
    await update.message.reply_text("✅ Queue cleared")


# ================= JOIN =================
async def approve_join(update: Update, context: ContextTypes.DEFAULT_TYPE):
    req: ChatJoinRequest = update.chat_join_request
    await context.bot.approve_chat_join_request(
        chat_id=req.chat.id,
        user_id=req.from_user.id
    )


async def track_chats(update: Update, context: ContextTypes.DEFAULT_TYPE):
    pass


# ================= QUEUE ADD =================
async def auto_forward(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.message
    if not msg:
        return

    if ALLOWED_USERS and msg.from_user.id not in ALLOWED_USERS:
        return

    text = msg.text or msg.caption or ""
    if KEYWORDS and not any(k in text.lower() for k in KEYWORDS):
        return

    unique_id = f"{msg.chat_id}:{msg.message_id}"

    if is_duplicate(unique_id):
        return

    data = {
        "chat_id": msg.chat_id,
        "message_id": msg.message_id,
        "media_group_id": msg.media_group_id,
    }

    push_queue(data)


# ================= WORKER =================
media_groups = {}

async def worker(bot):
    while True:
        data = pop_queue()

        if not data:
            await asyncio.sleep(1)
            continue

        chat_id = data["chat_id"]
        message_id = data["message_id"]
        media_group_id = data.get("media_group_id")

        unique_id = f"{chat_id}:{message_id}"

        try:
            # DUPLICATE CHECK
            if is_duplicate(unique_id):
                continue

            # MEDIA GROUP HANDLING
            if media_group_id:
                if media_group_id not in media_groups:
                    media_groups[media_group_id] = []

                media_groups[media_group_id].append((chat_id, message_id))

                await asyncio.sleep(1)

                if len(media_groups[media_group_id]) >= 2:
                    for cid, mid in media_groups[media_group_id]:
                        await bot.copy_message(
                            chat_id=DESTINATION_CHAT_ID,
                            from_chat_id=cid,
                            message_id=mid
                        )
                        mark_processed(f"{cid}:{mid}")
                        await asyncio.sleep(0.5)

                    del media_groups[media_group_id]
                continue

            # NORMAL MESSAGE
            msg = await bot.copy_message(
                chat_id=DESTINATION_CHAT_ID,
                from_chat_id=chat_id,
                message_id=message_id
            )

            # CAPTION FORMAT (SAFE)
            try:
                dest = await get_destination_info(bot)
                caption = f"📢 Join {dest['title']}"
                await bot.edit_message_caption(
                    chat_id=DESTINATION_CHAT_ID,
                    message_id=msg.message_id,
                    caption=caption
                )
            except:
                pass

            mark_processed(unique_id)

            stats["today"] += 1
            stats["total"] += 1

            await asyncio.sleep(DELAY)

        except RetryAfter as e:
            await asyncio.sleep(e.retry_after)
            push_queue(data)

        except Exception as e:
            print("Error:", e)
            await asyncio.sleep(5)
            push_queue(data)


# ================= MAIN =================
def main():
    app = (
        ApplicationBuilder()
        .token(TOKEN)
        .concurrent_updates(False)
        .build()
    )

    app.add_handler(CommandHandler("stats", stats_command))
    app.add_handler(CommandHandler("clear", clear_queue))

    app.add_handler(ChatJoinRequestHandler(approve_join))
    app.add_handler(ChatMemberHandler(track_chats, ChatMemberHandler.MY_CHAT_MEMBER))

    app.add_handler(MessageHandler(filters.ALL, auto_forward))

    app.create_task(worker(app.bot))

    print("🚀 Advanced Forward Bot Running...")

    while True:
        try:
            app.run_polling(drop_pending_updates=True)
        except Exception as e:
            print("Restarting...", e)


if __name__ == "__main__":
    main()
