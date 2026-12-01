import os
import re
import logging
import httpx

from telegram import Update
from telegram.ext import (
    ContextTypes,
    MessageHandler,
    filters,
)

logger = logging.getLogger("PULSE.TEST")


async def pulse_test_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    message = update.effective_message
    chat = update.effective_chat

    if message is None or chat is None:
        return

    await message.reply_text(
        "🟢 PULSE BOT فعال است.\n"
        "✅ دستور تست دریافت شد.\n"
        "🔄 در حال اتصال به PULSE-VOICE..."
    )

    voice_url = os.getenv(
        "VOICE_API_URL",
        "https://telegram-ai-bot-pulse-voice.up.railway.app",
    ).strip().rstrip("/")

    voice_key = os.getenv("VOICE_API_KEY", "").strip()

    if not voice_key:
        await message.reply_text(
            "🔴 خطا: VOICE_API_KEY در تنظیمات ربات وجود ندارد."
        )
        return

    try:
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(165.0, connect=15.0)
        ) as client:

            response = await client.post(
                f"{voice_url}/play",
                json={
                    "chat_id": chat.id,
                    "text": (
                        "سلام! من پالس اکانت هستم. "
                        "ارتباط من با پالس بات در حال آزمایش است. "
                        "اگر صدای من را می‌شنوید، تست موفق بوده است."
                    ),
                },
                headers={
                    "X-Voice-Key": voice_key,
                },
            )

        if response.status_code != 200:
            logger.error(
                "PULSE VOICE error: HTTP %s - %s",
                response.status_code,
                response.text[:1000],
            )

            await message.reply_text(
                f"🔴 خطای PULSE-VOICE\n"
                f"کد خطا: {response.status_code}"
            )
            return

        try:
            result = response.json()
        except ValueError:
            await message.reply_text(
                "🔴 پاسخ PULSE-VOICE معتبر نیست."
            )
            return

        if result.get("ok") is True:
            await message.reply_text(
                "🟢 ارتباط PULSE BOT با PULSE-VOICE برقرار شد.\n"
                "✅ درخواست پخش پذیرفته شد.\n"
                "🎧 لطفاً صدای اکانت PULSE را در Voice Chat بررسی کن."
            )
        else:
            await message.reply_text(
                "🟠 سرویس صوتی درخواست را تأیید نکرد.\n"
                f"پاسخ: {str(result)[:500]}"
            )

    except httpx.TimeoutException:
        logger.exception("PULSE VOICE timeout")
        await message.reply_text(
            "🔴 زمان ارتباط با PULSE-VOICE تمام شد."
        )

    except httpx.RequestError:
        logger.exception("PULSE VOICE connection error")
        await message.reply_text(
            "🔴 اتصال به سرور PULSE-VOICE برقرار نشد."
        )

    except Exception:
        logger.exception("PULSE test failed")
        await message.reply_text(
            "🔴 خطای غیرمنتظره هنگام اجرای تست رخ داد."
        )


def register_pulse_test(application):
    application.add_handler(
        MessageHandler(
            filters.Regex(
                r"(?i)^\s*(?:تست\s+پالس|pulse\s+test)\s*$"
            ),
            pulse_test_command,
        ),
        group=0,
    )
