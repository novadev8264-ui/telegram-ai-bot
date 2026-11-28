
import asyncio
import random
import logging
import time

from telegram import (
    Update,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
)
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    MessageHandler,
    ContextTypes,
    filters,
)

logger = logging.getLogger("PULSE.FAST")

# بازی‌های فعال بر اساس شناسه گروه
ACTIVE_GAMES = {}

# زمان آماده‌سازی بازی
MIN_WAIT = 3
MAX_WAIT = 7

# مدت اعتبار هر مسابقه
GAME_TIMEOUT = 30


def game_keyboard(game_id):
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton(
                "⚡ زدم!",
                callback_data=f"fast_hit:{game_id}",
            )
        ],
        [
            InlineKeyboardButton(
                "❌ لغو بازی",
                callback_data=f"fast_cancel:{game_id}",
            )
        ],
    ])


async def finish_game(
    context: ContextTypes.DEFAULT_TYPE,
    chat_id: int,
    game_id: str,
    winner=None,
    reason=None,
):
    game = ACTIVE_GAMES.get(chat_id)

    if not game or game["id"] != game_id:
        return

    game["finished"] = True

    if game.get("task"):
        game["task"].cancel()

    if winner:
        elapsed = winner["time"] - game["start_time"]

        text = (
            "🏆 <b>برنده بازی سرعت عمل!</b>\n\n"
            f"🥇 {winner['name']}\n"
            f"⚡ زمان واکنش: <b>{elapsed:.3f} ثانیه</b>\n\n"
            "آفرین! سریع‌ترین بازیکن این دور بود."
        )

    elif reason == "cancel":
        text = "❌ بازی سرعت عمل لغو شد."

    else:
        text = (
            "⏰ زمان بازی تمام شد!\n\n"
            "هیچ‌کس در زمان تعیین‌شده واکنش نشان نداد."
        )

    keyboard = InlineKeyboardMarkup([
        [
            InlineKeyboardButton(
                "🔄 بازی دوباره",
                callback_data=f"fast_again:{game_id}",
            )
        ]
    ])

    try:
        await context.bot.edit_message_text(
            chat_id=chat_id,
            message_id=game["message_id"],
            text=text,
            reply_markup=keyboard,
            parse_mode="HTML",
        )
    except Exception:
        logger.exception("Could not edit finished game message")

    game["winner"] = winner


async def start_signal(
    context: ContextTypes.DEFAULT_TYPE,
    chat_id: int,
    game_id: str,
):
    game = ACTIVE_GAMES.get(chat_id)

    if not game or game["id"] != game_id:
        return

    try:
        await asyncio.sleep(random.randint(MIN_WAIT, MAX_WAIT))
    except asyncio.CancelledError:
        return

    game = ACTIVE_GAMES.get(chat_id)

    if not game or game["id"] != game_id or game["finished"]:
        return

    game["started"] = True
    game["start_time"] = time.perf_counter()

    try:
        await context.bot.edit_message_text(
            chat_id=chat_id,
            message_id=game["message_id"],
            text=(
                "🚀 <b>همین الان!</b>\n\n"
                "سریع روی دکمه بزنید!"
            ),
            reply_markup=game_keyboard(game_id),
            parse_mode="HTML",
        )
    except Exception:
        logger.exception("Could not show reaction signal")
        ACTIVE_GAMES.pop(chat_id, None)
        return

    await asyncio.sleep(GAME_TIMEOUT)

    game = ACTIVE_GAMES.get(chat_id)

    if game and game["id"] == game_id and not game["finished"]:
        await finish_game(
            context,
            chat_id,
            game_id,
            reason="timeout",
        )


async def fast_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    message = update.effective_message
    chat = update.effective_chat
    user = update.effective_user

    if not message or not chat or not user:
        return

    if chat.type == "private":
        await message.reply_text(
            "⚡ بازی سرعت عمل برای گروه‌ها طراحی شده است.\n\n"
            "من را به یک گروه اضافه کن و دستور /fast را بفرست."
        )
        return

    if chat.id in ACTIVE_GAMES:
        await message.reply_text(
            "⚠️ یک بازی سرعت عمل در این گروه در حال اجراست."
        )
        return

    game_id = str(
        random.SystemRandom().randint(100000, 999999)
    )

    sent = await message.reply_text(
        "⚡ <b>بازی سرعت عمل PULSE</b>\n\n"
        f"👤 برگزارکننده: {user.mention_html()}\n\n"
        "همه آماده باشید!\n"
        "بعد از ظاهر شدن دکمه، سریع‌ترین نفر برنده می‌شود.\n\n"
        "⏳ منتظر علامت شروع بمانید...",
        parse_mode="HTML",
    )

    ACTIVE_GAMES[chat.id] = {
        "id": game_id,
        "message_id": sent.message_id,
        "creator_id": user.id,
        "started": False,
        "finished": False,
        "start_time": None,
        "winner": None,
        "task": None,
    }

    task = asyncio.create_task(
        start_signal(
            context,
            chat.id,
            game_id,
        )
    )

    ACTIVE_GAMES[chat.id]["task"] = task


