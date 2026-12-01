import html
import logging
import os
import random

import httpx
from telegram import InlineKeyboardButton, InlineKeyboardMarkup
from telegram.constants import ChatType
from telegram.ext import CommandHandler, CallbackQueryHandler


OWNER_ID = int(os.getenv("OWNER_ID", "7361198009"))

MAX_PLAYERS = 10
QUESTION_COUNTS = (5, 10, 15, 20)

MODE_NAMES = {
    "ordinary": "معمولی",
    "positive": "مثبت",
    "negative": "منفی",
    "mixed": "ترکیبی",
}

GAMES = {}
SETUPS = {}
logger = logging.getLogger("PULSE.truth_dare")


def player_name(user):
    return user.full_name or user.first_name or "بازیکن"


def mention(user):
    name = html.escape(player_name(user))
    return f'<a href="tg://user?id={user.id}">{name}</a>'


def setup_keyboard():
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("معمولی", callback_data="td:mode:ordinary"),
            InlineKeyboardButton("مثبت", callback_data="td:mode:positive"),
        ],
        [
            InlineKeyboardButton("منفی", callback_data="td:mode:negative"),
            InlineKeyboardButton("ترکیبی", callback_data="td:mode:mixed"),
        ],
        [
            InlineKeyboardButton("❌ لغو", callback_data="td:cancel_setup"),
        ],
    ])


def count_keyboard():
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("۵ سؤال", callback_data="td:count:5"),
            InlineKeyboardButton("۱۰ سؤال", callback_data="td:count:10"),
        ],
        [
            InlineKeyboardButton("۱۵ سؤال", callback_data="td:count:15"),
            InlineKeyboardButton("۲۰ سؤال", callback_data="td:count:20"),
        ],
        [
            InlineKeyboardButton("⬅️ بازگشت", callback_data="td:back_mode"),
        ],
    ])


def delivery_keyboard():
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton(
                "📩 ارسال خصوصی",
                callback_data="td:delivery:private",
            ),
            InlineKeyboardButton(
                "👥 ارسال در گروه",
                callback_data="td:delivery:group",
            ),
        ],
        [
            InlineKeyboardButton("⬅️ بازگشت", callback_data="td:back_count"),
        ],
    ])


def lobby_keyboard():
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("➕ پیوستن به بازی", callback_data="td:join"),
            InlineKeyboardButton("➖ لغو پیوستن", callback_data="td:leave"),
        ],
        [
            InlineKeyboardButton("▶️ شروع بازی", callback_data="td:start"),
            InlineKeyboardButton("❌ لغو بازی", callback_data="td:cancel"),
        ],
    ])


def turn_keyboard(chat_id):
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton(
                "💬 حقیقت",
                callback_data=f"td:truth:{chat_id}",
            ),
            InlineKeyboardButton(
                "🔥 جرأت",
                callback_data=f"td:dare:{chat_id}",
            ),
        ],
        [
            InlineKeyboardButton(
                "⏭ رد سؤال",
                callback_data=f"td:skip:{chat_id}",
            ),
        ],
        [
            InlineKeyboardButton(
                "⏭ بازیکن بعدی (مدیر)",
                callback_data=f"td:next:{chat_id}",
            ),
            InlineKeyboardButton(
                "❌ لغو بازی",
                callback_data=f"td:cancel:{chat_id}",
            ),
        ],
    ])


def question_keyboard(chat_id):
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton(
                "🔄 سؤال جدید",
                callback_data=f"td:change:{chat_id}",
            ),
            InlineKeyboardButton(
                "✅ پاسخ دادم",
                callback_data=f"td:done:{chat_id}",
            ),
        ],
        [
            InlineKeyboardButton(
                "⏭ رد سؤال",
                callback_data=f"td:skip:{chat_id}",
            ),
        ],
    ])


def get_game(chat_id):
    return GAMES.get(chat_id)


def get_player(game, user_id):
    for player in game["players"]:
        if player.id == user_id:
            return player
    return None


def player_progress(game, user_id):
    return game["progress"].get(user_id, 0)


def roster_text(game):
    if not game["players"]:
        return "هنوز بازیکنی وارد بازی نشده است."

    lines = []

    for number, player in enumerate(game["players"], 1):
        lines.append(f"{number}. {mention(player)}")

    return "\n".join(lines)


async def is_manager(context, chat_id, user_id, game):
    if user_id in (OWNER_ID, game["owner_id"]):
        return True

    try:
        member = await context.bot.get_chat_member(chat_id, user_id)
        return member.status in ("administrator", "creator")
    except Exception:
        return False


