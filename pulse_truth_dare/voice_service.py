import os

from fastapi import FastAPI, Header, HTTPException

app = FastAPI(title="PULSE Voice Service")

VOICE_API_KEY = os.getenv("VOICE_API_KEY")


def check_key(key):
    if not VOICE_API_KEY or key != VOICE_API_KEY:
        raise HTTPException(
            status_code=401,
            detail="Unauthorized"
        )


@app.get("/health")
async def health():
    return {
        "status": "ok",
        "service": "PULSE Voice"
    }


@app.post("/speak")
async def speak(
    text: str,
    x_api_key: str = Header(default="")
):
    check_key(x_api_key)

    if not text.strip():
        raise HTTPException(
            status_code=400,
            detail="Text is empty"
        )

    return {
        "status": "accepted",
        "message": "TTS playback is not configured yet"
    }
