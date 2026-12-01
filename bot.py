import os
import re
import logging
import threading

import httpx

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    MessageHandler,
    ContextTypes,
    filters,
    ApplicationHandlerStop,
)

from games.guess_number import register_guess_number_handlers
from games.tic_tac_toe import register_tictactoe_handlers
from games.mafia import register_mafia_handlers, handle_mafia_start_payload
from pulse_cat_mouse import (
    register_cat_mouse_handlers,
    handle_cat_mouse_start_payload,
)
from rock_paper_scissors import register_rps_handlers
from fast_reaction import register_fast_reaction_handlers

from pulse_truth_dare import register_handlers
from pulse_truth_dare.game import start_game

OWNER_ID = 7361198009
TOKEN = os.getenv("BOT_TOKEN")
PORT = int(os.getenv("PORT", "10000"))

VOICE_API_URL = os.getenv(
    "VOICE_API_URL",
    "https://telegram-ai-bot-pulse-voice.up.railway.app",
).strip().rstrip("/")
VOICE_API_KEY = os.getenv("VOICE_API_KEY", "").strip()

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger("PULSE")


class HealthHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.end_headers()
        self.wfile.write(b"PULSE Games is running")

    def log_message(self, format, *args):
        return


def start_health_server():
    server = ThreadingHTTPServer(("0.0.0.0", PORT), HealthHandler)
    server.serve_forever()


def owner_panel_keyboard(enabled):
    if enabled:
        status = "🟢 بازیگردان روشن است"
        toggle_button = InlineKeyboardButton(
            "🔴 خاموش کردن بازیگردان",
            callback_data="pulse_games_off",
        )
    else:
        status = "🔴 بازیگردان خاموش است"
        toggle_button = InlineKeyboardButton(
            "🟢 روشن کردن بازیگردان",
            callback_data="pulse_games_on",
        )

    return InlineKeyboardMarkup([
        [InlineKeyboardButton(status, callback_data="pulse_games_status")],
        [toggle_button],
    ])


async def owner_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user

    if not user or user.id != OWNER_ID:
        await update.effective_message.reply_text(
            "این دستور مخصوص مالک ربات است."
        )
        return

    enabled = context.application.bot_data.get("games_enabled", True)

    await update.effective_message.reply_text(
        "🎮 <b>پنل مدیریت PULSE</b>\n\n"
        "از این قسمت می‌توانی فعالیت بازی‌ها را کنترل کنی.\n\n"
        f"وضعیت فعلی: {'🟢 روشن' if enabled else '🔴 خاموش'}",
        reply_markup=owner_panel_keyboard(enabled),
        parse_mode="HTML",
    )


