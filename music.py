"""PULSE music search and playback.

Playback is intentionally limited to tracks returned by Jamendo's API.
Jamendo provides artist-authorized streams and per-track licensing metadata;
this module never substitutes an unrelated cover/remix when an exact match
cannot be established.
"""
import asyncio
import html
import json
import logging
import os
import re
from pathlib import Path
from urllib.parse import quote

import httpx
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

logger = logging.getLogger("PULSE.MUSIC")
BOT_CREATOR_ID = int(os.getenv("BOT_CREATOR_ID", "7361198009"))
PLAYER_MEDIA_FILE = Path(os.getenv("PLAYER_MEDIA_CONFIG", str(Path(__file__).with_name("player_media.json"))))
MUSIC_PERMISSIONS_FILE = Path(os.getenv("MUSIC_PERMISSIONS_CONFIG", str(Path(__file__).with_name("music_permissions.json"))))


def _load_music_permissions():
    try:
        data = json.loads(MUSIC_PERMISSIONS_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError, TypeError):
        return {}


def _save_music_permissions(data):
    MUSIC_PERMISSIONS_FILE.parent.mkdir(parents=True, exist_ok=True)
    temporary = MUSIC_PERMISSIONS_FILE.with_suffix(MUSIC_PERMISSIONS_FILE.suffix + ".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    temporary.replace(MUSIC_PERMISSIONS_FILE)


def _load_player_media():
    try:
        data = json.loads(PLAYER_MEDIA_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError, TypeError):
        return {}


def _save_player_media(data):
    PLAYER_MEDIA_FILE.parent.mkdir(parents=True, exist_ok=True)
    temporary = PLAYER_MEDIA_FILE.with_suffix(PLAYER_MEDIA_FILE.suffix + ".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    temporary.replace(PLAYER_MEDIA_FILE)


def _get_player_media(context):
    if "player_media" not in context.application.bot_data:
        media = _load_player_media()
        # Migrate the previous single-media format without losing its saved file.
        if media.get("type") == "photo" and media.get("file_id"):
            media = {"photo_file_id": media["file_id"]}
        elif media.get("type") == "animation" and media.get("file_id"):
            media = {"animation_file_id": media["file_id"]}
        context.application.bot_data["player_media"] = media
    return context.application.bot_data["player_media"]


def _player_media_type(context):
    media = _get_player_media(context)
    if media.get("animation_file_id"):
        return "animation"
    if media.get("photo_file_id"):
        return "photo"
    return None


async def _send_player_panel(bot, chat_id, panel_text, keyboard, context):
    media = _get_player_media(context)
    # When both are configured, prefer the animated player artwork.
    if media.get("animation_file_id"):
        return await bot.send_animation(chat_id, media["animation_file_id"], caption=panel_text, parse_mode="HTML", reply_markup=keyboard)
    if media.get("photo_file_id"):
        return await bot.send_photo(chat_id, media["photo_file_id"], caption=panel_text, parse_mode="HTML", reply_markup=keyboard)
    return await bot.send_message(chat_id, panel_text, parse_mode="HTML", reply_markup=keyboard)


def _requester_html(track):
    user_id = track.get("requester_id")
    username = (track.get("requester_username") or "").strip().lstrip("@")
    display = f"@{username}" if username else str(track.get("requester") or "عضو گروه")
    escaped = html.escape(display)
    return f'<a href="tg://user?id={int(user_id)}">{escaped}</a>' if user_id else escaped


def _player_caption(track, play_type="خودکار", position=0):
    duration = max(1, int(track.get("duration") or 1))
    position = max(0, min(duration, int(position or 0)))
    mm, ss = divmod(position, 60)
    tm, ts = divmod(duration, 60)
    filled = min(20, int(20 * position / duration))
    bar = "━" * filled + "─" * (20 - filled)
    album = html.escape(str(track.get("album") or "تک‌آهنگ"))
    title = html.escape(str(track.get("title") or "آهنگ"))
    artist = html.escape(str(track.get("artist") or "هنرمند نامشخص"))
    return (
        "▪️ موزیک در حال پخش می‌باشد.\n"
        f"▪️ نوع پخش: از طریق {html.escape(play_type)}\n"
        "▪️ محل پخش: گروه\n"
        f"▪️ درخواست کننده: {_requester_html(track)}\n\n"
        f"🎵 {title} — {artist}\n"
        f"{mm:02d}:{ss:02d} {bar} {tm:02d}:{ts:02d}\n"
        f"💿 {album}"
    )

async def _music_user_allowed(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    """Group-local music permission: admins/creator plus explicitly promoted members."""
    chat = update.effective_chat
    user = update.effective_user
    if not chat or not user:
        return False
    if chat.type not in {"group", "supergroup"}:
        return False
    try:
        member = await context.bot.get_chat_member(chat.id, user.id)
        if member.status in {"creator", "administrator"}:
            return True
    except Exception:
        logger.exception("Could not verify Telegram group administrator")
        return False
    promoted = context.application.bot_data.get("music_promoted_users")
    if promoted is None:
        promoted = _load_music_permissions()
        context.application.bot_data["music_promoted_users"] = promoted
    return user.id in promoted.get(str(chat.id), [])


async def _music_group_owner(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    chat, user = update.effective_chat, update.effective_user
    if not chat or not user:
        return False
    try:
        member = await context.bot.get_chat_member(chat.id, user.id)
        return member.status == "creator"
    except Exception:
        logger.exception("Could not verify group creator")
        return False


async def _music_text_control(update: Update, context: ContextTypes.DEFAULT_TYPE, action: str):
    message = update.effective_message
    if not message:
        return
    if not await _music_user_allowed(update, context):
        await message.reply_text("⛔ اجازه استفاده از کنترل‌های موزیک را نداری.")
        return
    try:
        result = await _player_control_request(message.chat_id, action)
        if action == "pause":
            response = "⏸️ پخش با موفقیت مکث شد !"
        elif action == "resume":
            response = "▶️ پخش با موفقیت ازسرگیری شد !"
        else:
            response = "⏹️ پخش متوقف شد."
        await message.reply_text(response)
        if action == "stop":
            tasks = context.application.bot_data.setdefault("music_player_tasks", {})
            task = tasks.pop(message.chat_id, None)
            if task and not task.done():
                task.cancel()
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 404:
            await message.reply_text("▪️ رسانه درحال پخش نیست !")
        else:
            logger.exception("Text music control failed")
            await message.reply_text("❌ اجرای دستور ممکن نشد؛ سرویس ویس را بررسی کن.")
    except (httpx.HTTPError, RuntimeError):
        logger.exception("Text music control failed")
        await message.reply_text("❌ اجرای دستور ممکن نشد؛ سرویس ویس را بررسی کن.")


JAMENDO_API = "https://api.jamendo.com/v3.0/tracks/"
VOICE_TIMEOUT = httpx.Timeout(90.0, connect=12.0)



YOUTUBE_API = "https://www.googleapis.com/youtube/v3/search"


async def search_youtube(query: str):
    """Search public YouTube videos through the official YouTube Data API."""
    api_key = os.getenv("YOUTUBE_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("YOUTUBE_API_KEY_NOT_CONFIGURED")

    params = {
        "part": "snippet",
        "q": query,
        "type": "video",
        "maxResults": 8,
        "safeSearch": "strict",
        "key": api_key,
    }
    async with httpx.AsyncClient(timeout=VOICE_TIMEOUT, follow_redirects=True) as client:
        response = await client.get(YOUTUBE_API, params=params)
        response.raise_for_status()
        payload = response.json()

    videos = []
    for item in payload.get("items", []):
        video_id = (item.get("id") or {}).get("videoId")
        snippet = item.get("snippet") or {}
        if not video_id:
            continue
        videos.append({
            "title": str(snippet.get("title") or "بدون عنوان")[:100],
            "channel": str(snippet.get("channelTitle") or "کانال نامشخص")[:80],
            "url": f"https://www.youtube.com/watch?v={video_id}",
        })
    return videos


def _jamendo_client_id():
    return os.getenv("JAMENDO_CLIENT_ID", "").strip()


async def search_tracks(query: str):
    client_id = _jamendo_client_id()
    if not client_id:
        raise RuntimeError("JAMENDO_CLIENT_ID_NOT_CONFIGURED")

    params = {
        "client_id": client_id,
        "format": "json",
        "limit": 8,
        "namesearch": query,
        "audioformat": "mp32",
        "include": "musicinfo",
        "order": "relevance",
    }
    async with httpx.AsyncClient(timeout=VOICE_TIMEOUT, follow_redirects=True) as client:
        response = await client.get(JAMENDO_API, params=params)
        response.raise_for_status()
        payload = response.json()

    if payload.get("headers", {}).get("status") != "success":
        raise RuntimeError("JAMENDO_SEARCH_FAILED")

    tracks = []
    for item in payload.get("results", []):
        audio = item.get("audio")
        if not audio:
            continue
        tracks.append({
            "id": str(item.get("id", "")),
            "title": str(item.get("name", "بدون عنوان"))[:100],
            "artist": str(item.get("artist_name", "هنرمند نامشخص"))[:100],
            "album": str(item.get("album_name") or "تک‌آهنگ")[:80],
            "duration": max(1, int(item.get("duration") or 1)),
            "license": str(item.get("license_ccurl") or ""),
            "image": str(item.get("album_image") or item.get("image") or ""),
            "audio": audio,
        })
    return tracks


async def _request_voice_play(chat_id: int, track: dict):
    voice_url = os.getenv("VOICE_API_URL", "").strip().rstrip("/")
    voice_key = os.getenv("VOICE_API_KEY", "").strip()
    if not voice_url or not voice_key:
        raise RuntimeError("VOICE_SERVICE_NOT_CONFIGURED")

    async with httpx.AsyncClient(timeout=VOICE_TIMEOUT) as client:
        response = await client.post(
            f"{voice_url}/music/play",
            json={
                "chat_id": chat_id,
                "track_id": track["id"],
                "duration": track["duration"],
            },
            headers={"X-Voice-Key": voice_key},
        )
        response.raise_for_status()
        result = response.json()
    if result.get("ok") is not True:
        raise RuntimeError("VOICE_PLAYBACK_NOT_CONFIRMED")
    return result


def _results_keyboard(tracks, videos, query, chat_id=None, message_id=None):
    rows = []
    for index, track in enumerate(tracks):
        label = f"🎵 {index + 1}. {track['title']} — {track['artist']}"
        callback = f"music_pick:{chat_id}:{message_id}:{index}"
        rows.append([InlineKeyboardButton(label[:60], callback_data=callback)])
    for index, video in enumerate(videos, 1):
        label = f"▶️ یوتیوب {index}: {video['title']}"
        rows.append([InlineKeyboardButton(label[:60], url=video["url"])])
    # No Google Cloud/API key is needed to open YouTube's own search page.
    search_url = "https://www.youtube.com/results?search_query=" + quote(query, safe="")
    rows.append([InlineKeyboardButton("🔎 جست‌وجوی همین آهنگ در YouTube", url=search_url)])
    return InlineKeyboardMarkup(rows)

async def music_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    message = update.effective_message
    query = " ".join(context.args).strip()
    if not query:
        await message.reply_text("نام آهنگ یا خواننده را بعد از دستور بنویس. نمونه: /music Shadmehr")
        return
    await _search_and_show(update, context, query)


def _instagram_post_from_text(text: str):
    """Recognize public Instagram post/Reel links without scraping media."""
    from urllib.parse import urlsplit

    match = re.search(r"https?://(?:www\.)?instagram\.com/[^\s<>]+", text or "", flags=re.IGNORECASE)
    if not match:
        return None

    raw_url = match.group(0).rstrip(").,!?]}>")
    parsed = urlsplit(raw_url)
    if (parsed.hostname or "").lower() not in {"instagram.com", "www.instagram.com"}:
        return None

    parts = [part for part in parsed.path.split("/") if part]
    if len(parts) < 2:
        return None

    kind = parts[0].lower()
    labels = {"p": "پست اینستاگرام", "reel": "ریلز اینستاگرام", "tv": "ویدئوی IGTV"}
    if kind not in labels:
        return None

    shortcode = parts[1]
    if not re.fullmatch(r"[A-Za-z0-9_-]{3,}", shortcode):
        return None

    # Remove tracking query parameters and retain only the canonical public URL.
    return {
        "kind": labels[kind],
        "url": f"https://www.instagram.com/{kind}/{shortcode}/",
    }


def _player_media_file_id(message, expected):
    if not message:
        return None
    if expected == "photo" and message.photo:
        return message.photo[-1].file_id
    if expected == "animation":
        media = message.animation
        if not media and message.document:
            mime = (message.document.mime_type or "").lower()
            filename = (message.document.file_name or "").lower()
            if mime == "image/gif" or filename.endswith(".gif"):
                media = message.document
        return media.file_id if media else None
    return None


async def music_text_request(update: Update, context: ContextTypes.DEFAULT_TYPE):
    message = update.effective_message
    if not message or not message.text:
        return

    # Player artwork is configured in the group chat, never inside the voice call.
    command = message.text.strip()

    # Group-local permission management; only the group creator can grant/revoke.
    if command in {"ترفیع موزیک", "لغو مجوز موزیک"}:
        if not message.reply_to_message or not message.reply_to_message.from_user:
            await message.reply_text("روی پیام کاربر موردنظر ریپلای کن و دستور را بفرست.")
            return
        if not await _music_group_owner(update, context):
            await message.reply_text("⛔ فقط مالک گروه می‌تواند مجوز موزیک بدهد یا لغو کند.")
            return
        target_id = message.reply_to_message.from_user.id
        store = context.application.bot_data.get("music_promoted_users")
        if store is None:
            store = _load_music_permissions()
            context.application.bot_data["music_promoted_users"] = store
        key = str(message.chat_id)
        users = set(store.get(key, []))
        if command == "ترفیع موزیک":
            users.add(target_id)
            response = "✅ مجوز موزیک برای این کاربر در همین گروه فعال شد."
        else:
            users.discard(target_id)
            response = "✅ مجوز موزیک این کاربر در همین گروه لغو شد."
        store[key] = sorted(users)
        try:
            _save_music_permissions(store)
        except OSError:
            logger.exception("Could not persist group music permissions")
            await message.reply_text("❌ تغییر مجوز ذخیره نشد؛ مسیر ذخیره‌سازی میزبان را بررسی کن.")
            return
        await message.reply_text(response)
        return

    if command == "بستن پنل":
        state = context.application.bot_data.setdefault("music_player_state", {}).get(message.chat_id)
        if not state:
            await message.reply_text("▪️ پنل فعالی برای بستن وجود ندارد.")
            return
        task = context.application.bot_data.setdefault("music_player_tasks", {}).pop(message.chat_id, None)
        if task and not task.done():
            task.cancel()
        try:
            await context.bot.edit_message_reply_markup(chat_id=message.chat_id, message_id=state["panel_message_id"], reply_markup=None)
            await message.reply_text("✅ پنل بسته شد؛ پخش آهنگ ادامه دارد. برای نمایش دوباره بنویس «بازکردن پنل».")
        except Exception:
            logger.exception("Could not close player panel")
            await message.reply_text("❌ بستن پنل انجام نشد؛ ممکن است پیام پنل حذف شده باشد.")
        return

    if command == "بازکردن پنل":
        state = context.application.bot_data.setdefault("music_player_state", {}).get(message.chat_id)
        if not state:
            await message.reply_text("▪️ اطلاعات پنل فعالی موجود نیست؛ ابتدا یک آهنگ پخش کن.")
            return
        try:
            track = state["track"]
            panel = await _send_player_panel(context.bot, message.chat_id, state["panel_text"], _player_keyboard(message.chat_id), context)
            state["panel_message_id"] = panel.message_id
            tasks = context.application.bot_data.setdefault("music_player_tasks", {})
            old_task = tasks.get(message.chat_id)
            if old_task and not old_task.done():
                old_task.cancel()
            tasks[message.chat_id] = context.application.create_task(
                _player_progress_loop(context.bot, message.chat_id, panel.message_id, track, _player_media_type(context), context.application.bot_data.setdefault("music_eq_menu_open", {}))
            )
            await message.reply_text("✅ پنل دوباره نمایش داده شد؛ پخش بدون توقف ادامه دارد.")
        except Exception:
            logger.exception("Could not reopen player panel")
            await message.reply_text("❌ بازکردن پنل انجام نشد.")
        return

    text_controls = {
        "مکث": "pause", "ادامه": "resume",
        "توقف": "stop", "اتمام": "stop",
    }
    if command in text_controls:
        await _music_text_control(update, context, text_controls[command])
        return

    if command in {"پخش", "پخش ویدیو", "پخش فیلم"}:
        target = message.reply_to_message
        if not target:
            await message.reply_text("برای استفاده از این دستور، روی پیام آهنگ یا ویدیو ریپلای کن.")
            return
        if not await _music_user_allowed(update, context):
            await message.reply_text("⛔ اجازه پخش موزیک را نداری.")
            return

        # First support a search-result message, preserving the existing Jamendo flow.
        bindings = context.application.bot_data.setdefault("music_reply_tracks", {})
        track = bindings.get((message.chat_id, target.message_id))
        if command == "پخش" and track:
            await _start_track_from_message(update, context, track)
            return

        media_info = _telegram_media_info(target)
        if not media_info:
            await message.reply_text("❌ پیام ریپلای‌شده فایل صوتی یا ویدیویی قابل‌پخش ندارد.")
            return
        kind, media, filename, duration = media_info
        if command in {"پخش ویدیو", "پخش فیلم"} and kind != "video":
            await message.reply_text("❌ برای این دستور باید روی پیام یک ویدیو یا فیلم ریپلای کنی.")
            return
        if int(getattr(media, "file_size", 0) or 0) > MAX_TELEGRAM_MEDIA_BYTES:
            await message.reply_text("❌ حجم فایل بیشتر از سقف ۲۰ مگابایت است.")
            return

        status = await message.reply_text("📥 فایل دریافت شد؛ در حال آماده‌سازی پخش...")
        try:
            telegram_file = await context.bot.get_file(media.file_id)
            payload = bytes(await telegram_file.download_as_bytearray())
            if not payload or len(payload) > MAX_TELEGRAM_MEDIA_BYTES:
                raise RuntimeError("MEDIA_SIZE_INVALID")
            await telegram_media_request(
                message.chat_id, kind, filename,
                getattr(media, "mime_type", "") or "",
                payload, duration, audio_only=(kind == "video"),
            )
            label = "صدای ویدیو" if kind == "video" else "آهنگ"
            await status.edit_text(f"▶️ پخش {label} در ویس‌چت شروع شد.")
        except (httpx.HTTPError, RuntimeError):
            logger.exception("Reply-to-media playback failed")
            await status.edit_text("❌ پخش فایل انجام نشد؛ ویس‌چت گروه و اتصال اکانت مکمل را بررسی کن.")
        return
    if command in {"تنظیم عکس پلیر", "تنظیم گیف پلیر", "حذف عکس پلیر", "حذف گیف پلیر"}:
        user_id = update.effective_user.id if update.effective_user else 0
        if user_id != BOT_CREATOR_ID:
            await message.reply_text("⛔ فقط مالک اصلی ربات اجازه تغییر عکس و گیف پلیر را دارد.")
            return
        media_store = _get_player_media(context)
        target = message.reply_to_message
        if command.startswith("تنظیم "):
            expected = "photo" if command == "تنظیم عکس پلیر" else "animation"
            file_id = _player_media_file_id(target, expected) if target else None
            if file_id:
                media_store["animation_file_id" if expected == "animation" else "photo_file_id"] = file_id
                try:
                    _save_player_media(media_store)
                except OSError:
                    logger.exception("Could not persist player media settings")
                    await message.reply_text("❌ ذخیره تنظیمات پلیر انجام نشد؛ فضای ذخیره‌سازی میزبان را بررسی کن.")
                    return
                context.application.bot_data.setdefault("player_media_pending", {}).pop((message.chat_id, user_id), None)
                await message.reply_text("عکس پلیر تنظیم شد" if expected == "photo" else "گیف پلیر تنظیم شد")
                return
            if target:
                await message.reply_text("پیام ریپلای‌شده با نوع درخواستی مطابقت ندارد؛ برای عکس، عکس و برای گیف، GIF بفرست.")
                return
            context.application.bot_data.setdefault("player_media_pending", {})[(message.chat_id, user_id)] = expected
            await message.reply_text("حالا " + ("عکس" if expected == "photo" else "گیف") + " موردنظر را همین‌جا بفرست تا برای پنل پلیر ذخیره کنم.")
            return
        expected = "photo" if command == "حذف عکس پلیر" else "animation"
        media_key = "photo_file_id" if expected == "photo" else "animation_file_id"
        # Support files saved by older versions as well.
        has_media = bool(media_store.get(media_key)) or (media_store.get("type") == expected and media_store.get("file_id"))
        if not has_media:
            await message.reply_text("این نوع رسانه برای پلیر تنظیم نشده است.")
            return
        media_store.pop(media_key, None)
        if media_store.get("type") == expected:
            media_store.pop("type", None)
            media_store.pop("file_id", None)
        try:
            _save_player_media(media_store)
        except OSError:
            logger.exception("Could not persist player media settings")
            await message.reply_text("❌ حذف تنظیمات ذخیره نشد؛ فضای ذخیره‌سازی میزبان را بررسی کن.")
            return
        await message.reply_text("عکس پلیر حذف شد" if expected == "photo" else "گیف پلیر حذف شد")
        return

    instagram_post = _instagram_post_from_text(message.text)
    if instagram_post:
        keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton("📲 باز کردن پست اینستاگرام", url=instagram_post["url"])]
        ])
        await message.reply_text(
            f"🔗 لینک شناسایی شد: {instagram_post['kind']}\n\n"
            "این لینک را تشخیص دادم؛ اما اینستاگرام فایل پخش مستقیم در اختیار ربات نمی‌گذارد. "
            "بنابراین فعلاً می‌توانم لینک عمومی را باز کنم، نه اینکه بدون دسترسی رسمی و مجاز "
            "ویدئوی آن را داخل کال پخش کنم.",
            reply_markup=keyboard,
            disable_web_page_preview=True,
        )
        return

    match = re.match(r"^\s*(?:پخش|آهنگ)\s+(.+?)\s*$", message.text, flags=re.IGNORECASE)
    if match:
        await _search_and_show(update, context, match.group(1))



async def _start_track_from_message(update: Update, context: ContextTypes.DEFAULT_TYPE, track: dict):
    message = update.effective_message
    chat_id = message.chat_id
    try:
        await message.reply_text(f"⏳ در حال شروع پخش: {track['title']} — {track['artist']}")
        await _request_voice_play(chat_id, track)
    except (httpx.HTTPError, RuntimeError):
        logger.exception("Reply-to-play music playback failed")
        await message.reply_text("❌ پخش شروع نشد؛ ویس‌چت گروه و اتصال اکانت پخش را بررسی کن.")
        return
    minutes, seconds = divmod(track["duration"], 60)
    user = update.effective_user
    requester = user.full_name if user else "عضو گروه"
    track = {**track, "requester": requester, "requester_id": user.id if user else None,
             "requester_username": user.username if user else None, "play_type": "دستی"}
    panel_text = _player_caption(track, play_type="دستی", position=0)
    tasks = context.application.bot_data.setdefault("music_player_tasks", {})
    old_task = tasks.get(chat_id)
    if old_task and not old_task.done():
        old_task.cancel()
    try:
        panel = await _send_player_panel(context.bot, chat_id, panel_text, _player_keyboard(chat_id), context)
        panel_media_type = _player_media_type(context)
    except Exception:
        logger.exception("Could not send player media panel; falling back to text")
        panel = await message.reply_text(panel_text, parse_mode="HTML", reply_markup=_player_keyboard(chat_id))
        panel_media_type = None
    player_state = context.application.bot_data.setdefault("music_player_state", {})
    player_state[chat_id] = {
        "track": track,
        "panel_text": panel_text,
        "media_type": panel_media_type,
        "panel_message_id": panel.message_id,
    }
    tasks[chat_id] = context.application.create_task(
        _player_progress_loop(context.bot, chat_id, panel.message_id,
                              track, panel_media_type, context.application.bot_data.setdefault("music_eq_menu_open", {}))
    )
    await message.reply_text("▶️ پخش آهنگ در ویس‌چت شروع شد.")


async def _search_and_show(update, context, query):
    message = update.effective_message
    status = await message.reply_text("🔎 در حال جست‌وجو در YouTube و منابع موسیقی مجاز...")
    tracks = []
    videos = []
    errors = []

    try:
        tracks = await search_tracks(query)
    except RuntimeError as exc:
        errors.append(str(exc))
    except (httpx.HTTPError, ValueError):
        logger.exception("Jamendo search failed")
        errors.append("JAMENDO_SEARCH_FAILED")

    try:
        videos = await search_youtube(query)
    except RuntimeError as exc:
        errors.append(str(exc))
    except (httpx.HTTPError, ValueError):
        logger.exception("YouTube search failed")
        errors.append("YOUTUBE_SEARCH_FAILED")

    if not tracks and not videos:
        if "YOUTUBE_API_KEY_NOT_CONFIGURED" in errors:
            await status.edit_text(
                "جست‌وجوی خودکار YouTube با API نیازمند کلید است؛ اما می‌توانی بدون کارت و بدون کلید، "
                "از دکمهٔ جست‌وجوی YouTube استفاده کنی.",
                reply_markup=_results_keyboard([], [], query),
            )
        elif "JAMENDO_CLIENT_ID_NOT_CONFIGURED" in errors:
            await status.edit_text(
                "منبع پخش مجاز هنوز تنظیم نشده است. جست‌وجوی YouTube را می‌توانی از دکمهٔ زیر باز کنی؛ "
                "برای پخش در ویس‌چت، منبع صوتی مجاز هم لازم است.",
                reply_markup=_results_keyboard([], [], query),
            )
        else:
            await status.edit_text(
                "فعلاً نتیجهٔ خودکار دریافت نشد. جست‌وجوی YouTube را از دکمهٔ زیر باز کن.",
                reply_markup=_results_keyboard([], [], query),
            )
        return

    searches = context.application.bot_data.setdefault("music_searches", {})
    searches[(message.chat_id, status.message_id)] = {
        "chat_id": message.chat_id,
        "message_id": status.message_id,
        "tracks": tracks,
        "requester_id": update.effective_user.id if update.effective_user else 0,
    }

    reply_tracks = context.application.bot_data.setdefault("music_reply_tracks", {})
    lines = ["🔎 نتیجه‌های جست‌وجو:", ""]
    if tracks:
        lines.append("🎵 برای پخش هر آهنگ، روی پیام همان آهنگ ریپلای کن و فقط بنویس «پخش».")
        await status.edit_text("\n".join(lines))
        for i, track in enumerate(tracks, 1):
            minutes, seconds = divmod(track["duration"], 60)
            result_message = await message.reply_text(
                f"🎵 {i}. {track['title']} — {track['artist']} ({minutes}:{seconds:02d})"
            )
            reply_tracks[(message.chat_id, result_message.message_id)] = dict(track)
    else:
        await status.edit_text("🔎 نتیجهٔ قابل‌پخش پیدا نشد.")
    if videos:
        video_lines = ["▶️ ویدئوهای YouTube (برای تماشا):"]
        video_lines.extend(f"{i}. {video['title']} — {video['channel']}" for i, video in enumerate(videos, 1))
        await message.reply_text("\n".join(video_lines), reply_markup=_results_keyboard([], videos, query))

def _player_keyboard(chat_id: int, paused: bool = False, muted: bool = False,
                     speed: float = 1.0, eq: str = "flat", eq_open: bool = False):
    eq_labels = {"flat": "عادی", "bass": "بیس", "vocal": "صدا", "treble": "زیر"}
    rows = [
        [InlineKeyboardButton("▶️ ادامه" if paused else "⏸ مکث", callback_data=f"player:{chat_id}:resume" if paused else f"player:{chat_id}:pause"),
         InlineKeyboardButton("⏹ توقف", callback_data=f"player:{chat_id}:stop")],
        [InlineKeyboardButton("⏪ ۶۰", callback_data=f"player:{chat_id}:seek_back_60"),
         InlineKeyboardButton("⏪ ۳۰", callback_data=f"player:{chat_id}:seek_back"),
         InlineKeyboardButton("۳۰ ⏩", callback_data=f"player:{chat_id}:seek_forward"),
         InlineKeyboardButton("۶۰ ⏩", callback_data=f"player:{chat_id}:seek_forward_60")],
        [InlineKeyboardButton("+", callback_data=f"player:{chat_id}:volume_up"),
         InlineKeyboardButton("🔕 بی‌صدا" if not muted else "🔔 باصدا", callback_data=f"player:{chat_id}:mute" if not muted else f"player:{chat_id}:unmute"),
         InlineKeyboardButton("−", callback_data=f"player:{chat_id}:volume_down")],
        [InlineKeyboardButton("🐢 −", callback_data=f"player:{chat_id}:speed_down"),
         InlineKeyboardButton(f"سرعت\n⚡ {float(speed):.1f}x", callback_data=f"player:{chat_id}:speed_info"),
         InlineKeyboardButton("🐇 +", callback_data=f"player:{chat_id}:speed_up")],
        [InlineKeyboardButton(f"🎚 اکولایزر : {eq_labels.get(eq, 'عادی')}", callback_data=f"player:{chat_id}:eq_menu")],
    ]
    if eq_open:
        rows.append([InlineKeyboardButton("بیس", callback_data=f"player:{chat_id}:eq_bass"),
                     InlineKeyboardButton("صدا", callback_data=f"player:{chat_id}:eq_vocal"),
                     InlineKeyboardButton("زیر", callback_data=f"player:{chat_id}:eq_treble"),
                     InlineKeyboardButton("عادی", callback_data=f"player:{chat_id}:eq_flat")])
    rows.append([InlineKeyboardButton("🔽 بستن پنل", callback_data=f"player:{chat_id}:close")])
    return InlineKeyboardMarkup(rows)


async def _player_control_request(chat_id: int, action: str):
    voice_url = os.getenv("VOICE_API_URL", "").strip().rstrip("/")
    voice_key = os.getenv("VOICE_API_KEY", "").strip()
    if not voice_url or not voice_key:
        raise RuntimeError("VOICE_SERVICE_NOT_CONFIGURED")
    async with httpx.AsyncClient(timeout=httpx.Timeout(20.0, connect=8.0)) as client:
        response = await client.post(
            f"{voice_url}/music/control",
            json={"chat_id": chat_id, "action": action},
            headers={"X-Voice-Key": voice_key},
        )
        response.raise_for_status()
        result = response.json()
    if result.get("ok") is not True:
        raise RuntimeError("MUSIC_CONTROL_NOT_CONFIRMED")
    return result


async def _player_progress_loop(bot, chat_id: int, message_id: int, track: dict, media_type=None, eq_menu_state=None):
    duration = max(1, int(track.get("duration") or 1))
    while True:
        await asyncio.sleep(10)
        try:
            result = await _player_control_request(chat_id, "status")
            position = max(0, min(duration, int(result.get("position") or 0)))
            paused = bool(result.get("paused", False))
            muted = bool(result.get("muted", False))
            filled = min(20, int(20 * position / duration))
            bar = "━" * filled + "─" * (20 - filled)
            mm, ss = divmod(position, 60)
            tm, ts = divmod(duration, 60)
            panel = _player_caption(track, play_type=track.get("play_type", "خودکار"), position=position)
            if media_type in {"photo", "animation"}:
                await bot.edit_message_caption(
                    chat_id=chat_id,
                    message_id=message_id,
                    caption=panel,
                    parse_mode="HTML",
                    reply_markup=_player_keyboard(chat_id, paused, muted, result.get("speed", 1.0), result.get("eq", "flat"), bool(eq_menu_state and eq_menu_state.get(chat_id, False))),
                )
            else:
                await bot.edit_message_text(
                    chat_id=chat_id,
                    message_id=message_id,
                    text=panel,
                    parse_mode="HTML",
                    reply_markup=_player_keyboard(chat_id, paused, muted, result.get("speed", 1.0), result.get("eq", "flat"), bool(eq_menu_state and eq_menu_state.get(chat_id, False))),
                )
        except Exception as exc:
            # The panel may have been closed/deleted; stop updating without stopping playback.
            logger.debug("Player panel update stopped: %s", type(exc).__name__)
            return


async def player_control_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    try:
        _, raw_chat_id, action = query.data.split(":", 2)
        chat_id = int(raw_chat_id)
        if not query.message or query.message.chat_id != chat_id:
            raise ValueError("chat mismatch")
        if not await _music_user_allowed(update, context):
            await query.answer("اجازه کنترل موزیک را نداری.", show_alert=True)
            return
        if action == "close":
            tasks = context.application.bot_data.setdefault("music_player_tasks", {})
            old_task = tasks.pop(chat_id, None)
            if old_task and not old_task.done():
                old_task.cancel()
            await query.answer("پنل بسته شد؛ پخش آهنگ ادامه دارد.")
            await query.edit_message_reply_markup(reply_markup=None)
            return
        if action == "speed_info":
            status = await _player_control_request(chat_id, "status")
            await query.answer(f"سرعت فعلی: {float(status.get('speed', 1.0)):.1f}x")
            return
        if action == "eq_menu":
            await query.answer()
            status = await _player_control_request(chat_id, "status")
            opened = context.application.bot_data.setdefault("music_eq_menu_open", {})
            opened[chat_id] = not opened.get(chat_id, False)
            await query.edit_message_reply_markup(reply_markup=_player_keyboard(
                chat_id, bool(status.get("paused")), bool(status.get("muted")),
                status.get("speed", 1.0), status.get("eq", "flat"), opened[chat_id]
            ))
            return
        await query.answer()
        result = await _player_control_request(chat_id, action)
        if action == "pause":
            response = "⏸ موسیقی مکث شد."
        elif action == "resume":
            response = "▶️ پخش موسیقی ادامه پیدا کرد."
        elif action == "stop":
            tasks = context.application.bot_data.setdefault("music_player_tasks", {})
            old_task = tasks.pop(chat_id, None)
            if old_task and not old_task.done():
                old_task.cancel()
            if query.message.photo or query.message.animation:
                await query.edit_message_caption(
                    caption="⏹ پخش موسیقی متوقف شد.",
                    reply_markup=None,
                )
            else:
                await query.edit_message_text(
                    "⏹ پخش موسیقی متوقف شد.",
                    reply_markup=None,
                )
            return
        elif action == "volume_up":
            response = f"🔊 میزان صدا: {result.get('volume', '—')}٪"
        elif action == "volume_down":
            response = f"🔉 میزان صدا: {result.get('volume', '—')}٪"
        elif action == "mute":
            response = "🔕 صدا بی‌صدا شد."
        elif action == "unmute":
            response = "🔔 صدا دوباره وصل شد."
        elif action in {"seek_back", "seek_back_60"}:
            seconds = 60 if action.endswith("_60") else 30
            response = f"⏪ {seconds} ثانیه به عقب رفت."
        elif action in {"seek_forward", "seek_forward_60"}:
            seconds = 60 if action.endswith("_60") else 30
            response = f"⏩ {seconds} ثانیه جلو رفت."
        elif action == "speed_up":
            response = f"🐇 سرعت: {result.get('speed', '—')}x"
        elif action == "speed_down":
            response = f"🐢 سرعت: {result.get('speed', '—')}x"
        elif action.startswith("eq_"):
            labels = {"eq_flat": "عادی", "eq_bass": "بیس", "eq_treble": "زیر", "eq_vocal": "صدا"}
            response = f"🎚 اکولایزر: {labels[action]}"
            context.application.bot_data.setdefault("music_eq_menu_open", {})[chat_id] = False
        else:
            return
        status = await _player_control_request(chat_id, "status")
        opened = context.application.bot_data.setdefault("music_eq_menu_open", {})
        await query.edit_message_reply_markup(reply_markup=_player_keyboard(
            chat_id, bool(status.get("paused")), bool(status.get("muted")),
            status.get("speed", 1.0), status.get("eq", "flat"), opened.get(chat_id, False)
        ))
        await query.message.reply_text(response)
    except (ValueError, httpx.HTTPError, RuntimeError):
        logger.exception("Player button failed")
        if query.message:
            await query.message.reply_text("❌ اجرای این کنترل انجام نشد؛ وضعیت سرویس ویس را بررسی کن.")


def _selected_track_keyboard(chat_id: int, message_id: int, index: int):
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("▶️ پخش", callback_data=f"music_start:{chat_id}:{message_id}:{index}")]
    ])


