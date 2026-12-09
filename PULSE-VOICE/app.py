import asyncio
import hmac
import logging
import os
import tempfile
from contextlib import asynccontextmanager
from pathlib import Path

import edge_tts
import httpx
from fastapi import FastAPI, Header, HTTPException, Request
from pydantic import BaseModel, Field
from telethon import TelegramClient
from telethon.sessions import StringSession
from pytgcalls import PyTgCalls
from pytgcalls.types import AudioQuality, MediaStream, VideoQuality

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
        # PyTgCalls 3.0.1 has no PyTgCalls.stop() method.
        # Disconnect the underlying Telethon client for clean shutdown.
        try:
            await client.disconnect()
        finally:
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
            _music_playback[int(request.chat_id)] = {
                "path": audio_path,
                "duration": int(request.duration),
                "position": 0.0,
                "started_at": asyncio.get_running_loop().time(),
                "paused_at": None,
                "speed": 1.0,
                "eq": "flat",
            }
            asyncio.create_task(cleanup_audio(audio_path, request.duration + 120))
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



class MusicControlRequest(BaseModel):
    chat_id: int
    action: str = Field(pattern="^(pause|resume|stop|volume_up|volume_down|mute|unmute|status|seek_back|seek_back_60|seek_forward|seek_forward_60|speed_up|speed_down|speed_reset|eq_flat|eq_bass|eq_treble|eq_vocal)$")


_music_volumes = {}
_music_muted = {}
_music_previous_volumes = {}
_music_playback = {}


def _music_stream(state):
    ffmpeg_parameters = []
    position = max(0.0, float(state.get("position", 0.0)))
    if position:
        ffmpeg_parameters.extend(["-ss", f"{position:.3f}"])
    filters = []
    speed = float(state.get("speed", 1.0))
    if speed != 1.0:
        filters.append(f"atempo={speed:.2f}")
    eq = state.get("eq", "flat")
    eq_filters = {
        "bass": "equalizer=f=100:t=q:w=1:g=5",
        "treble": "equalizer=f=8000:t=q:w=1:g=4",
        "vocal": "equalizer=f=2500:t=q:w=1:g=3",
    }
    if eq in eq_filters:
        filters.append(eq_filters[eq])
    if filters:
        ffmpeg_parameters.extend(["-filter:a", ",".join(filters)])
    return MediaStream(
        str(state["path"]),
        video_flags=MediaStream.Flags.IGNORE,
        ffmpeg_parameters=ffmpeg_parameters or None,
    )


async def _restart_music_stream(chat_id: int, state):
    await voice_calls.play(chat_id, _music_stream(state))
    state["started_at"] = asyncio.get_running_loop().time()
    state["paused_at"] = None


