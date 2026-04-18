import asyncio
import logging
import redis

from telegram import Update
from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

# =========================
# CONFIG
# =========================
TOKEN = "8219656117:AAGhTeVBUkqlEDw6IwMr0F1QoGqUwupESI4"
GROUP_ID = -1003889779689

REDIS_HOST = "localhost"
REDIS_PORT = 6379

# =========================
# LOGGING
# =========================
logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

# =========================
# REDIS
# =========================
r = redis.Redis(host=REDIS_HOST, port=REDIS_PORT, decode_responses=True)

# =========================
# COMMANDS
# =========================
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    r.sadd("users", user.id)
    await update.message.reply_text("Send media only.")

async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("Send images/videos/files only.")

# =========================
# FORWARD MEDIA ONLY (NO TEXT, NO USER INFO)
# =========================
async def forward_media(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message:
        return

    msg = update.message
    user = update.effective_user

    # Save user (optional)
    r.sadd("users", user.id)

    try:
        await context.bot.copy_message(
            chat_id=GROUP_ID,
            from_chat_id=msg.chat_id,
            message_id=msg.message_id,
        )
    except Exception as e:
        logger.error(f"Forward error: {e}")

# =========================
# WORKER (optional)
# =========================
async def worker(bot):
    while True:
        try:
            users = r.smembers("users")
            logger.info(f"Total users: {len(users)}")
        except Exception as e:
            logger.error(e)

        await asyncio.sleep(10)

# =========================
# POST INIT
# =========================
async def post_init(app: Application):
    app.create_task(worker(app.bot))

# =========================
# MAIN
# =========================
def main():
    app = (
        Application.builder()
        .token(TOKEN)
        .post_init(post_init)
        .build()
    )

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_command))

    # ONLY MEDIA (no text)
    app.add_handler(
        MessageHandler(
            filters.PHOTO | filters.VIDEO | filters.Document.ALL | filters.AUDIO,
            forward_media
        )
    )

    logger.info("Bot started...")
    app.run_polling()

# =========================
# ENTRY
# =========================
if __name__ == "__main__":
    main()