async def music_pick_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Select a result only; actual playback requires the explicit Play button."""
    query = update.callback_query
    try:
        _, raw_chat_id, raw_message_id, raw_index = query.data.split(":", 3)
        chat_id, message_id, index = int(raw_chat_id), int(raw_message_id), int(raw_index)
    except (ValueError, TypeError):
        await query.answer("این دکمه معتبر نیست؛ دوباره جست‌وجو کن.", show_alert=True)
        return
    if not query.message or query.message.chat_id != chat_id or query.message.message_id != message_id:
        await query.answer("این دکمه متعلق به گروه یا فهرست دیگری است.", show_alert=True)
        return
    searches = context.application.bot_data.setdefault("music_searches", {})
    state = searches.get((chat_id, message_id))
    if not state or state.get("chat_id") != chat_id:
        await query.answer("این فهرست منقضی شده؛ دوباره جست‌وجو کن.", show_alert=True)
        return
    try:
        track = state["tracks"][index]
    except (IndexError, KeyError, TypeError):
        await query.answer("این انتخاب معتبر نیست.", show_alert=True)
        return
    await query.answer("آهنگ انتخاب شد؛ برای شروع روی دکمه پخش بزن.")
    await query.edit_message_text(
        f"🎵 آهنگ انتخاب شد: {track['title']} — {track['artist']}\n"
        "برای شروع پخش در ویس‌چت، دکمه زیر را بزن.",
        reply_markup=_selected_track_keyboard(chat_id, message_id, index),
    )


async def music_start_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Play only after the explicit Play button is pressed."""
    query = update.callback_query
    try:
        _, raw_chat_id, raw_message_id, raw_index = query.data.split(":", 3)
        chat_id, message_id, index = int(raw_chat_id), int(raw_message_id), int(raw_index)
    except (ValueError, TypeError):
        await query.answer("درخواست پخش معتبر نیست.", show_alert=True)
        return
    if not query.message or query.message.chat_id != chat_id or query.message.message_id != message_id:
        await query.answer("این دکمه متعلق به گروه یا فهرست دیگری است.", show_alert=True)
        return
    searches = context.application.bot_data.setdefault("music_searches", {})
    state = searches.get((chat_id, message_id))
    if not state or state.get("chat_id") != chat_id:
        await query.answer("فهرست آهنگ منقضی شده؛ دوباره جست‌وجو کن.", show_alert=True)
        return
    try:
        track = state["tracks"][index]
    except (IndexError, KeyError, TypeError):
        await query.answer("این آهنگ معتبر نیست.", show_alert=True)
        return
    if not await _music_user_allowed(update, context):
        await query.answer("اجازه پخش موزیک را نداری.", show_alert=True)
        return
    await query.answer("درخواست پخش دریافت شد.")
    await query.edit_message_text(f"⏳ در حال شروع پخش: {track['title']} — {track['artist']}")
    try:
        await _request_voice_play(chat_id, track)
    except httpx.HTTPStatusError as exc:
        logger.exception("Voice service rejected music playback: %s", exc.response.status_code)
        await query.message.reply_text("❌ پخش شروع نشد؛ ویس‌چت گروه و دسترسی اکانت پخش را بررسی کن.")
        return
    except (httpx.HTTPError, RuntimeError):
        logger.exception("Voice music playback request failed")
        await query.message.reply_text("❌ سرویس پخش موسیقی در دسترس نیست؛ لاگ سرویس ویس را بررسی کن.")
        return
    license_text = track["license"] or "مجوز در اطلاعات نتیجه اعلام نشده"
    minutes, seconds = divmod(track["duration"], 60)
    requester_user = query.from_user
    track = {**track, "requester": requester_user.full_name,
             "requester_id": requester_user.id,
             "requester_username": requester_user.username,
             "play_type": "خودکار"}
    panel_text = _player_caption(track, play_type="خودکار", position=0)
    searches.pop((chat_id, message_id), None)
    tasks = context.application.bot_data.setdefault("music_player_tasks", {})
    old_task = tasks.get(chat_id)
    if old_task and not old_task.done():
        old_task.cancel()
    try:
        panel = await _send_player_panel(
            context.bot, chat_id, panel_text, _player_keyboard(chat_id), context
        )
    except Exception:
        logger.exception("Could not send media player panel; falling back to text")
        panel = await query.message.reply_text(panel_text, parse_mode="HTML", reply_markup=_player_keyboard(chat_id))
        panel_media_type = None
    else:
        panel_media_type = _player_media_type(context)
    tasks[chat_id] = context.application.create_task(
        _player_progress_loop(
            context.bot, chat_id, panel.message_id,
            track,
            panel_media_type,
            context.application.bot_data.setdefault("music_eq_menu_open", {}),
        )
    )


