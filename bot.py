import logging
import os
import time

import httpx
from telegram import Update
from telegram.ext import (
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

logger = logging.getLogger("PULSE.PING")


async def pulse_ping_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    message = update.effective_message
    chat = update.effective_chat

    if message is None or chat is None:
        return

    # Measure a real Telegram Bot API round trip.
    receive_duration = None
    try:
        receive_started = time.perf_counter()
        await context.bot.get_me()
        receive_duration = time.perf_counter() - receive_started
    except Exception:
        logger.exception("Could not measure PULSE BOT Telegram response time")

    send_started = time.perf_counter()
    bot_message = await message.reply_text(
        "⭐ ربات اصلی اکنون آنلاین می باشد .\n"
        "↓ زمان دریافت : در حال محاسبه\n"
        "↑ زمان ارسال : در حال محاسبه"
    )
    send_duration = time.perf_counter() - send_started
    receive_label = (
        f"{receive_duration:.3f}" if receive_duration is not None else "نامشخص"
    )
    try:
        await bot_message.edit_text(
            "⭐ ربات اصلی اکنون آنلاین می باشد .\n"
            f"↓ زمان دریافت : {receive_label}\n"
            f"↑ زمان ارسال : {send_duration:.3f}"
        )
    except Exception:
        logger.exception("Could not update PULSE BOT ping timings")

    voice_url = os.getenv("VOICE_API_URL", "").strip().rstrip("/")
    voice_key = os.getenv("VOICE_API_KEY", "").strip()

    if not voice_url or not voice_key:
        await message.reply_text(
            "• ربات مکمل اکنون آنلاین نمی باشد .\n"
            "↓ زمان دریافت : نامشخص\n"
            "↑ زمان ارسال : نامشخص"
        )
        return

    try:
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(20.0, connect=8.0)
        ) as client:
            response = await client.post(
                f"{voice_url}/ping",
                json={"chat_id": chat.id},
                headers={"X-Voice-Key": voice_key},
            )

        if response.status_code != 200:
            logger.error(
                "PULSE ACCOUNT ping failed: HTTP %s: %s",
                response.status_code,
                response.text[:500],
            )
            await message.reply_text(
                "• ربات مکمل اکنون آنلاین نمی باشد .\n"
                "↓ زمان دریافت : نامشخص\n"
                "↑ زمان ارسال : نامشخص"
            )
    except httpx.RequestError:
        logger.exception("Could not reach PULSE ACCOUNT ping endpoint")
        await message.reply_text(
            "• ربات مکمل اکنون آنلاین نمی باشد .\n"
            "↓ زمان دریافت : نامشخص\n"
            "↑ زمان ارسال : نامشخص"
        )
    except Exception:
        logger.exception("Unexpected PULSE ping error")
        await message.reply_text(
            "• ربات مکمل اکنون آنلاین نمی باشد .\n"
            "↓ زمان دریافت : نامشخص\n"
            "↑ زمان ارسال : نامشخص"
        )

def register_pulse_test(application):
    # فرمان فارسی و فرمان انگلیسی؛ دستور قبلی نیز برای سازگاری حفظ می‌شود.
    application.add_handler(CommandHandler("ping", pulse_ping_command))
    application.add_handler(CommandHandler("pulsetest", pulse_ping_command))
    application.add_handler(
        MessageHandler(
            filters.Regex(r"^\s*پینگ\s*$"),
            pulse_ping_command,
        )
    )
