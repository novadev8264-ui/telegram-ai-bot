import logging
import os

import httpx
from telegram import Update
from telegram.ext import (
    CallbackContext,
    CommandHandler,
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
        "✅ درخواست تست دریافت شد.\n"
        "🔄 در حال فرستادن فرمان به PULSE ACCOUNT..."
    )

    voice_url = os.getenv("VOICE_API_URL", "").strip().rstrip("/")
    voice_key = os.getenv("VOICE_API_KEY", "").strip()

    if not voice_url:
        await message.reply_text(
            "🔴 خطا: آدرس VOICE_API_URL در تنظیمات PULSE BOT وارد نشده است."
        )
        return

    if not voice_key:
        await message.reply_text(
            "🔴 خطا: VOICE_API_KEY در تنظیمات PULSE BOT وارد نشده است."
        )
        return

    test_text = (
        "سلام! من پالس اکانت هستم. "
        "این پیام برای آزمایش ارتباط بین پالس بات و پالس اکانت است. "
        "اگر صدای من را می‌شنوید، ارتباط صوتی برقرار شده است."
    )

    try:
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(165.0, connect=15.0)
        ) as client:
            response = await client.post(
                f"{voice_url}/play",
                json={"chat_id": chat.id, "text": test_text},
                headers={"X-Voice-Key": voice_key},
            )

        if response.status_code != 200:
            logger.error(
                "PULSE ACCOUNT returned HTTP %s: %s",
                response.status_code,
                response.text[:800],
            )
            await message.reply_text(
                "🔴 PULSE ACCOUNT درخواست را با خطا پاسخ داد.\n"
                f"کد پاسخ: {response.status_code}\n"
                "لاگ سرویس PULSE ACCOUNT را بررسی کن."
            )
            return

        try:
            result = response.json()
        except ValueError:
            await message.reply_text(
                "🔴 پاسخ PULSE ACCOUNT قابل خواندن نیست."
            )
            return

        if result.get("ok") is True:
            await message.reply_text(
                "🟢 ارتباط PULSE BOT و PULSE ACCOUNT برقرار شد.\n"
                "✅ درخواست پخش صدا اجرا شد.\n"
                "🎧 صدای اکانت را در ویس‌چت گروه بررسی کن."
            )
        else:
            await message.reply_text(
                "🟠 سرویس اکانت پاسخ داد، اما پخش را تأیید نکرد.\n"
                f"پاسخ: {str(result)[:400]}"
            )

    except httpx.TimeoutException:
        logger.exception("PULSE ACCOUNT request timed out")
        await message.reply_text(
            "🔴 زمان انتظار برای پاسخ PULSE ACCOUNT تمام شد."
        )
    except httpx.RequestError:
        logger.exception("Could not reach PULSE ACCOUNT")
        await message.reply_text(
            "🔴 PULSE BOT نتوانست به سرویس PULSE ACCOUNT وصل شود.\n"
            "آدرس سرویس و وضعیت Railway را بررسی کن."
        )
    except Exception:
        logger.exception("Unexpected PULSE sync test error")
        await message.reply_text(
            "🔴 هنگام آزمایش ارتباط، خطای غیرمنتظره رخ داد."
        )


def register_pulse_test(application):
    # فرمان اصلی تست: /pulsetest
    application.add_handler(
        CommandHandler("pulsetest", pulse_test_command)
    )

    # راه جایگزین: نوشتن «تست پالس» یا «pulse test»
    application.add_handler(
        MessageHandler(
            filters.Regex(r"(?i)^\s*(?:تست\s+پالس|pulse\s+test)\s*$"),
            pulse_test_command,
        )
    )
    
