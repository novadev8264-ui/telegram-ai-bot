import asyncio
import hmac
import logging
import os
import tempfile
from contextlib import asynccontextmanager
from pathlib import Path

import edge_tts
import httpx
from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, Field
from telethon import TelegramClient
from telethon.sessions import StringSession
from pytgcalls import PyTgCalls
from pytgcalls.types import MediaStream

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("PULSE.VOICE")

telegram_client = None
voice_calls = None
play_lock = asyncio.Lock()


class PlayRequest(BaseModel):
    chat_id: int
    text: str = Field(min_length=1, max_length=1500)
    voice: str = Field(default="female", pattern="^(female|male)$")


class MusicPlayRequest(BaseModel):
    chat_id: int
    track_id: str = Field(pattern=r"^\d{1,12}$")
    duration: int = Field(ge=1, le=1800)


VOICE_NAMES = {
    "female": os.getenv("TTS_VOICE", "fa-IR-DilaraNeural"),
    "male": os.getenv("TTS_MALE_VOICE", "fa-IR-FaridNeural"),
}


async def cleanup_audio(path: Path, delay: float):
    await asyncio.sleep(delay)
    path.unlink(missing_ok=True)


@asynccontextmanager
async def lifespan(app: FastAPI):
    global telegram_client, voice_calls

    api_id = os.getenv("API_ID", "").strip()
    api_hash = os.getenv("API_HASH", "").strip()
    session = os.getenv("TG_SESSION", "").strip() or os.getenv("PULSE_SESSION", "").strip()

    if not api_id or not api_hash or not session:
        raise RuntimeError("API_ID, API_HASH and TG_SESSION are required")

    client = TelegramClient(StringSession(session), int(api_id), api_hash)
    await client.connect()

    if not await client.is_user_authorized():
        await client.disconnect()
        raise RuntimeError("TG_SESSION is not authorized")

    calls = PyTgCalls(client)
    await calls.start()
    telegram_client = client
    voice_calls = calls

    me = await client.get_me()
    logger.info("PULSE VOICE connected: %s", me.id)

    try:
        yield
    finally:
        await calls.stop()
        await client.disconnect()
        telegram_client = None
        voice_calls = None


app = FastAPI(title="PULSE VOICE", lifespan=lifespan)


def verify_key(received):
    expected = os.getenv("VOICE_API_KEY", "").strip()
    if not expected:
        raise HTTPException(status_code=503, detail="API key not configured")
    if received is None or not hmac.compare_digest(received, expected):
        raise HTTPException(status_code=401, detail="Unauthorized")


@app.get("/health")
async def health():
    return {
        "status": "ok" if voice_calls else "starting",
        "voice_connected": voice_calls is not None,
    }


@app.post("/play")
async def play_audio(
    request: PlayRequest,
    x_voice_key: str | None = Header(default=None),
):
    verify_key(x_voice_key)
    if voice_calls is None:
        raise HTTPException(status_code=503, detail="Voice account is not connected")

    audio_path = None
    async with play_lock:
        try:
            with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as temp:
                audio_path = Path(temp.name)

            speech = edge_tts.Communicate(request.text, VOICE_NAMES[request.voice])
            await speech.save(str(audio_path))
            await voice_calls.play(
                int(request.chat_id),
                MediaStream(str(audio_path), video_flags=MediaStream.Flags.IGNORE),
            )

            duration = max(8, min(120, len(request.text) / 4.5))
            asyncio.create_task(cleanup_audio(audio_path, duration + 4))
            audio_path = None
            return {"ok": True, "message": "Playback started", "voice": request.voice}
        except Exception as exc:
            logger.exception("TTS playback failed")
            raise HTTPException(status_code=502, detail=f"Playback failed: {type(exc).__name__}")
        finally:
            if audio_path:
                audio_path.unlink(missing_ok=True)


@app.post("/music/play")
async def play_music(
    request: MusicPlayRequest,
    x_voice_key: str | None = Header(default=None),
):
    """Play a selected Jamendo track using its official stream endpoint."""
    verify_key(x_voice_key)
    if voice_calls is None:
        raise HTTPException(status_code=503, detail="Voice account is not connected")

    client_id = os.getenv("JAMENDO_CLIENT_ID", "").strip()
    if not client_id:
        raise HTTPException(status_code=503, detail="JAMENDO_CLIENT_ID is not configured")

    audio_path = None
    async with play_lock:
        try:
            with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as temp:
                audio_path = Path(temp.name)

            params = {
                "client_id": client_id,
                "id": request.track_id,
                "action": "stream",
                "audioformat": "mp32",
            }
            total = 0
            async with httpx.AsyncClient(
                timeout=httpx.Timeout(90.0, connect=12.0),
                follow_redirects=True,
            ) as client:
                async with client.stream(
                    "GET",
                    "https://api.jamendo.com/v3.0/tracks/file/",
                    params=params,
                ) as response:
                    response.raise_for_status()
                    content_type = response.headers.get("content-type", "").lower()
                    if "audio" not in content_type and "octet-stream" not in content_type:
                        raise HTTPException(status_code=502, detail="Provider did not return an audio stream")
                    with audio_path.open("wb") as output:
                        async for chunk in response.aiter_bytes(64 * 1024):
                            total += len(chunk)
                            if total > 60 * 1024 * 1024:
                                raise HTTPException(status_code=413, detail="Audio stream is too large")
                            output.write(chunk)

            if total < 1024:
                raise HTTPException(status_code=502, detail="Audio stream was empty")

            await voice_calls.play(
                int(request.chat_id),
                MediaStream(str(audio_path), video_flags=MediaStream.Flags.IGNORE),
            )
            asyncio.create_task(cleanup_audio(audio_path, request.duration + 45))
            audio_path = None
            return {"ok": True, "message": "Music playback started", "track_id": request.track_id}
        except HTTPException:
            raise
        except Exception as exc:
            logger.exception("Music playback failed")
            raise HTTPException(status_code=502, detail=f"Music playback failed: {type(exc).__name__}")
        finally:
            if audio_path:
                audio_path.unlink(missing_ok=True)
