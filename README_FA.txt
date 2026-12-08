PULSE SYNC TEST — TWO SEPARATE RAILWAY SERVICES

1) PULSE BOT service
- Replace the repository-root bot.py with PULSE-BOT/bot.py.
- Replace bot_cat_mouse.py with PULSE-BOT/bot_cat_mouse.py.
- Keep the existing root requirements.txt (or use PULSE-BOT/requirements.txt).
- Start command: python run_pulse_arcade.py
- Variables:
  BOT_TOKEN = existing bot token
  VOICE_API_URL = public Railway URL of the PULSE ACCOUNT service, e.g. https://your-account-service.up.railway.app
  VOICE_API_KEY = same long random secret as in PULSE ACCOUNT

2) PULSE ACCOUNT service
- Set Railway Root Directory to /PULSE-VOICE if deploying from the same repository,
  or put app.py and requirements.txt at the root of its own repository.
- Start command: uvicorn app:app --host 0.0.0.0 --port $PORT
- Variables:
  API_ID
  API_HASH
  TG_SESSION
  VOICE_API_KEY = exactly the same secret used by PULSE BOT
  TTS_VOICE = optional; default fa-IR-DilaraNeural

3) Test
- Ensure both the PULSE bot and personal PULSE account are members of the same group.
- Start a group voice chat.
- Make sure the personal account is allowed to join the voice chat.
- The Truth or Dare game speaks the current player's turn, each selected prompt, and the game finish through the voice call.
- Send /pulsetest in the group.
- The bot should reply in text; the personal account should speak the test sentence.

IMPORTANT
- Do not run a second polling bot with the same BOT_TOKEN. This setup registers the test command
  inside the existing bot process.
- Keep BOT_TOKEN, API_HASH, PULSE_SESSION and VOICE_API_KEY private; never paste them into chat
  or commit them to GitHub.
- The account service joins an already-active group voice chat when the first game announcement is played; it does not start the call itself.
- A successful HTTP response means playback was accepted by PyTgCalls; confirm by listening
  in the group to verify actual audio.
