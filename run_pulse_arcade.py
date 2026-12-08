"""Dedicated launcher for the PULSE arcade bot.

Run this service with:
    python run_pulse_arcade.py

This keeps its startup command separate from the voice-test module (bot.py)
and the other PULSE services.
"""

from bot_cat_mouse import main


if __name__ == "__main__":
    main()
