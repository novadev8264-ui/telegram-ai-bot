
import asyncio
import getpass
import os

from telethon import TelegramClient
from telethon.errors import (
    SessionPasswordNeededError,
    PhoneCodeInvalidError,
    PhoneCodeExpiredError,
)
from telethon.sessions import StringSession


async def main():
    print("\n===== PULSE SESSION GENERATOR =====\n")

    api_id_text = os.getenv("API_ID")
    api_hash = os.getenv("API_HASH")

    if not api_id_text or not api_hash:
        print("API_ID و API_HASH تنظیم نشده‌اند.")
        return

    phone = input("شماره تلفن با کد کشور: ").strip()

    client = TelegramClient(StringSession(), int(api_id_text), api_hash)

    try:
        await client.connect()
        sent_code = await client.send_code_request(phone)

        code = input("کد تأیید تلگرام: ").strip()

        try:
            await client.sign_in(
                phone=phone,
                code=code,
                phone_code_hash=sent_code.phone_code_hash,
            )
        except SessionPasswordNeededError:
            password = getpass.getpass("رمز دومرحله‌ای: ")
            await client.sign_in(password=password)
        except PhoneCodeInvalidError:
            print("کد تأیید اشتباه است.")
            return
        except PhoneCodeExpiredError:
            print("کد تأیید منقضی شده است.")
            return

        if not await client.is_user_authorized():
            print("ورود تأیید نشد.")
            return

        session_string = StringSession.save(client.session)

        print("\nورود موفق بود.")
        print("\n========== PULSE_SESSION ==========\n")
        print(session_string)
        print("\n===================================\n")

    except Exception as error:
        print("خطا:", error)
    finally:
        if client.is_connected():
            await client.disconnect()


if __name__ == "__main__":
    asyncio.run(main())
    