@app.post("/music/control")
async def music_control(
    request: MusicControlRequest,
    x_voice_key: str | None = Header(default=None),
):
    verify_key(x_voice_key)
    if voice_calls is None:
        raise HTTPException(status_code=503, detail="Voice account is not connected")
    chat_id = int(request.chat_id)
    state = _music_playback.get(chat_id)
    try:
        if request.action == "pause":
            if not state:
                raise HTTPException(status_code=404, detail="No active music playback")
            await voice_calls.pause(chat_id)
            if state and state.get("paused_at") is None:
                now = asyncio.get_running_loop().time()
                state["position"] += max(0.0, now - state["started_at"]) * state.get("speed", 1.0)
                state["paused_at"] = now
            return {"ok": True, "action": "paused"}
        if request.action == "resume":
            if not state:
                raise HTTPException(status_code=404, detail="No active music playback")
            if state.get("paused_at") is not None and state.pop("pending_reconfigure", False):
                await _restart_music_stream(chat_id, state)
            else:
                await voice_calls.resume(chat_id)
                if state and state.get("paused_at") is not None:
                    state["started_at"] = asyncio.get_running_loop().time()
                    state["paused_at"] = None
            return {"ok": True, "action": "resumed"}
        if request.action == "stop":
            if not state:
                raise HTTPException(status_code=404, detail="No active music playback")
            await voice_calls.leave_call(chat_id)
            _music_playback.pop(chat_id, None)
            _music_volumes.pop(chat_id, None)
            _music_muted.pop(chat_id, None)
            _music_previous_volumes.pop(chat_id, None)
            return {"ok": True, "action": "stopped"}
        if request.action in {"volume_up", "volume_down", "mute", "unmute"}:
            if request.action == "volume_up":
                value = min(200, _music_volumes.get(chat_id, 100) + 10)
            elif request.action == "volume_down":
                value = max(0, _music_volumes.get(chat_id, 100) - 10)
            elif request.action == "mute":
                if not _music_muted.get(chat_id, False):
                    _music_previous_volumes[chat_id] = _music_volumes.get(chat_id, 100)
                value = 0
                _music_muted[chat_id] = True
            else:
                value = _music_previous_volumes.get(chat_id, 100)
                _music_muted[chat_id] = False
            await voice_calls.change_volume_call(chat_id, value)
            _music_volumes[chat_id] = value
            return {"ok": True, "action": request.action, "volume": value, "muted": _music_muted.get(chat_id, False)}
        if request.action == "status":
            if not state:
                raise HTTPException(status_code=404, detail="No active music playback")
            now = state.get("paused_at") or asyncio.get_running_loop().time()
            position = state["position"]
            if state.get("paused_at") is None:
                position += max(0.0, now - state["started_at"]) * state.get("speed", 1.0)
            return {
                "ok": True, "action": "status",
                "position": min(float(state["duration"]), position),
                "duration": state["duration"],
                "speed": state.get("speed", 1.0),
                "eq": state.get("eq", "flat"),
                "volume": _music_volumes.get(chat_id, 100),
                "muted": _music_muted.get(chat_id, False),
                "paused": state.get("paused_at") is not None,
            }
        if not state:
            raise HTTPException(status_code=404, detail="No active music playback")
        now = state.get("paused_at") or asyncio.get_running_loop().time()
        current = state["position"]
        if state.get("paused_at") is None:
            current += max(0.0, now - state["started_at"]) * state.get("speed", 1.0)
        state["position"] = current
        if request.action in {"seek_back", "seek_back_60"}:
            offset = 60.0 if request.action == "seek_back_60" else 30.0
            state["position"] = max(0.0, current - offset)
        elif request.action in {"seek_forward", "seek_forward_60"}:
            offset = 60.0 if request.action == "seek_forward_60" else 30.0
            state["position"] = min(float(state["duration"]), current + offset)
        elif request.action == "speed_up":
            state["speed"] = min(2.0, round(state.get("speed", 1.0) + 0.1, 2))
        elif request.action == "speed_down":
            state["speed"] = max(0.5, round(state.get("speed", 1.0) - 0.1, 2))
        elif request.action == "speed_reset":
            state["speed"] = 1.0
        elif request.action == "eq_flat":
            state["eq"] = "flat"
        elif request.action == "eq_bass":
            state["eq"] = "bass"
        elif request.action == "eq_treble":
            state["eq"] = "treble"
        elif request.action == "eq_vocal":
            state["eq"] = "vocal"
        if state.get("paused_at") is not None:
            # Apply seek/effects on resume without advancing the paused position.
            state["pending_reconfigure"] = True
            return {"ok": True, "action": request.action, "position": state["position"], "speed": state["speed"], "eq": state["eq"]}
        await _restart_music_stream(chat_id, state)
        return {"ok": True, "action": request.action, "position": state["position"], "speed": state["speed"], "eq": state["eq"]}
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Music control failed: %s", request.action)
        raise HTTPException(status_code=502, detail=f"Music control failed: {type(exc).__name__}")


MAX_UPLOAD_BYTES = 20 * 1024 * 1024
AUDIO_EXTENSIONS = {".mp3", ".m4a", ".aac", ".ogg", ".oga", ".opus", ".wav", ".flac", ".webm"}
VIDEO_EXTENSIONS = {".mp4", ".m4v", ".mov", ".mkv", ".webm"}


