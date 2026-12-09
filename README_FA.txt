PULSE BOT + PULSE VOICE — ONE BOTKEEP SERVICE

This branch is configured to run both components inside the existing
Botkeep service named pulse-guard. Do not create a second Botkeep service.

BOTKEEP SETTINGS
- Start command: python run_pulse_arcade.py
- Python: 3.13
- Keep the existing BOT_TOKEN variable.
- Add the voice variables listed below in Botkeep > Environment.
- Botkeep writes Environment values to .env; run_pulse_arcade.py loads that
  file before importing the bot.
- The launcher starts PULSE-VOICE privately on 127.0.0.1:8765. Do not expose
  port 8765 publicly. The normal Botkeep PORT remains reserved for the bot's
  health server.

REQUIRED ENVIRONMENT VARIABLES
- BOT_TOKEN: existing Telegram bot token (already configured)
- API_ID: Telegram application API ID
- API_HASH: Telegram application API hash
- TG_SESSION: authorized Telegram StringSession for the personal account
- VOICE_API_KEY: a long random secret used for internal bot-to-voice requests

OPTIONAL ENVIRONMENT VARIABLES
- OWNER_ID: Telegram numeric owner ID; the current code has a fallback.
- TTS_VOICE: voice name; default is fa-IR-DilaraNeural
- PULSE_VOICE_PORT: internal voice API port; default is 8765. Normally leave
  this unchanged.

SECURITY
- Never commit BOT_TOKEN, API_HASH, TG_SESSION or VOICE_API_KEY to GitHub.
- Never paste TG_SESSION or API_HASH into chat. Enter them only in Botkeep
  Environment and set their type to Secret.
- Do not expose the private voice API port to the public internet.

TEST
1. Wait until Botkeep shows the service as Online and the Console reports
   that PULSE VOICE is connected and the PULSE bot has started.
2. Add both the bot and the personal Telegram account to the same group.
3. Start a group voice chat and ensure the personal account can join it.
4. Send /pulsetest in the group. The bot should respond in text and the
   personal account should attempt to speak the test sentence.
5. Start a Truth or Dare game to test its voice announcements.

A successful HTTP response means playback was accepted by PyTgCalls; it does
not prove that audio was audible. Confirm actual sound in the group voice chat.
