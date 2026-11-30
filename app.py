import asyncio
import hmac
import logging
import os
import tempfile
from pathlib import Path

import edge_tts
from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, Field
from telethon import TelegramClient
from telethon.sessions import StringSession
from pytgcalls import PyTgCalls
from pytgcalls.types import MediaStream

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger("PULSE.VOICE")

app = FastAPI(title="PULSE VOICE", version="1.0.0")

telegram_client = None
voice_calls = None
startup_lock = asyncio.Lock()
play_lock = asyncio.Lock()


class PlayRequest(BaseModel):
    chat_id: int
    text: str = Field(min_length=1, max_length=1500)


async def start_voice():
    global telegram_client, voice_calls

    async with startup_lock:
        if telegram_client is not None and voice_calls is not None:
            return

        api_id = os.getenv("API_ID", "").strip()
        api_hash = os.getenv("API_HASH", "").strip()
        session = os.getenv("PULSE_SESSION", "").strip()

        if not api_id or not api_hash or not session:
            raise RuntimeError("API_ID, API_HASH and PULSE_SESSION are required")

        client = TelegramClient(StringSession(session), int(api_id), api_hash)
        try:
            await client.start()
            if not await client.is_user_authorized():
                raise RuntimeError("PULSE_SESSION is not authorized")

            me = await client.get_me()
            calls = PyTgCalls(client)
            await calls.start()

            telegram_client = client
            voice_calls = calls
            logger.info(
                "Personal PULSE account connected (id=%s, username=%s)",
                me.id,
                me.username or "none",
            )
        except Exception:
            await client.disconnect()
            raise


async def stop_voice():
    global telegram_client, voice_calls

    async with startup_lock:
        if voice_calls is not None:
            try:
                await voice_calls.stop()
            finally:
                voice_calls = None

        if telegram_client is not None:
            try:
                await telegram_client.disconnect()
            finally:
                telegram_client = None


@app.on_event("startup")
async def on_startup():
    await start_voice()


@app.on_event("shutdown")
async def on_shutdown():
    await stop_voice()


def verify_key(received: str | None):
    expected = os.getenv("VOICE_API_KEY", "").strip()
    if not expected:
        raise HTTPException(status_code=503, detail="VOICE_API_KEY is not configured")
    if received is None or not hmac.compare_digest(received, expected):
        raise HTTPException(status_code=401, detail="Unauthorized")


@app.get("/health")
async def health():
    return {
        "status": "ok" if voice_calls is not None else "starting",
        "voice_connected": voice_calls is not None,
    }


@app.post("/play")
async def play_audio(
    request: PlayRequest,
    x_voice_key: str | None = Header(default=None),
):
    verify_key(x_voice_key)

    if voice_calls is None:
        raise HTTPException(status_code=503, detail="Telegram voice account is not connected")

    audio_path = None
    async with play_lock:
        try:
            with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as temp:
                audio_path = Path(temp.name)

            speech = edge_tts.Communicate(
                request.text,
                os.getenv("TTS_VOICE", "fa-IR-DilaraNeural"),
            )
            await speech.save(str(audio_path))

            await voice_calls.play(
                int(request.chat_id),
                MediaStream(
                    str(audio_path),
                    video_flags=MediaStream.Flags.IGNORE,
                ),
            )

            # Keep the local audio file available while the stream is playing.
            wait_seconds = max(8, min(120, len(request.text) / 4.5))
            await asyncio.sleep(wait_seconds)

            logger.info("Played question in voice chat %s", request.chat_id)
            return {"ok": True, "message": "Playback started"}
        except Exception as exc:
            logger.exception("Voice playback failed")
            raise HTTPException(status_code=502, detail=f"Voice playback failed: {type(exc).__name__}")
        finally:
            if audio_path is not None:
                try:
                    audio_path.unlink(missing_ok=True)
                except OSError:
                    logger.exception("Could not remove temporary audio file")
