import random
from telegram import InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import CommandHandler, CallbackQueryHandler

from .questions import get_question, QUESTIONS

GAMES = {}

MODE_NAMES = {
    "ordinary": "معمولی",
    "positive": "مثبت",
    "negative": "منفی",
    "mixed": "ترکیبی",
}

QUESTION_COUNTS = (5, 10, 15, 20)


def player_name(user):
    name = user.full_name or user.first_name or "بازیکن"
    return name


def mention(user):
    # لینک کلیک‌پذیر است؛ شناسه عددی در متن نمایش داده نمی‌شود.
    return f'<a href="tg://user?id={user.id}">{player_name(user)}</a>'


def main_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("➕ پیوستن به بازی", callback_data="td:join")],
        [InlineKeyboardButton("▶️ شروع بازی", callback_data="td:start")],
        [InlineKeyboardButton("❌ لغو بازی", callback_data="td:cancel")],
    ])


def turn_keyboard():
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("💬 حقیقت", callback_data="td:truth"),
            InlineKeyboardButton("🔥 جرأت", callback_data="td:dare"),
        ],
        [
            InlineKeyboardButton("⏭ رد کردن نوبت", callback_data="td:skip"),
            InlineKeyboardButton("❌ لغو بازی", callback_data="td:cancel"),
        ],
    ])


def question_keyboard():
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("🔄 سؤال جدید", callback_data="td:change"),
            InlineKeyboardButton("✅ پاسخ دادم", callback_data="td:done"),
        ],
        [
            InlineKeyboardButton("⏭ رد کردن نوبت", callback_data="td:skip"),
            InlineKeyboardButton("❌ لغو بازی", callback_data="td:cancel"),
        ],
    ])


def is_admin(user_id, game):
    return user_id == game["owner_id"]


def get_game(chat_id):
    return GAMES.get(chat_id)


def player_used(game, user_id, question_type):
    key = (user_id, question_type)
    if key not in game["used"]:
        game["used"][key] = set()
    return game["used"][key]


def roster_text(game):
    lines = []
    for index, user in enumerate(game["players"], start=1):
        lines.append(f"{index}. {mention(user)}")

    return "\n".join(lines) if lines else "هنوز کسی وارد بازی نشده است."


async def show_turn(chat_id, context):
    game = get_game(chat_id)
    if not game:
        return

    if game["completed"] >= game["question_count"]:
        GAMES.pop(chat_id, None)
        await context.bot.send_message(
            chat_id,
            "🏁 بازی حقیقت و جرأت به پایان رسید!\n"
            "ممنون از شرکت همه بازیکنان 🌟",
        )
        return

    if not game["players"]:
        GAMES.pop(chat_id, None)
        await context.bot.send_message(chat_id, "بازی به دلیل نبود بازیکن پایان یافت.")
        return

    index = game["turn"] % len(game["players"])
    user = game["players"][index]
    game["current_user"] = user.id
    game["current_type"] = None
    game["current_question"] = None

    await context.bot.send_message(
        chat_id,
        f"🎯 نوبت {mention(user)} است!\n"
        f"سؤال {game['completed'] + 1} از {game['question_count']}\n\n"
        "یکی از گزینه‌های حقیقت یا جرأت را انتخاب کن:",
        reply_markup=turn_keyboard(),
        parse_mode="HTML",
    )


async def start_game(update, context):
    chat = update.effective_chat
    user = update.effective_user

    if chat.type == "private":
        await update.message.reply_text("این بازی فقط در گروه قابل اجراست.")
        return

    if chat.id in GAMES:
        await update.message.reply_text("در این گروه یک بازی در حال اجراست.")
        return

    mode = "mixed"
    count = 10

    if context.args:
        if context.args[0] in QUESTIONS:
            mode = context.args[0]
        if len(context.args) > 1:
            try:
                count = int(context.args[1])
            except ValueError:
                pass

    if count not in QUESTION_COUNTS:
        count = 10

    GAMES[chat.id] = {
        "owner_id": user.id,
        "players": [user],
        "mode": mode,
        "question_count": count,
        "completed": 0,
        "turn": 0,
        "current_user": None,
        "current_type": None,
        "current_question": None,
        "used": {},
        "started": False,
    }

    game = GAMES[chat.id]

    await update.message.reply_text(
        "🎮 بازی حقیقت و جرأت PULSE ساخته شد!\n\n"
        f"سازنده: {player_name(user)}\n"
        f"حالت: {MODE_NAMES[mode]}\n"
        f"تعداد سؤال: {count}\n\n"
        "بازیکنان با دکمه زیر وارد بازی شوند.\n"
        "حداقل دو بازیکن برای شروع لازم است.",
        reply_markup=main_keyboard(),
    )


