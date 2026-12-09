import asyncio
import logging
import os
from pathlib import Path

from telethon import TelegramClient
from telethon.sessions import StringSession
from pytgcalls import PyTgCalls
from pytgcalls.types import MediaStream

logger = logging.getLogger("PULSE.voice")

_client = None
_calls = None
_start_lock = asyncio.Lock()
_play_lock = asyncio.Lock()


async def start_voice_client():
    """Connect the personal PULSE Telegram account and start PyTgCalls."""
    global _client, _calls

    async with _start_lock:
        if _client is not None and _calls is not None:
            return

        api_id = os.getenv("API_ID", "").strip()
        api_hash = os.getenv("API_HASH", "").strip()
        session = os.getenv("PULSE_SESSION", "").strip()

        if not api_id or not api_hash or not session:
            raise RuntimeError(
                "API_ID, API_HASH and PULSE_SESSION must be set in Railway"
            )

        client = TelegramClient(
            StringSession(session),
            int(api_id),
            api_hash,
        )

        try:
            await client.start()
            if not await client.is_user_authorized():
                raise RuntimeError("PULSE Telegram user session is not authorized")

            me = await client.get_me()
            calls = PyTgCalls(client)
            await calls.start()

            _client = client
            _calls = calls

            logger.info(
                "PULSE personal account connected: id=%s username=%s",
                me.id,
                me.username or "(no username)",
            )
        except Exception:
            try:
                await client.disconnect()
            except Exception:
                logger.exception("Error disconnecting failed Telegram client")
            raise


async def play_in_voice_chat(chat_id: int, audio_path: str):
    """Join an already-active group voice chat and play the audio there.

    PyTgCalls joins the active group call when play() is invoked. The bot
    account itself does not upload the generated MP3 to the group chat.
    """
    if _calls is None:
        raise RuntimeError(
            "PULSE personal voice account is not connected; check Railway logs"
        )

    path = Path(audio_path)
    if not path.is_file():
        raise FileNotFoundError(f"Audio file not found: {path}")

    async with _play_lock:
        logger.info("Trying to join/play in Telegram voice chat %s", chat_id)
        await _calls.play(
            int(chat_id),
            MediaStream(
                str(path),
                video_flags=MediaStream.Flags.IGNORE,
            ),
        )
        logger.info("PULSE account joined voice chat and playback started: %s", chat_id)


async def stop_voice_client():
    global _client, _calls

    async with _start_lock:
        # PyTgCalls 3.0.1 is stopped by disconnecting its underlying
        # Telethon client; it does not expose a public stop() method.
        _calls = None

        if _client is not None:
            try:
                await _client.disconnect()
            finally:
                _client = None

        logger.info("PULSE personal voice account disconnected")
      
