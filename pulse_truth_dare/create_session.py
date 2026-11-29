import asyncio
import os

from telethon import TelegramClient


async def main():
    api_id = os.getenv("API_ID")
    api_hash = os.getenv("API_HASH")

    if not api_id or not api_hash:
        print("API_ID و API_HASH تنظیم نشده‌اند.")
        return

    client = TelegramClient(
        "pulse_voice_session",
        int(api_id),
        api_hash
    )

    await client.start()

    print("ورود با موفقیت انجام شد.")
    print("فایل نشست را محرمانه نگه دارید و در GitHub قرار ندهید.")

    await client.disconnect()


if __name__ == "__main__":
    asyncio.run(main())