MAX_TELEGRAM_MEDIA_BYTES = 20 * 1024 * 1024
ALLOWED_AUDIO_EXTENSIONS = {".mp3", ".m4a", ".aac", ".ogg", ".oga", ".opus", ".wav", ".flac", ".webm"}
ALLOWED_VIDEO_EXTENSIONS = {".mp4", ".m4v", ".mov", ".mkv", ".webm"}


def _telegram_media_info(message):
    """Return (kind, Telegram file object, safe filename, duration) for supported uploads."""
    media = None
    kind = None
    if message.audio:
        media, kind = message.audio, "audio"
    elif message.voice:
        media, kind = message.voice, "audio"
    elif message.video:
        media, kind = message.video, "video"
    elif message.video_note:
        media, kind = message.video_note, "video"
    elif message.document:
        media = message.document
        mime = (media.mime_type or "").lower()
        if mime.startswith("audio/"):
            kind = "audio"
        elif mime.startswith("video/"):
            kind = "video"
        else:
            return None
    if not media:
        return None

    original = getattr(media, "file_name", None) or ("upload.mp4" if kind == "video" else "upload.mp3")
    extension = os.path.splitext(original)[1].lower()
    allowed = ALLOWED_VIDEO_EXTENSIONS if kind == "video" else ALLOWED_AUDIO_EXTENSIONS
    if extension not in allowed:
        mime = (getattr(media, "mime_type", None) or "").lower()
        inferred = {
            "audio/mpeg": ".mp3", "audio/mp4": ".m4a", "audio/aac": ".aac",
            "audio/ogg": ".ogg", "audio/opus": ".opus", "audio/wav": ".wav",
            "audio/x-wav": ".wav", "audio/flac": ".flac", "video/mp4": ".mp4",
            "video/quicktime": ".mov", "video/webm": ".webm", "video/x-matroska": ".mkv",
        }.get(mime)
        extension = inferred if inferred in allowed else None
    if not extension:
        return None
    duration = int(getattr(media, "duration", 0) or 0)
    return kind, media, f"telegram_upload{extension}", duration