async def toggle_games(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    user = query.from_user

    if user.id != OWNER_ID:
        await query.answer(
            "این دسترسی مخصوص مالک ربات است.",
            show_alert=True,
        )
        return

    if query.data == "pulse_games_on":
        context.application.bot_data["games_enabled"] = True
        message = "بازیگردان روشن شد. 🎮"

    elif query.data == "pulse_games_off":
        context.application.bot_data["games_enabled"] = False
        message = "بازیگردان خاموش شد. ⛔"

    else:
        enabled = context.application.bot_data.get("games_enabled", True)
        await query.answer(
            "وضعیت: " + ("روشن 🟢" if enabled else "خاموش 🔴"),
            show_alert=True,
        )
        return

    enabled = context.application.bot_data["games_enabled"]

    await query.answer(message)

    await query.edit_message_text(
        "🎮 <b>پنل مدیریت PULSE</b>\n\n"
        "از این قسمت می‌توانی فعالیت بازی‌ها را کنترل کنی.\n\n"
        f"وضعیت فعلی: {'🟢 روشن' if enabled else '🔴 خاموش'}",
        reply_markup=owner_panel_keyboard(enabled),
        parse_mode="HTML",
    )

    logger.info("Games enabled changed: %s", enabled)


async def pulse_test_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    """Tests PULSE BOT -> PULSE-VOICE API -> Telegram voice playback."""
    message = update.effective_message
    chat = update.effective_chat

    if not message or not chat:
        return

    # First prove that PULSE BOT received and handled the command.
    await message.reply_text(
        "🟢 PULSE BOT: دستور تست را دریافت کردم و فعال هستم.\n"
        "🔄 اکنون درخواست آزمایش صوتی را به PULSE ACCOUNT می‌فرستم..."
    )

    if not VOICE_API_KEY:
        await message.reply_text(
            "🔴 PULSE ACCOUNT: متغیر VOICE_API_KEY در سرویس PULSE BOT تنظیم نشده است."
        )
        logger.error("PULSE test failed: VOICE_API_KEY is not configured")
        return

    if not VOICE_API_URL:
        await message.reply_text(
            "🔴 PULSE ACCOUNT: آدرس VOICE_API_URL تنظیم نشده است."
        )
        logger.error("PULSE test failed: VOICE_API_URL is not configured")
        return

    test_text = (
        "سلام! من پالس اکانت هستم. "
        "این یک آزمایش اتصال و پخش صدای PULSE است."
    )

    try:
        async with httpx.AsyncClient(timeout=165.0) as client:
            response = await client.post(
                f"{VOICE_API_URL}/play",
                json={
                    "chat_id": chat.id,
                    "text": test_text,
                },
                headers={"X-Voice-Key": VOICE_API_KEY},
            )

        if response.is_success:
            try:
                result = response.json()
            except ValueError:
                result = {}

            if result.get("ok") is True:
                await message.reply_text(
                    "🟢 PULSE ACCOUNT: سرویس صوتی درخواست پخش را با موفقیت پذیرفت.\n"
                    "حالا بررسی کن آیا اکانت وارد ویس‌چت شد و جمله را شنیدی یا نه."
                )
                logger.info("PULSE voice test accepted for chat_id=%s", chat.id)
            else:
                await message.reply_text(
                    "🟠 PULSE ACCOUNT: پاسخ سرویس دریافت شد، اما نتیجه پخش تأیید نشد.\n"
                    f"کد پاسخ: {response.status_code}"
                )
                logger.warning(
                    "Unexpected PULSE voice response: status=%s body=%s",
                    response.status_code,
                    response.text[:500],
                )
        else:
            await message.reply_text(
                "🔴 PULSE ACCOUNT: درخواست صوتی ناموفق بود.\n"
                f"کد پاسخ: {response.status_code}\n"
                "گزارش خطای سرویس صوتی را بررسی کن."
            )
            logger.error(
                "PULSE voice API returned HTTP %s: %s",
                response.status_code,
                response.text[:500],
            )

    except httpx.TimeoutException:
        await message.reply_text(
            "🔴 PULSE ACCOUNT: زمان انتظار برای پاسخ سرویس صوتی تمام شد.\n"
            "لاگ‌های PULSE-VOICE را در همان زمان بررسی کن."
        )
        logger.exception("PULSE voice test timed out for chat_id=%s", chat.id)

    except httpx.HTTPError as exc:
        await message.reply_text(
            "🔴 PULSE ACCOUNT: ارتباط با سرویس صوتی برقرار نشد.\n"
            "تنظیمات آدرس سرویس و وضعیت اجرای آن را بررسی کن."
        )
        logger.exception("PULSE voice API connection failed")

    except Exception as exc:
        await message.reply_text(
            "🔴 PULSE ACCOUNT: هنگام اجرای آزمایش مشکلی پیش آمد.\n"
            "برای پیدا کردن علت، گزارش خطاهای سرویس را بررسی کن."
        )
        logger.exception("Unexpected PULSE test error")


GAME_TEXT_COMMANDS = re.compile(
    r"^\s*("
    r"بازی حدس عدد|"
    r"بازی دوز|"
    r"بازی مافیا|"
    r"بازی موش و گربه|"
    r"سنگ کاغذ قیچی|"
    r"سنگ کاغذ|"
    r"سرعت عمل|"
    r"حقیقت یا جرئت|"
    r"بازی حقیقت یا جرئت|"
    r"تست پالس"
    r")\s*$"
)

GAME_SLASH_COMMANDS = {
    "/guessnumber",
    "/tictactoe",
    "/mafia",
    "/mousegame",
    "/mousemap",
    "/mousestatus",
    "/mouseend",
    "/rps",
    "/fast",
    "/truthdare",
}


async def game_message_guard(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    if context.application.bot_data.get("games_enabled", True):
        return

    message = update.effective_message

    if not message:
        return

    text = (message.text or "").strip()
    command = text.split("@")[0].split()[0] if text else ""

    if GAME_TEXT_COMMANDS.fullmatch(text) or command in GAME_SLASH_COMMANDS:
        await message.reply_text(
            "⛔ بازیگردان PULSE در حال حاضر خاموش است.\n"
            "لطفاً بعد از روشن شدن دوباره امتحان کن."
        )
        raise ApplicationHandlerStop


async def game_callback_guard(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    if context.application.bot_data.get("games_enabled", True):
        return

    query = update.callback_query

    if not query:
        return

    if query.data in (
        "pulse_games_on",
        "pulse_games_off",
        "pulse_games_status",
    ):
        return

    await query.answer(
        "⛔ بازیگردان PULSE خاموش است.",
        show_alert=True,
    )
    raise ApplicationHandlerStop


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    handled = await handle_mafia_start_payload(update, context)

    if handled:
        return

    handled = await handle_cat_mouse_start_payload(update, context)

    if handled:
        return

    await update.effective_message.reply_text(
        "سلام! به ربات بازی‌های PULSE خوش آمدی. 🎮\n\n"
        "برای دیدن راهنما، دستور /help را بفرست."
    )


async def help_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    text = (
        "🎮 <b>راهنمای بازی‌های PULSE</b>\n\n"
        "🎯 بازی حدس عدد:\n"
        "بازی حدس عدد\n"
        "/guessnumber\n\n"
        "⭕ بازی دوز:\n"
        "بازی دوز\n"
        "/tictactoe\n\n"
        "🌙 بازی مافیا:\n"
        "بازی مافیا\n"
        "/mafia\n\n"
        "🐭 بازی موش و گربه:\n"
        "بازی موش و گربه یا /mousegame\n"
        "/mousemap برای نمایش نقشه\n"
        "/mousestatus برای وضعیت بازیکنان\n"
        "/mouseend برای پایان بازی\n\n"
        "🪨📄✂️ بازی سنگ، کاغذ، قیچی:\n"
        "سنگ کاغذ قیچی\n"
        "سنگ کاغذ\n"
        "/rps\n\n"
        "⚡ بازی سرعت عمل:\n"
        "سرعت عمل\n"
        "/fast\n\n"
        "🎲 بازی حقیقت یا جرأت:\n"
        "حقیقت یا جرأت\n"
        "/truthdare\n\n"
        "🧪 آزمایش اتصال PULSE BOT و PULSE ACCOUNT:\n"
        "تست پالس\n\n"
        "حالت‌ها: ordinary، positive، negative، mixed\n"
        "تعداد سؤال‌ها: 5، 10، 15، 20\n\n"
        "برای مدیریت ربات، مالک می‌تواند از دستور /owner استفاده کند."
    )

    await update.effective_message.reply_text(
        text,
        parse_mode="HTML",
    )


async def cat_mouse_text_entry(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    from pulse_cat_mouse.game import mousegame_command
    await mousegame_command(update, context)


async def truth_dare_text_entry(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    await start_game(update, context)


def main():
    if not TOKEN:
        raise RuntimeError("BOT_TOKEN تنظیم نشده است.")

    health_thread = threading.Thread(
        target=start_health_server,
        daemon=True,
    )
    health_thread.start()

    logger.info("PULSE Games bot is starting...")

    application = (
        Application.builder()
        .token(TOKEN)
        .concurrent_updates(1)
        .build()
    )

    application.bot_data["games_enabled"] = True

    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("help", help_command))
    application.add_handler(CommandHandler("owner", owner_command))

    application.add_handler(
        MessageHandler(filters.TEXT, game_message_guard),
        group=-1,
    )

    application.add_handler(
        CallbackQueryHandler(game_callback_guard),
        group=-1,
    )

    application.add_handler(
        MessageHandler(
            filters.Regex(r"^\s*تست پالس\s*$"),
            pulse_test_command,
        )
    )

    application.add_handler(
        CallbackQueryHandler(
            toggle_games,
            pattern=r"^pulse_games_(on|off|status)$",
        )
    )

    register_guess_number_handlers(application)
    register_tictactoe_handlers(application)
    register_mafia_handlers(application)
    register_cat_mouse_handlers(application)
    register_rps_handlers(application)
    register_fast_reaction_handlers(application)
    register_handlers(application)

    application.add_handler(
        MessageHandler(
            filters.Regex(
                r"^\s*(حقیقت یا جرئت|بازی حقیقت یا جرئت)\s*$"
            ),
            truth_dare_text_entry,
        )
    )

    application.add_handler(
        MessageHandler(
            filters.Regex(r"^\s*بازی موش و گربه\s*$"),
            cat_mouse_text_entry,
        )
    )

    logger.info("All PULSE games registered.")
    logger.info("PULSE Games bot is ready.")

    application.run_polling(drop_pending_updates=False)


if __name__ == "__main__":
    main()