async def game_callback(update, context):
    query = update.callback_query
    await query.answer()

    chat_id = query.message.chat.id
    user = query.from_user
    game = get_game(chat_id)

    if not game:
        await query.message.reply_text("این بازی دیگر فعال نیست.")
        return

    action = query.data.split(":")[1]

    if action == "join":
        if game["started"]:
            await query.answer("بازی شروع شده است.", show_alert=True)
            return

        if any(p.id == user.id for p in game["players"]):
            await query.answer("شما قبلاً وارد بازی شده‌اید.", show_alert=True)
            return

        game["players"].append(user)
        await query.message.reply_text(
            f"✅ {mention(user)} وارد بازی شد.\n\n"
            f"بازیکنان:\n{roster_text(game)}",
            parse_mode="HTML",
        )
        return

    if action == "cancel":
        if not is_admin(user.id, game):
            await query.answer("فقط سازنده بازی می‌تواند آن را لغو کند.", show_alert=True)
            return

        GAMES.pop(chat_id, None)
        await query.message.reply_text("❌ بازی حقیقت و جرأت لغو شد.")
        return

    if action == "start":
        if not is_admin(user.id, game):
            await query.answer("فقط سازنده بازی می‌تواند آن را شروع کند.", show_alert=True)
            return

        if game["started"]:
            await query.answer("بازی قبلاً شروع شده است.", show_alert=True)
            return

        if len(game["players"]) < 2:
            await query.answer("برای شروع حداقل دو بازیکن لازم است.", show_alert=True)
            return

        random.shuffle(game["players"])
        game["started"] = True
        await query.message.reply_text("🚀 بازی شروع شد!")
        await show_turn(chat_id, context)
        return

    if not game["started"]:
        await query.answer("ابتدا بازی باید شروع شود.", show_alert=True)
        return

    if user.id != game["current_user"]:
        await query.answer("این نوبت متعلق به شما نیست.", show_alert=True)
        return

    if action in ("truth", "dare"):
        question_type = action
        used = player_used(game, user.id, question_type)
        question = get_question(game["mode"], question_type, used)

        game["current_type"] = question_type
        game["current_question"] = question

        label = "💬 حقیقت" if question_type == "truth" else "🔥 جرأت"

        await query.message.reply_text(
            f"{label}\n\n"
            f"بازیکن: {mention(user)}\n\n"
            f"❓ {question}",
            reply_markup=question_keyboard(),
            parse_mode="HTML",
        )
        return

    if action == "change":
        if not game["current_type"]:
            await query.answer("اول حقیقت یا جرأت را انتخاب کن.", show_alert=True)
            return

        used = player_used(game, user.id, game["current_type"])
        question = get_question(game["mode"], game["current_type"], used)
        game["current_question"] = question

        await query.message.reply_text(
            f"🔄 سؤال جدید:\n\n❓ {question}",
            reply_markup=question_keyboard(),
        )
        return

    if action in ("done", "skip"):
        game["completed"] += 1
        game["turn"] += 1
        await query.message.reply_text(
            "✅ نوبت ثبت شد." if action == "done" else "⏭ نوبت رد شد."
        )
        await show_turn(chat_id, context)
        return


def register_handlers(application):
    application.add_handler(CommandHandler("truthdare", start_game))
    application.add_handler(CallbackQueryHandler(
        game_callback,
        pattern=r"^td:(join|start|cancel|truth|dare|change|done|skip)$",
    ))
