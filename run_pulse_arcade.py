"""Single-service launcher for PULSE BOT + PULSE VOICE.

Botkeep start command:
    python run_pulse_arcade.py

The Telegram bot remains the main process. The private voice API runs as a
local child process on 127.0.0.1, so no second public service is required.
"""

import os
import subprocess
import sys
import time
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")

VOICE_DIR = ROOT / "PULSE-VOICE"
VOICE_HOST = "127.0.0.1"
VOICE_PORT = int(os.getenv("PULSE_VOICE_PORT", "8765"))
VOICE_URL = f"http://{VOICE_HOST}:{VOICE_PORT}"


def require_voice_settings():
    # Accept the established PULSE_SESSION name and map it to the
    # TG_SESSION name consumed by PULSE-VOICE/app.py.
    if not os.getenv("TG_SESSION", "").strip():
        os.environ["TG_SESSION"] = os.getenv("PULSE_SESSION", "").strip()
    required = ("API_ID", "API_HASH", "TG_SESSION", "VOICE_API_KEY")
    missing = [name for name in required if not os.getenv(name, "").strip()]
    if missing:
        raise RuntimeError(
            "Missing required Botkeep Environment variables: "
            + ", ".join(missing)
        )


def wait_for_voice_service(process, timeout=90):
    deadline = time.monotonic() + timeout
    health_url = f"{VOICE_URL}/health"

    while time.monotonic() < deadline:
        exit_code = process.poll()
        if exit_code is not None:
            raise RuntimeError(
                f"PULSE VOICE stopped during startup (exit code {exit_code}). "
                "Check the Botkeep Console logs."
            )

        try:
            with urlopen(health_url, timeout=2) as response:
                if response.status == 200:
                    return
        except (URLError, TimeoutError, OSError):
            pass

        time.sleep(1)

    raise TimeoutError(
        "PULSE VOICE did not become healthy within 90 seconds. "
        "Check API_ID, API_HASH, PULSE_SESSION (or TG_SESSION) and the Botkeep Console logs."
    )


def main():
    require_voice_settings()

    if not VOICE_DIR.is_dir():
        raise RuntimeError("PULSE-VOICE directory was not found.")

    # Both components run in this one Botkeep service. The voice API is
    # reachable only from inside the container, not exposed as a public port.
    os.environ["VOICE_API_URL"] = VOICE_URL

    voice_process = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "app:app",
            "--host",
            VOICE_HOST,
            "--port",
            str(VOICE_PORT),
            "--log-level",
            "info",
        ],
        cwd=str(VOICE_DIR),
        env=os.environ.copy(),
    )

    try:
        print("Starting the private PULSE VOICE service...", flush=True)
        wait_for_voice_service(voice_process)
        print("PULSE VOICE is connected and healthy.", flush=True)

        # Import after loading .env so BOT_TOKEN is available at module load.
        from bot_cat_mouse import main as run_bot

        print("Starting the PULSE Telegram bot...", flush=True)
        run_bot()
    finally:
        if voice_process.poll() is None:
            print("Stopping PULSE VOICE...", flush=True)
            voice_process.terminate()
            try:
                voice_process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                voice_process.kill()
                voice_process.wait()


if __name__ == "__main__":
    main()
