import asyncio
import logging
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ChatAction
from telegram.ext import (
    Application, CallbackQueryHandler, CommandHandler, ContextTypes,
    MessageHandler, filters
)

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format="%(asctime)s %(levelname)s %(name)s: %(message)s"
)
log = logging.getLogger("video-compressor")

BOT_TOKEN = os.getenv("BOT_TOKEN")
MAX_BOT_API_DOWNLOAD = 20 * 1024 * 1024  # Standard Telegram Bot API getFile limit
MAX_OUTPUT_MB = int(os.getenv("MAX_OUTPUT_MB", "49"))
TEMP_DIR = Path(os.getenv("TEMP_DIR", "/tmp/video-jobs"))
TEMP_DIR.mkdir(parents=True, exist_ok=True)

MODES = {
    "auto": ("Auto – خودکار و متعادل", ["-crf", "24"]),
    "quality": ("کیفیت بالاتر", ["-crf", "20"]),
    "balanced": ("متعادل", ["-crf", "25"]),
    "smaller": ("حجم کمتر", ["-crf", "29"]),
}

def ffmpeg_run(src: Path, dst: Path, mode: str):
    preset = MODES.get(mode, MODES["auto"])[1]
    cmd = [
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
        "-i", str(src),
        "-map", "0:v:0", "-map", "0:a?",
        "-c:v", "libx264", *preset, "-preset", "medium",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "128k",
        "-movflags", "+faststart",
        str(dst)
    ]
    subprocess.run(cmd, check=True, timeout=60 * 60)

def format_size(n):
    return f"{n / (1024 * 1024):.1f} MB"

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "سلام! ویدئو را ارسال کن تا فشرده‌سازی را انجام بدهم.\n\n"
        "در این نسخه آزمایشی، دریافت مستقیم از تلگرام به ۲۰ مگابایت محدود است. "
        "پشتیبانی از فایل‌های بزرگ‌تر در مرحله بعد با Local Bot API اضافه می‌شود."
    )

async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "یک ویدئو به‌صورت Video یا Document بفرست. سپس حالت فشرده‌سازی را انتخاب کن."
    )

async def receive_video(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    media = msg.video or msg.document
    if not media:
        return
    mime = getattr(media, "mime_type", None)
    if msg.document and mime and not mime.startswith("video/"):
        await msg.reply_text("این فایل ویدئویی به نظر نمی‌رسد. لطفاً یک ویدئو بفرست.")
        return
    size = getattr(media, "file_size", 0) or 0
    if size > MAX_BOT_API_DOWNLOAD:
        await msg.reply_text(
            "این فایل از سقف دریافت نسخه آزمایشی بزرگ‌تر است.\n"
            f"حجم فایل: {format_size(size)}\n"
            "در حال حاضر Bot API استاندارد برای دانلود مستقیم فایل‌ها محدودیت ۲۰ مگابایتی دارد. "
            "مرحله بعدی پروژه، راه‌اندازی Local Bot API برای فایل‌های بزرگ است."
        )
        return

    context.user_data["pending_file_id"] = media.file_id
    context.user_data["pending_file_name"] = getattr(media, "file_name", None) or "video.mp4"
    keyboard = [
        [InlineKeyboardButton("✨ خودکار", callback_data="mode:auto")],
        [InlineKeyboardButton("🎞 کیفیت بالاتر", callback_data="mode:quality")],
        [InlineKeyboardButton("⚖️ متعادل", callback_data="mode:balanced")],
        [InlineKeyboardButton("📦 حجم کمتر", callback_data="mode:smaller")],
    ]
    await msg.reply_text(
        f"ویدئو دریافت شد ({format_size(size)}).\nحالت فشرده‌سازی را انتخاب کن:",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )

async def choose_mode(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    mode = query.data.split(":", 1)[1]
    file_id = context.user_data.get("pending_file_id")
    if not file_id:
        await query.edit_message_text("ویدئویی برای پردازش پیدا نکردم. دوباره ارسالش کن.")
        return

    label = MODES[mode][0]
    await query.edit_message_text(f"حالت «{label}» انتخاب شد. در حال دریافت و پردازش…")
    job_dir = Path(tempfile.mkdtemp(prefix="job-", dir=TEMP_DIR))
    src = job_dir / "input.bin"
    dst = job_dir / "compressed.mp4"

    try:
        tg_file = await context.bot.get_file(file_id)
        await tg_file.download_to_drive(custom_path=str(src))
        await context.bot.send_chat_action(
            chat_id=query.message.chat_id, action=ChatAction.UPLOAD_VIDEO
        )
        await asyncio.to_thread(ffmpeg_run, src, dst, mode)

        out_size = dst.stat().st_size
        if out_size > MAX_OUTPUT_MB * 1024 * 1024:
            await query.message.reply_text(
                f"خروجی {format_size(out_size)} شد و از سقف ارسال تنظیم‌شده ({MAX_OUTPUT_MB} MB) بیشتر است."
            )
            return

        with dst.open("rb") as f:
            await query.message.reply_video(
                video=f,
                caption=(
                    f"✅ فشرده‌سازی تمام شد\n"
                    f"حالت: {label}\n"
                    f"حجم اولیه: {format_size(src.stat().st_size)}\n"
                    f"حجم خروجی: {format_size(out_size)}"
                ),
                supports_streaming=True,
                read_timeout=180,
                write_timeout=180
            )
    except subprocess.TimeoutExpired:
        await query.message.reply_text("پردازش بیش از زمان مجاز طول کشید و متوقف شد.")
    except subprocess.CalledProcessError:
        log.exception("FFmpeg failed")
        await query.message.reply_text("پردازش ویدئو ناموفق بود. فرمت یا کدک فایل را بررسی کن.")
    except Exception:
        log.exception("Job failed")
        await query.message.reply_text("خطایی هنگام دریافت یا فشرده‌سازی رخ داد. لاگ سرور را بررسی می‌کنیم.")
    finally:
        shutil.rmtree(job_dir, ignore_errors=True)
        context.user_data.pop("pending_file_id", None)
        context.user_data.pop("pending_file_name", None)

async def post_init(app: Application):
    me = await app.bot.get_me()
    log.info("Bot started as @%s", me.username)
    # Remove any old webhook so long polling can start.
    await app.bot.delete_webhook(drop_pending_updates=False)

def main():
    if not BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN environment variable is required")
    app = Application.builder().token(BOT_TOKEN).post_init(post_init).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_cmd))
    app.add_handler(CallbackQueryHandler(choose_mode, pattern=r"^mode:(auto|quality|balanced|smaller)$"))
    app.add_handler(MessageHandler(filters.VIDEO | filters.Document.ALL, receive_video))
    log.info("Starting Telegram polling")
    app.run_polling(allowed_updates=Update.ALL_TYPES)

if __name__ == "__main__":
    main()
