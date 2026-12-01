"""
PULSE BOT + PULSE ACCOUNT synchronization test.

Run temporarily with:
    python pulse_sync_test.py

Required environment variables:
    BOT_TOKEN
    API_ID
    API_HASH
    PULSE_SESSION

Optional:
    TTS_VOICE (default: fa-IR-DilaraNeural)

Send /pulsetest in a Telegram group where:
- the PULSE bot is a member;
- the PULSE personal account is a member;
- a group voice chat is already active.

The bot replies in text. The personal account then attempts to join
the active voice chat and speak the test sentence.
"""

import asyncio
import logging
import os
import tempfile
from pathlib import Path

import edge_tts
from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes
from telethon import TelegramClient
from telethon.sessions import StringSession
from pytgcalls import PyTgCalls
from pytgcalls.types import MediaStream


logging.basicConfig(
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger("PULSE.SYNC.TEST")

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
API_ID = os.getenv("API_ID", "").strip()
API_HASH = os.getenv("API_HASH", "").strip()
PULSE_SESSION = os.getenv("PULSE_SESSION", "").strip()
TTS_VOICE = os.getenv("TTS_VOICE", "fa-IR-DilaraNeural").strip()

voice_client = None
voice_calls = None
voice_start_error = None
play_lock = asyncio.Lock()


async def start_voice_account(application: Application) -> None:
    """Connect the PULSE personal account and initialize group-call support."""
    global voice_client, voice_calls, voice_start_error

    missing = [
        name for name, value in (
            ("API_ID", API_ID),
            ("API_HASH", API_HASH),
            ("PULSE_SESSION", PULSE_SESSION),
        )
        if not value
    ]
    if missing:
        voice_start_error = "تنظیمات اکانت کامل نیست: " + ", ".join(missing)
        logger.error(voice_start_error)
        return

    client = TelegramClient(
        StringSession(PULSE_SESSION),
        int(API_ID),
        API_HASH,
    )

    try:
        await client.connect()

        if not await client.is_user_authorized():
            raise RuntimeError("PULSE_SESSION مجاز یا معتبر نیست")

        me = await client.get_me()
        calls = PyTgCalls(client)
        await calls.start()

        voice_client = client
        voice_calls = calls
        voice_start_error = None

        logger.info(
            "PULSE ACCOUNT connected: id=%s username=%s",
            me.id,
            me.username or "(no username)",
        )
    except Exception as exc:
        logger.exception("Could not connect PULSE ACCOUNT")
        voice_start_error = type(exc).__name__
        try:
            await client.disconnect()
        except Exception:
            logger.exception("Could not disconnect failed Telegram client")


async def stop_voice_account(application: Application) -> None:
    global voice_client, voice_calls

    if voice_calls is not None:
        try:
            await voice_calls.stop()
        except Exception:
            logger.exception("Error stopping PyTgCalls")
        finally:
            voice_calls = None

    if voice_client is not None:
        try:
            await voice_client.disconnect()
        except Exception:
            logger.exception("Error disconnecting PULSE ACCOUNT")
        finally:
            voice_client = None


async def pulse_test(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.effective_message
    chat = update.effective_chat

    if message is None or chat is None:
        return

    # First confirmation: the Telegram bot itself can receive and answer.
    await message.reply_text(
        "🟢 PULSE BOT فعال است و پیام تست را دریافت کرد.\n"
        "🔊 اکنون اتصال صوتی PULSE ACCOUNT را آزمایش می‌کنم..."
    )

    if voice_calls is None:
        detail = voice_start_error or "اتصال اکانت برقرار نشده است"
        await message.reply_text(
            "🔴 PULSE ACCOUNT متصل نیست.\n"
            f"جزئیات: {detail}\n"
            "لاگ سرویس را بررسی کن."
        )
        return

    audio_path = None
    test_text = (
        "سلام! من پالس اکانت هستم. "
        "اگر صدای من را در ویس چت گروه می‌شنوید، "
        "ارتباط صوتی پالس برقرار است."
    )

    async with play_lock:
        try:
            with tempfile.NamedTemporaryFile(
                suffix=".mp3",
                delete=False,
            ) as temp:
                audio_path = Path(temp.name)

            speech = edge_tts.Communicate(test_text, TTS_VOICE)
            await speech.save(str(audio_path))

            await voice_calls.play(
                int(chat.id),
                MediaStream(
                    str(audio_path),
                    video_flags=MediaStream.Flags.IGNORE,
                ),
            )

            await message.reply_text(
                "🟢 درخواست پخش به PULSE ACCOUNT رسید.\n"
                "🎧 اگر صدای اکانت را در ویس‌چت می‌شنوی، تست صوتی موفق است."
            )

            # Keep the temporary audio file available while it is being played.
            await asyncio.sleep(max(10, min(35, len(test_text) / 3.5)))

        except Exception as exc:
            logger.exception("PULSE voice test failed")
            await message.reply_text(
                "🔴 پخش صدای PULSE ACCOUNT ناموفق بود.\n"
                f"نوع خطا: {type(exc).__name__}\n"
                "مطمئن شو ویس‌چت گروه فعال است و اکانت اجازه ورود دارد."
            )
        finally:
            if audio_path is not None:
                try:
                    audio_path.unlink(missing_ok=True)
                except Exception:
                    logger.exception("Could not remove temporary audio file")


async def post_init(application: Application) -> None:
    await start_voice_account(application)


async def post_shutdown(application: Application) -> None:
    await stop_voice_account(application)


def main() -> None:
    if not BOT_TOKEN:
        raise RuntimeError("متغیر BOT_TOKEN تنظیم نشده است.")

    application = (
        Application.builder()
        .token(BOT_TOKEN)
        .post_init(post_init)
        .post_shutdown(post_shutdown)
        .build()
    )

    application.add_handler(CommandHandler("pulsetest", pulse_test))

    logger.info("PULSE synchronization test bot is starting...")
    application.run_polling()


if __name__ == "__main__":
    main()
  
