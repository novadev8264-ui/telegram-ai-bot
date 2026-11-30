
import asyncio
import logging
import os

from telethon import TelegramClient
from telethon.sessions import StringSession
from pytgcalls import PyTgCalls

logger = logging.getLogger("PULSE.voice")

_client = None
_calls = None
_lock = asyncio.Lock()
_started = False


async def start_voice_client():
    """Start the PULSE user account and Telegram calls client."""
    global _client, _calls, _started

    async with _lock:
        if _started:
            return

        api_id = os.getenv("API_ID")
        api_hash = os.getenv("API_HASH")
        session = os.getenv("PULSE_SESSION")

        if not all((api_id, api_hash, session)):
            raise RuntimeError(
                "API_ID, API_HASH and PULSE_SESSION must be set"
            )

        _client = TelegramClient(
            StringSession(session),
            int(api_id),
            api_hash,
        )

        await _client.start()

        _calls = PyTgCalls(_client)
        await _calls.start()

        _started = True
        logger.info("PULSE voice account started")


async def play_in_voice_chat(chat_id: int, audio_path: str):
    """Play an audio file in the group's active voice chat."""
    if not _started or _calls is None:
        raise RuntimeError("PULSE voice client is not started")

    await _calls.play(chat_id, audio_path)


async def stop_voice_client():
    """Stop the voice client cleanly."""
    global _client, _calls, _started

    async with _lock:
        if _calls is not None:
            try:
                await _calls.stop()
            except Exception:
                logger.exception("Error stopping PyTgCalls")

        if _client is not None:
            try:
                await _client.disconnect()
            except Exception:
                logger.exception("Error disconnecting Telegram client")

        _calls = None
        _client = None
        _started = False

        logger.info("PULSE voice account stopped")
                