def next_player(game):
    players = game["players"]

    if not players:
        return None

    total = len(players)

    for offset in range(total):
        index = (game["turn"] + offset) % total
        player = players[index]

        if player_progress(game, player.id) < game["question_count"]:
            game["turn"] = index
            return player

    return None


async def finish_game(chat_id, context):
    game = GAMES.pop(chat_id, None)

    if not game:
        return

    lines = [
        "🏁 <b>بازی حقیقت و جرأت PULSE تمام شد!</b>",
        "",
        f"حالت بازی: {MODE_NAMES[game['mode']]}",
        f"سؤال برای هر بازیکن: {game['question_count']}",
        f"تعداد بازیکنان: {len(game['players'])}",
        "",
        "<b>گزارش بازیکنان:</b>",
    ]

    for player in game["players"]:
        completed = player_progress(game, player.id)
        lines.append(
            f"• {mention(player)} : "
            f"{completed} از {game['question_count']} سؤال"
        )

    await context.bot.send_message(
        chat_id,
        "\n".join(lines),
        parse_mode="HTML",
    )


async def show_turn(chat_id, context):
    game = get_game(chat_id)

    if not game or not game["started"]:
        return

    player = next_player(game)

    if player is None:
        await finish_game(chat_id, context)
        return

    game["current_user"] = player.id
    game["current_type"] = None
    game["current_question"] = None

    number = player_progress(game, player.id) + 1

    await context.bot.send_message(
        chat_id,
        f"🎯 نوبت {mention(player)} است!\n\n"
        f"سؤال {number} از {game['question_count']}\n"
        f"حالت: {MODE_NAMES[game['mode']]}\n\n"
        "یکی از گزینه‌های حقیقت یا جرأت را انتخاب کن.",
        reply_markup=turn_keyboard(chat_id),
        parse_mode="HTML",
    )


async def send_question_audio(chat_id, question, context):
    """Ask the separate PULSE-VOICE service to synthesize and play the question."""
    voice_api_url = os.getenv("VOICE_API_URL", "").strip().rstrip("/")
    voice_api_key = os.getenv("VOICE_API_KEY", "").strip()

    if not voice_api_url or not voice_api_key:
        logger.error("VOICE_API_URL or VOICE_API_KEY is not configured")
        try:
            await context.bot.send_message(
                chat_id=chat_id,
                text="⚠️ تنظیمات اتصال سرویس صدا در ربات کامل نیست.",
            )
        except Exception:
            logger.exception("Could not send voice configuration notice")
        return

    try:
        # PULSE-VOICE may wait for the full audio playback before responding
        # (up to 120 seconds), so the HTTP timeout is set above that limit.
        timeout = httpx.Timeout(150.0, connect=15.0)

        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.post(
                f"{voice_api_url}/play",
                json={
                    "chat_id": chat_id,
                    "text": question,
                },
                headers={
                    "X-Voice-Key": voice_api_key,
                },
            )
            response.raise_for_status()

        result = response.json()
        if not result.get("ok"):
            raise RuntimeError("PULSE-VOICE did not confirm playback")

        logger.info(
            "Voice question playback completed for chat %s",
            chat_id,
        )

    except httpx.HTTPStatusError as exc:
        status_code = exc.response.status_code
        logger.exception(
            "PULSE-VOICE returned HTTP %s for chat %s",
            status_code,
            chat_id,
        )
        try:
            await context.bot.send_message(
                chat_id=chat_id,
                text=(
                    "⚠️ سرویس پخش صدا درخواست را نپذیرفت "
                    f"(HTTP {status_code}). تنظیمات سرویس صدا را بررسی کن."
                ),
            )
        except Exception:
            logger.exception("Could not send voice API error notice")

    except Exception:
        logger.exception(
            "Could not play Truth or Dare question through PULSE-VOICE"
        )
        try:
            await context.bot.send_message(
                chat_id=chat_id,
                text="⚠️ پخش سؤال در ویس‌چت انجام نشد. لاگ Railway را بررسی کن.",
            )
        except Exception:
            logger.exception("Could not send voice fallback notice")