async def fast_text_entry(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    message = update.effective_message

    if not message:
        return

    if (message.text or "").strip() == "سرعت عمل":
        await fast_command(update, context)


async def fast_callback(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    query = update.callback_query

    if not query:
        return

    data = query.data or ""
    user = query.from_user
    chat = query.message.chat
    chat_id = chat.id

    if data.startswith("fast_hit:"):
        game_id = data.split(":", 1)[1]
        game = ACTIVE_GAMES.get(chat_id)

        if not game or game["id"] != game_id:
            await query.answer(
                "این بازی دیگر فعال نیست.",
                show_alert=True,
            )
            return

        if game["finished"]:
            await query.answer(
                "این بازی تمام شده است.",
                show_alert=True,
            )
            return

        if not game["started"]:
            await query.answer(
                "هنوز علامت شروع ظاهر نشده!",
                show_alert=True,
            )
            return

        reaction_time = time.perf_counter()

        await query.answer("⚡ واکنش ثبت شد!")

        winner = {
            "id": user.id,
            "name": user.full_name,
            "time": reaction_time,
        }

        await finish_game(
            context,
            chat_id,
            game_id,
            winner=winner,
        )

    elif data.startswith("fast_cancel:"):
        game_id = data.split(":", 1)[1]
        game = ACTIVE_GAMES.get(chat_id)

        if not game or game["id"] != game_id:
            await query.answer(
                "این بازی دیگر فعال نیست.",
                show_alert=True,
            )
            return

        if user.id != game["creator_id"]:
            await query.answer(
                "فقط برگزارکننده می‌تواند بازی را لغو کند.",
                show_alert=True,
            )
            return

        await query.answer("بازی لغو شد.")

        await finish_game(
            context,
            chat_id,
            game_id,
            reason="cancel",
        )

    elif data.startswith("fast_again:"):
        game_id = data.split(":", 1)[1]
        game = ACTIVE_GAMES.get(chat_id)

        if not game or game["id"] != game_id:
            await query.answer(
                "اطلاعات این بازی در دسترس نیست.",
                show_alert=True,
            )
            return

        if not game["finished"]:
            await query.answer(
                "این بازی هنوز تمام نشده است.",
                show_alert=True,
            )
            return

        await query.answer("بازی جدید آماده می‌شود!")

        # پاک‌کردن بازی قبلی و شروع دور جدید
        ACTIVE_GAMES.pop(chat_id, None)

        await fast_command_from_callback(
            query,
            context,
        )


async def fast_command_from_callback(
    query,
    context: ContextTypes.DEFAULT_TYPE,
):
    chat = query.message.chat
    user = query.from_user

    if chat.type == "private":
        return

    game_id = str(
        random.SystemRandom().randint(100000, 999999)
    )

    sent = await query.message.reply_text(
        "⚡ <b>بازی سرعت عمل PULSE</b>\n\n"
        f"👤 برگزارکننده: {user.mention_html()}\n\n"
        "همه آماده باشید!\n"
        "بعد از ظاهر شدن علامت شروع، سریع‌ترین نفر برنده می‌شود.\n\n"
        "⏳ منتظر بمانید...",
        parse_mode="HTML",
    )

    ACTIVE_GAMES[chat.id] = {
        "id": game_id,
        "message_id": sent.message_id,
        "creator_id": user.id,
        "started": False,
        "finished": False,
        "start_time": None,
        "winner": None,
        "task": None,
    }

    task = asyncio.create_task(
        start_signal(
            context,
            chat.id,
            game_id,
        )
    )

    ACTIVE_GAMES[chat.id]["task"] = task


def register_fast_reaction_handlers(
    application: Application,
):
    application.add_handler(
        CommandHandler("fast", fast_command)
    )

    application.add_handler(
        MessageHandler(
            filters.TEXT & ~filters.COMMAND,
            fast_text_entry,
        )
    )

    application.add_handler(
        CallbackQueryHandler(
            fast_callback,
            pattern=r"^fast_(hit|cancel|again):",
        )
    )

    logger.info("Fast Reaction game registered.")
