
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
    global _client, _calls

    async with _start_lock:
        if _client is not None and _calls is not None:
            return

        api_id = os.getenv("API_ID")
        api_hash = os.getenv("API_HASH")
        session = os.getenv("PULSE_SESSION")

        if not api_id or not api_hash or not session:
            raise RuntimeError(
                "API_ID, API_HASH and PULSE_SESSION must be set"
            )

        client = TelegramClient(
            StringSession(session),
            int(api_id),
            api_hash,
        )

        await client.start()

        calls = PyTgCalls(client)
        await calls.start()

        _client = client
        _calls = calls

        logger.info("PULSE voice account connected")


async def play_in_voice_chat(chat_id: int, audio_path: str):
    if _calls is None:
        raise RuntimeError("PULSE voice client is not running")

    path = Path(audio_path)

    if not path.is_file():
        raise FileNotFoundError(f"Audio file not found: {path}")

    async with _play_lock:
        await _calls.play(
            int(chat_id),
            MediaStream(
                str(path),
                video_flags=MediaStream.Flags.IGNORE,
            ),
        )

        logger.info("Voice playback started in chat %s", chat_id)


async def stop_voice_client():
    global _client, _calls

    async with _start_lock:
        if _calls is not None:
            await _calls.stop()
            _calls = None

        if _client is not None:
            await _client.disconnect()
            _client = None

        logger.info("PULSE voice account disconnected")
        