async def send_question(chat_id, player, game, context):
    question_type = game["current_type"]
    question = html.escape(game["current_question"])

    label = "💬 حقیقت" if question_type == "truth" else "🔥 جرأت"

    message = (
        f"{label}\n\n"
        f"بازیکن: {mention(player)}\n\n"
        f"❓ {question}"
    )

    if game["delivery"] == "private":
        try:
            await context.bot.send_message(
                chat_id=player.id,
                text=message,
                reply_markup=question_keyboard(chat_id),
                parse_mode="HTML",
            )

            await context.bot.send_message(
                chat_id,
                f"📩 سؤال برای {mention(player)} خصوصی ارسال شد.",
                parse_mode="HTML",
            )

        except Exception:
            logger.exception(
                "Could not send private question to user %s",
                player.id,
            )
            await context.bot.send_message(
                chat_id,
                f"⚠️ ارسال متن سؤال به پیام خصوصی {mention(player)} ممکن نشد.\n"
                "بازیکن باید ابتدا ربات را در گفت‌وگوی خصوصی باز کند و /start بفرستد.\n"
                "توجه: صدای سؤال در ویس‌چت گروه پخش می‌شود.",
                parse_mode="HTML",
            )
    else:
        await context.bot.send_message(
            chat_id,
            message,
            reply_markup=question_keyboard(chat_id),
            parse_mode="HTML",
        )

    # Question audio is always played in the group's voice chat.
    await send_question_audio(chat_id, game["current_question"], context)


async def advance_turn(chat_id, context, skipped=False):
    game = get_game(chat_id)

    if not game:
        return

    current_id = game["current_user"]

    if current_id is None:
        return

    current_player = get_player(game, current_id)

    if current_player is None:
        return

    game["progress"][current_id] = player_progress(
        game,
        current_id,
    ) + 1

    current_index = game["players"].index(current_player)

    game["turn"] = (current_index + 1) % len(game["players"])

    game["current_user"] = None
    game["current_type"] = None
    game["current_question"] = None

    message = "⏭ نوبت رد شد." if skipped else "✅ پاسخ ثبت شد."

    await context.bot.send_message(chat_id, message)
    await show_turn(chat_id, context)


async def start_game(update, context):
    chat = update.effective_chat
    user = update.effective_user

    if not chat or not user or not update.message:
        return

    if chat.type == ChatType.PRIVATE:
        await update.message.reply_text(
            "این بازی فقط داخل گروه قابل اجراست."
        )
        return

    if chat.id in GAMES or chat.id in SETUPS:
        await update.message.reply_text(
            "در این گروه یک بازی یا پنل ساخت بازی فعال است."
        )
        return

    SETUPS[chat.id] = {
        "owner_id": user.id,
        "mode": None,
        "count": None,
    }

    await update.message.reply_text(
        "🎮 <b>بازی حقیقت و جرأت PULSE</b>\n\n"
        "حالت سؤال‌ها را انتخاب کن:",
        reply_markup=setup_keyboard(),
        parse_mode="HTML",
    )