async def telegram_media_request(chat_id: int, kind: str, filename: str, mime_type: str, data: bytes, duration: int, audio_only: bool = False):
    voice_url = os.getenv("VOICE_API_URL", "").strip().rstrip("/")
    voice_key = os.getenv("VOICE_API_KEY", "").strip()
    if not voice_url or not voice_key:
        raise RuntimeError("VOICE_SERVICE_NOT_CONFIGURED")
    headers = {
        "X-Voice-Key": voice_key,
        "X-Chat-ID": str(chat_id),
        "X-Media-Kind": kind,
        "X-Media-Filename": filename,
        "X-Media-Content-Type": mime_type or "application/octet-stream",
        "X-Media-Duration": str(max(0, min(duration, 1800))),
        "X-Media-Audio-Only": "true" if audio_only else "false",
        "Content-Type": "application/octet-stream",
    }
    async with httpx.AsyncClient(timeout=VOICE_TIMEOUT) as client:
        response = await client.post(f"{voice_url}/media/play", content=data, headers=headers)
        response.raise_for_status()
        result = response.json()
    if result.get("ok") is not True:
        raise RuntimeError("VOICE_PLAYBACK_NOT_CONFIRMED")
    return result


async def telegram_media_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Prepare uploaded media; do not play it until the user presses Play."""
    message = update.effective_message
    if not message or not message.chat or message.chat.type not in {"group", "supergroup"}:
        return
    # If the owner just requested new player artwork, consume the next matching upload.
    user = update.effective_user
    pending_settings = context.application.bot_data.setdefault("player_media_pending", {})
    pending_key = (message.chat_id, user.id if user else 0)
    expected = pending_settings.get(pending_key)
    if expected and user and user.id == BOT_CREATOR_ID:
        file_id = _player_media_file_id(message, expected)
        if file_id:
            media_store = _get_player_media(context)
            media_store["animation_file_id" if expected == "animation" else "photo_file_id"] = file_id
            try:
                _save_player_media(media_store)
            except OSError:
                logger.exception("Could not persist player media settings")
                await message.reply_text("❌ ذخیره تنظیمات پلیر انجام نشد؛ فضای ذخیره‌سازی میزبان را بررسی کن.")
                return
            pending_settings.pop(pending_key, None)
            await message.reply_text("عکس پلیر تنظیم شد" if expected == "photo" else "گیف پلیر تنظیم شد")
            return

    info = _telegram_media_info(message)
    if not info:
        return
    kind, media, filename, duration = info
    if int(getattr(media, "file_size", 0) or 0) > MAX_TELEGRAM_MEDIA_BYTES:
        await message.reply_text("حجم فایل بیشتر از سقف ۲۰ مگابایت است؛ لطفاً فایل کوچک‌تری بفرست.")
        return
    status = await message.reply_text("📥 فایل دریافت شد؛ برای پخش در ویس‌چت باید دکمهٔ «▶️ پخش» را بزنی.")
    try:
        telegram_file = await context.bot.get_file(media.file_id)
        payload = bytes(await telegram_file.download_as_bytearray())
        if not payload or len(payload) > MAX_TELEGRAM_MEDIA_BYTES:
            raise RuntimeError("MEDIA_SIZE_INVALID")
        pending = context.application.bot_data.setdefault("pending_media", {})
        while len(pending) >= 5:
            pending.pop(next(iter(pending)))
        pending[(message.chat_id, status.message_id)] = {
            "chat_id": message.chat_id, "kind": kind, "filename": filename,
            "mime_type": getattr(media, "mime_type", "") or "",
            "payload": payload, "duration": duration,
        }
        keyboard = InlineKeyboardMarkup([[
            InlineKeyboardButton("▶️ پخش", callback_data=f"uploaded_start:{message.chat_id}:{status.message_id}")
        ]])
        await status.edit_text(
            f"🎵 فایل آمادهٔ پخش است: {filename}\n"
            "تا وقتی روی دکمهٔ «▶️ پخش» نزنی، صدایی در ویس‌چت پخش نمی‌شود.",
            reply_markup=keyboard,
        )
    except Exception:
        logger.exception("Telegram media preparation failed")
        await status.edit_text("❌ آماده‌سازی فایل انجام نشد؛ دوباره فایل را ارسال کن.")


async def uploaded_media_start_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    try:
        _, raw_chat_id, raw_message_id = query.data.split(":", 2)
        chat_id, message_id = int(raw_chat_id), int(raw_message_id)
    except (ValueError, TypeError):
        await query.answer("درخواست پخش معتبر نیست.", show_alert=True)
        return
    if not query.message or query.message.chat_id != chat_id or query.message.message_id != message_id:
        await query.answer("این دکمه متعلق به گروه یا فایل دیگری است.", show_alert=True)
        return
    if not await _music_user_allowed(update, context):
        await query.answer("اجازه پخش موزیک را نداری.", show_alert=True)
        return
    pending = context.application.bot_data.setdefault("pending_media", {})
    item = pending.get((chat_id, message_id))
    if not item:
        await query.answer("فایل آماده‌شده منقضی شده؛ دوباره آن را ارسال کن.", show_alert=True)
        return
    await query.answer("درخواست پخش دریافت شد.")
    await query.edit_message_text("⏳ با درخواست شما، پخش فایل در ویس‌چت در حال شروع است...")
    try:
        await telegram_media_request(chat_id, item["kind"], item["filename"], item["mime_type"],
                                     item["payload"], item["duration"])
        pending.pop((chat_id, message_id), None)
        await query.message.reply_text("▶️ پخش فایل در ویس‌چت شروع شد.")
    except (httpx.HTTPError, RuntimeError):
        logger.exception("Explicit uploaded-media playback failed")
        await query.message.reply_text("❌ پخش فایل انجام نشد؛ ویس‌چت و اتصال اکانت مکمل را بررسی کن.")


def register_music_handlers(application: Application):
    application.add_handler(CommandHandler("music", music_command))
    application.add_handler(
        MessageHandler(filters.PHOTO | filters.ANIMATION | filters.AUDIO | filters.VOICE | filters.VIDEO | filters.Document.ALL, telegram_media_message),
        group=0,
    )
    application.add_handler(
        MessageHandler(filters.TEXT & ~filters.COMMAND, music_text_request),
        group=1,
    )
    application.add_handler(
        CallbackQueryHandler(music_pick_callback, pattern=r"^music_pick:-?\d+:\d+:\d+$")
    )
    application.add_handler(
        CallbackQueryHandler(music_start_callback, pattern=r"^music_start:-?\d+:\d+:\d+$")
    )
    application.add_handler(
        CallbackQueryHandler(uploaded_media_start_callback, pattern=r"^uploaded_start:-?\d+:\d+$")
    )
    application.add_handler(
        CallbackQueryHandler(
            player_control_callback,
            pattern=r"^player:-?\d+:(pause|resume|stop|volume_up|volume_down|mute|unmute|seek_back|seek_back_60|seek_forward|seek_forward_60|speed_up|speed_down|speed_info|eq_menu|eq_flat|eq_bass|eq_treble|eq_vocal|close)$",
        )
    )