@app.post("/media/play")
async def play_uploaded_media(
    request: Request,
    x_voice_key: str | None = Header(default=None),
    x_chat_id: str | None = Header(default=None),
    x_media_kind: str | None = Header(default=None),
    x_media_filename: str | None = Header(default=None),
    x_media_content_type: str | None = Header(default=None),
    x_media_duration: str | None = Header(default="0"),
    x_media_audio_only: str | None = Header(default="false"),
):
    """Receive a bounded Telegram upload and play it in the group's active call."""
    verify_key(x_voice_key)
    if voice_calls is None:
        raise HTTPException(status_code=503, detail="Voice account is not connected")
    try:
        chat_id = int(x_chat_id or "")
        duration = max(0, min(int(x_media_duration or "0"), 1800))
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid chat or duration")
    if x_media_kind not in {"audio", "video"}:
        raise HTTPException(status_code=400, detail="Unsupported media kind")

    # Only allow known media extensions; never accept paths from the caller.
    import re
    from pathlib import PurePosixPath
    filename = (x_media_filename or "upload").replace("\\", "/").split("/")[-1]
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", filename):
        raise HTTPException(status_code=400, detail="Invalid filename")
    suffix = PurePosixPath(filename).suffix.lower()
    allowed = VIDEO_EXTENSIONS if x_media_kind == "video" else AUDIO_EXTENSIONS
    if suffix not in allowed:
        raise HTTPException(status_code=415, detail="Unsupported media extension")

    payload = bytearray()
    async for chunk in request.stream():
        payload.extend(chunk)
        if len(payload) > MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail="Media file exceeds 20 MB")
    if len(payload) < 256:
        raise HTTPException(status_code=400, detail="Media file is empty or invalid")

    media_path = None
    async with play_lock:
        try:
            with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as temp:
                media_path = Path(temp.name)
                temp.write(payload)
            audio_only = (x_media_audio_only or "false").strip().lower() in {"1", "true", "yes"}
            if x_media_kind == "video" and not audio_only:
                stream = MediaStream(str(media_path), AudioQuality.HIGH, VideoQuality.HD_720p)
            else:
                # For reply commands in a voice chat, decode the video's audio track only.
                # FFmpeg/PyTgCalls reads the container and ignores its video stream.
                stream = MediaStream(str(media_path), video_flags=MediaStream.Flags.IGNORE)
            await voice_calls.play(chat_id, stream)
            # Register uploaded Telegram media in the shared playback state so the
            # same pause/resume/stop/seek/speed/equalizer controls work as for tracks.
            _music_playback[chat_id] = {
                "path": media_path,
                "duration": duration if duration else 1800,
                "position": 0.0,
                "started_at": asyncio.get_running_loop().time(),
                "paused_at": None,
                "speed": 1.0,
                "eq": "flat",
            }
            cleanup_after = (duration if duration else 1800) + 60
            asyncio.create_task(cleanup_audio(media_path, cleanup_after))
            media_path = None
            return {
                "ok": True,
                "message": f"{x_media_kind.title()} playback started",
                "chat_id": chat_id,
                "duration": duration,
            }
        except Exception as exc:
            logger.exception("Uploaded media playback failed")
            raise HTTPException(status_code=502, detail=f"Playback failed: {type(exc).__name__}")
        finally:
            if media_path:
                media_path.unlink(missing_ok=True)


class PingRequest(BaseModel):
    chat_id: int


@app.post("/ping")
async def ping_account(
    request: PingRequest,
    x_voice_key: str | None = Header(default=None),
):
    """Send a separate ping message to the group as the PULSE user account."""
    verify_key(x_voice_key)
    if telegram_client is None or not telegram_client.is_connected():
        raise HTTPException(status_code=503, detail="PULSE ACCOUNT is not connected")

    loop = asyncio.get_running_loop()
    try:
        # Measure the user account's real Telegram MTProto round trip.
        receive_started = loop.time()
        await telegram_client.get_me()
        receive_duration = loop.time() - receive_started

        text = (
            "• ربات مکمل اکنون آنلاین می باشد .\n"
            "↓ زمان دریافت : در حال محاسبه\n"
            "↑ زمان ارسال : در حال محاسبه"
        )
        send_started = loop.time()
        sent_message = await telegram_client.send_message(request.chat_id, text)
        send_duration = loop.time() - send_started

        final_text = (
            "• ربات مکمل اکنون آنلاین می باشد .\n"
            f"↓ زمان دریافت : {receive_duration:.3f}\n"
            f"↑ زمان ارسال : {send_duration:.3f}"
        )
        await telegram_client.edit_message(request.chat_id, sent_message.id, final_text)
        return {
            "ok": True,
            "message_id": sent_message.id,
            "receive_seconds": round(receive_duration, 3),
            "send_seconds": round(send_duration, 3),
        }
    except Exception as exc:
        logger.exception("PULSE ACCOUNT ping message failed")
        raise HTTPException(status_code=502, detail=f"Account ping failed: {type(exc).__name__}")