async def game_callback(update, context):
    query = update.callback_query

    if not query or not query.message:
        return

    data = query.data.split(":")
    if len(data) < 2 or data[0] != "td":
        await query.answer("درخواست نامعتبر است.", show_alert=True)
        return

    action = data[1]

    chat_id = query.message.chat.id
    actions_with_group_id = {
        "truth", "dare", "change", "done", "skip", "next", "cancel"
    }

    if action in actions_with_group_id:
        if len(data) < 3:
            await query.answer(
                "شناسه گروه در این دکمه وجود ندارد.",
                show_alert=True,
            )
            return

        try:
            chat_id = int(data[2])
        except (TypeError, ValueError):
            await query.answer(
                "شناسه گروه نامعتبر است.",
                show_alert=True,
            )
            return

    user = query.from_user

    if action == "cancel_setup":
        setup = SETUPS.get(chat_id)

        if not setup:
            await query.answer("پنل فعال نیست.", show_alert=True)
            return

        if user.id not in (setup["owner_id"], OWNER_ID):
            await query.answer(
                "فقط سازنده پنل می‌تواند آن را لغو کند.",
                show_alert=True,
            )
            return

        SETUPS.pop(chat_id, None)
        await query.answer("پنل لغو شد.")
        await query.message.edit_text("❌ پنل ساخت بازی لغو شد.")
        return

    if action == "back_mode":
        setup = SETUPS.get(chat_id)

        if not setup or user.id not in (setup["owner_id"], OWNER_ID):
            await query.answer(
                "اجازه تغییر تنظیمات را نداری.",
                show_alert=True,
            )
            return

        await query.answer()
        await query.message.edit_text(
            "حالت سؤال‌ها را انتخاب کن:",
            reply_markup=setup_keyboard(),
        )
        return

    if action == "back_count":
        setup = SETUPS.get(chat_id)

        if not setup or user.id not in (setup["owner_id"], OWNER_ID):
            await query.answer(
                "اجازه تغییر تنظیمات را نداری.",
                show_alert=True,
            )
            return

        await query.answer()
        await query.message.edit_text(
            "تعداد سؤال برای هر بازیکن را انتخاب کن:",
            reply_markup=count_keyboard(),
        )
        return

    if action in ("mode", "count", "delivery"):
        setup = SETUPS.get(chat_id)

        if not setup:
            await query.answer(
                "این پنل دیگر فعال نیست.",
                show_alert=True,
            )
            return

        if user.id not in (setup["owner_id"], OWNER_ID):
            await query.answer(
                "فقط سازنده پنل می‌تواند تنظیمات را تغییر دهد.",
                show_alert=True,
            )
            return

        if len(data) < 3:
            await query.answer(
                "اطلاعات انتخاب ناقص است.",
                show_alert=True,
            )
            return

        value = data[2]

        if action == "mode":
            if value not in QUESTIONS:
                await query.answer(
                    "حالت انتخابی معتبر نیست.",
                    show_alert=True,
                )
                return

            setup["mode"] = value

            await query.answer()
            await query.message.edit_text(
                "تعداد سؤال برای هر بازیکن را انتخاب کن:",
                reply_markup=count_keyboard(),
            )
            return

        if action == "count":
            try:
                count = int(value)
            except ValueError:
                await query.answer(
                    "تعداد نامعتبر است.",
                    show_alert=True,
                )
                return

            if count not in QUESTION_COUNTS:
                await query.answer(
                    "تعداد انتخابی معتبر نیست.",
                    show_alert=True,
                )
                return

            setup["count"] = count

            await query.answer()
            await query.message.edit_text(
                "سؤال‌ها کجا ارسال شوند؟",
                reply_markup=delivery_keyboard(),
            )
            return

        if action == "delivery":
            if value not in ("private", "group"):
                await query.answer(
                    "روش ارسال نامعتبر است.",
                    show_alert=True,
                )
                return

            if not setup["mode"] or not setup["count"]:
                await query.answer(
                    "ابتدا تنظیمات بازی را کامل کن.",
                    show_alert=True,
                )
                return

            GAMES[chat_id] = {
                "owner_id": setup["owner_id"],
                "players": [user],
                "mode": setup["mode"],
                "question_count": setup["count"],
                "delivery": value,
                "progress": {user.id: 0},
                "used": {},
                "turn": 0,
                "current_user": None,
                "current_type": None,
                "current_question": None,
                "started": False,
            }

            SETUPS.pop(chat_id, None)
            game = GAMES[chat_id]

            await query.answer()
            await query.message.edit_text(
                "🎮 <b>بازی حقیقت و جرأت PULSE ساخته شد!</b>\n\n"
                f"سازنده: {mention(user)}\n"
                f"حالت: {MODE_NAMES[game['mode']]}\n"
                f"سؤال برای هر بازیکن: {game['question_count']}\n"
                f"روش ارسال: "
                f"{'خصوصی' if value == 'private' else 'داخل گروه'}\n"
                "حداکثر بازیکنان: ۱۰\n\n"
                "برای ورود به بازی دکمه پیوستن را بزنید.\n"
                "حداقل دو بازیکن برای شروع لازم است.",
                reply_markup=lobby_keyboard(),
                parse_mode="HTML",
            )
            return

    game = get_game(chat_id)

    if not game:
        await query.answer(
            "این بازی دیگر فعال نیست.",
            show_alert=True,
        )
        return

    if action == "join":
        if game["started"]:
            await query.answer(
                "بازی شروع شده است.",
                show_alert=True,
            )
            return

        if get_player(game, user.id):
            await query.answer(
                "قبلاً وارد بازی شده‌ای.",
                show_alert=True,
            )
            return

        if len(game["players"]) >= MAX_PLAYERS:
            await query.answer(
                "ظرفیت بازی تکمیل است.",
                show_alert=True,
            )
            return

        game["players"].append(user)
        game["progress"][user.id] = 0

        await query.answer("به بازی پیوستی!")
        await query.message.reply_text(
            f"✅ {mention(user)} وارد بازی شد.\n\n"
            f"<b>بازیکنان:</b>\n{roster_text(game)}",
            parse_mode="HTML",
        )
        return

    if action == "leave":
        if game["started"]:
            await query.answer(
                "بازی شروع شده و امکان خروج وجود ندارد.",
                show_alert=True,
            )
            return

        if user.id == game["owner_id"]:
            await query.answer(
                "سازنده باید بازی را لغو کند.",
                show_alert=True,
            )
            return

        player = get_player(game, user.id)
        if not player:
            await query.answer(
                "شما عضو بازی نیستی.",
                show_alert=True,
            )
            return

        game["players"].remove(player)
        game["progress"].pop(user.id, None)

        await query.answer("از بازی خارج شدی.")
        await query.message.reply_text(
            f"➖ {mention(user)} از بازی خارج شد.\n\n"
            f"<b>بازیکنان:</b>\n{roster_text(game)}",
            parse_mode="HTML",
        )
        return

    if action == "start":
        allowed = await is_manager(
            context,
            chat_id,
            user.id,
            game,
        )

        if not allowed:
            await query.answer(
                "فقط سازنده، ادمین گروه یا مالک ربات اجازه دارد.",
                show_alert=True,
            )
            return

        if game["started"]:
            await query.answer(
                "بازی قبلاً شروع شده است.",
                show_alert=True,
            )
            return

        if len(game["players"]) < 2:
            await query.answer(
                "برای شروع حداقل دو بازیکن لازم است.",
                show_alert=True,
            )
            return

        random.shuffle(game["players"])
        game["started"] = True
        game["turn"] = 0

        await query.answer("بازی شروع شد!")
        await query.message.reply_text("🚀 بازی شروع شد!")
        await show_turn(chat_id, context)
        return

    if action == "cancel":
        allowed = await is_manager(
            context,
            chat_id,
            user.id,
            game,
        )

        if not allowed:
            await query.answer(
                "فقط مدیران بازی می‌توانند آن را لغو کنند.",
                show_alert=True,
            )
            return

        GAMES.pop(chat_id, None)

        await query.answer("بازی لغو شد.")
        await query.message.reply_text(
            "❌ بازی حقیقت و جرأت لغو شد."
        )
        return

    if not game["started"]:
        await query.answer(
            "ابتدا بازی را شروع کنید.",
            show_alert=True,
        )
        return

    if action == "next":
        allowed = await is_manager(
            context,
            chat_id,
            user.id,
            game,
        )

        if not allowed:
            await query.answer(
                "این گزینه فقط برای مدیران بازی است.",
                show_alert=True,
            )
            return

        if game["current_user"] is None:
            await query.answer(
                "نوبت فعالی وجود ندارد.",
                show_alert=True,
            )
            return

        await query.answer("نوبت بعدی")
        await advance_turn(
            chat_id,
            context,
            skipped=True,
        )
        return

    if user.id != game["current_user"]:
        await query.answer(
            "این نوبت متعلق به شما نیست.",
            show_alert=True,
        )
        return

    player = get_player(game, user.id)

    if player is None:
        await query.answer(
            "بازیکن در این بازی پیدا نشد.",
            show_alert=True,
        )
        return

    if action in ("truth", "dare"):
        question_type = action
        key = (user.id, question_type)

        if key not in game["used"]:
            game["used"][key] = set()

        question = get_question(
            game["mode"],
            question_type,
            game["used"][key],
        )

        game["current_type"] = question_type
        game["current_question"] = question

        await query.answer()
        await send_question(
            chat_id,
            player,
            game,
            context,
        )
        return

    if action == "change":
        if not game["current_type"]:
            await query.answer(
                "ابتدا حقیقت یا جرأت را انتخاب کن.",
                show_alert=True,
            )
            return

        key = (user.id, game["current_type"])

        question = get_question(
            game["mode"],
            game["current_type"],
            game["used"][key],
        )

        game["current_question"] = question

        await query.answer("سؤال جدید")
        await send_question(
            chat_id,
            player,
            game,
            context,
        )
        return

    if action in ("done", "skip"):
        if not game["current_question"]:
            await query.answer(
                "هنوز سؤالی انتخاب نشده است.",
                show_alert=True,
            )
            return

        await query.answer(
            "ثبت شد." if action == "done" else "رد شد."
        )

        await advance_turn(
            chat_id,
            context,
            skipped=(action == "skip"),
        )
        return

    await query.answer(
        "دستور ناشناخته است.",
        show_alert=True,
    )


def register_handlers(application):
    application.add_handler(
        CommandHandler("truthdare", start_game)
    )

    application.add_handler(
        CallbackQueryHandler(
            game_callback,
            pattern=r"^td:",
        )
    )
    
