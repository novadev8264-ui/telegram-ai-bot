"""PULSE music search and playback.

Playback is intentionally limited to tracks returned by Jamendo's API.
Jamendo provides artist-authorized streams and per-track licensing metadata;
this module never substitutes an unrelated cover/remix when an exact match
cannot be established.
"""
import logging
import os
import re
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
JAMENDO_API = "https://api.jamendo.com/v3.0/tracks/"
VOICE_TIMEOUT = httpx.Timeout(90.0, connect=12.0)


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


def _results_keyboard(tracks):
    rows = []
    for index, track in enumerate(tracks):
        label = f"{index + 1}. {track['title']} — {track['artist']}"
        rows.append([InlineKeyboardButton(label[:60], callback_data=f"music_pick:{index}")])
    return InlineKeyboardMarkup(rows)


async def music_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    message = update.effective_message
    query = " ".join(context.args).strip()
    if not query:
        await message.reply_text("نام آهنگ یا خواننده را بعد از دستور بنویس. نمونه: /music Shadmehr")
        return
    await _search_and_show(update, context, query)


async def music_text_request(update: Update, context: ContextTypes.DEFAULT_TYPE):
    message = update.effective_message
    if not message or not message.text:
        return
    match = re.match(r"^\s*(?:پخش|آهنگ)\s+(.+?)\s*$", message.text, flags=re.IGNORECASE)
    if match:
        await _search_and_show(update, context, match.group(1))


async def _search_and_show(update, context, query):
    message = update.effective_message
    status = await message.reply_text("🔎 در حال جست‌وجوی آهنگ‌های قابل پخش...")
    try:
        tracks = await search_tracks(query)
    except RuntimeError as exc:
        if str(exc) == "JAMENDO_CLIENT_ID_NOT_CONFIGURED":
            await status.edit_text(
                "برای فعال شدن جست‌وجوی موسیقی، متغیر JAMENDO_CLIENT_ID باید در تنظیمات سرویس ثبت شود."
            )
        else:
            logger.exception("Music search configuration/provider error")
            await status.edit_text("جست‌وجوی موسیقی فعلاً انجام نشد. تنظیمات سرویس را بررسی کن.")
        return
    except (httpx.HTTPError, ValueError):
        logger.exception("Jamendo search failed")
        await status.edit_text("ارتباط با سرویس جست‌وجوی موسیقی برقرار نشد.")
        return

    if not tracks:
        await status.edit_text(
            "نتیجهٔ قابل پخش پیدا نشد. این جست‌وجو فعلاً از کاتالوگ مجاز Jamendo انجام می‌شود؛ "
            "آهنگ‌های تجاریِ دیگر لزوماً در این منبع موجود نیستند."
        )
        return

    context.user_data["music_search"] = {
        "chat_id": message.chat_id,
        "tracks": tracks,
        "requester_id": update.effective_user.id if update.effective_user else 0,
    }
    lines = ["🎵 نتیجه‌های پیدا شده؛ برای پخش یکی را انتخاب کن:", ""]
    for i, track in enumerate(tracks, 1):
        minutes, seconds = divmod(track["duration"], 60)
        lines.append(f"{i}. {track['title']} — {track['artist']} ({minutes}:{seconds:02d})")
    lines.extend(["", "توجه: این فهرست از کاتالوگ دارای مجوز پخش این سرویس است."])
    await status.edit_text("\n".join(lines), reply_markup=_results_keyboard(tracks))


async def music_pick_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    state = context.user_data.get("music_search")
    if not state or state.get("chat_id") != query.message.chat_id:
        await query.message.reply_text("این فهرست منقضی شده؛ دوباره جست‌وجو کن.")
        return
    try:
        index = int(query.data.split(":", 1)[1])
        track = state["tracks"][index]
    except (ValueError, IndexError, KeyError):
        await query.message.reply_text("این انتخاب معتبر نیست.")
        return

    # Any member may select a result; playback is for the group's voice chat.
    await query.edit_message_text(
        f"🎵 انتخاب شد: {track['title']} — {track['artist']}\n"
        "در حال اتصال به ویس‌چت و شروع پخش..."
    )
    try:
        await _request_voice_play(state["chat_id"], track)
    except httpx.HTTPStatusError as exc:
        logger.exception("Voice service rejected music playback: %s", exc.response.status_code)
        await query.message.reply_text(
            "پخش شروع نشد. مطمئن شو ویس‌چت گروه فعال است و اکانت پخش به آن دسترسی دارد."
        )
        return
    except (httpx.HTTPError, RuntimeError):
        logger.exception("Voice music playback request failed")
        await query.message.reply_text("سرویس پخش موسیقی در دسترس نیست؛ لاگ سرویس ویس را بررسی کن.")
        return

    license_text = track["license"] or "مجوز در اطلاعات نتیجه اعلام نشده"
    await query.message.reply_text(
        f"▶️ پخش شروع شد\n🎶 {track['title']} — {track['artist']}\n"
        f"💿 {track['album']}\nمجوز اثر: {license_text}"
    )


def register_music_handlers(application: Application):
    application.add_handler(CommandHandler("music", music_command))
    application.add_handler(
        MessageHandler(filters.TEXT & ~filters.COMMAND, music_text_request),
        group=1,
    )
    application.add_handler(
        CallbackQueryHandler(music_pick_callback, pattern=r"^music_pick:\d+$")
    )
