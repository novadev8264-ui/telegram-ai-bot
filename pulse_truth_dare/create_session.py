
import asyncio
import getpass
import os
import sys

from telethon import TelegramClient
from telethon.errors import (
    SessionPasswordNeededError,
    PhoneCodeInvalidError,
    PhoneCodeExpiredError,
    PhoneNumberInvalidError,
    PasswordHashInvalidError,
    FloodWaitError,
    RPCError,
)
from telethon.sessions import StringSession


async def main():
    print("\n================================")
    print("       PULSE SESSION SETUP")
    print("================================\n")

    api_id_text = os.getenv("API_ID", "").strip()
    api_hash = os.getenv("API_HASH", "").strip()

    if not api_id_text or not api_hash:
        print("ERROR: API_ID و API_HASH تنظیم نشده‌اند.")
        print("ابتدا این دو متغیر محیطی را تنظیم کن.")
        return

    try:
        api_id = int(api_id_text)
    except ValueError:
        print("ERROR: مقدار API_ID باید عددی باشد.")
        return

    if api_id <= 0:
        print("ERROR: مقدار API_ID معتبر نیست.")
        return

    phone = input(
        "شماره تلفن اکانت PULSE با کد کشور: "
    ).strip()

    if not phone:
        print("شماره تلفن وارد نشده است.")
        return

    client = TelegramClient(
        StringSession(),
        api_id,
        api_hash,
    )

    try:
        await client.connect()

        if not await client.is_user_authorized():

            sent_code = await client.send_code_request(phone)

            code = input(
                "کد ورود ارسال‌شده توسط تلگرام: "
            ).strip()

            try:
                await client.sign_in(
                    phone=phone,
                    code=code,
                    phone_code_hash=sent_code.phone_code_hash,
                )

            except SessionPasswordNeededError:
                password = getpass.getpass(
                    "رمز تأیید دومرحله‌ای تلگرام: "
                )

                await client.sign_in(password=password)

            except PhoneCodeInvalidError:
                print("ERROR: کد ورود اشتباه است.")
                return

            except PhoneCodeExpiredError:
                print("ERROR: کد ورود منقضی شده است.")
                return

            except PasswordHashInvalidError:
                print("ERROR: رمز دومرحله‌ای اشتباه است.")
                return

        if not await client.is_user_authorized():
            print("ERROR: ورود به اکانت تأیید نشد.")
            return

        me = await client.get_me()

        session_string = StringSession.save(
            client.session
        )

        print("\n================================")
        print("PULSE ACCOUNT CONNECTED")
        print("================================")

        print("Account ID:", me.id)
        print("Username:", me.username or "ندارد")

        print("\nPULSE_SESSION:")
        print(session_string)

        print("\n================================")
        print("نشست با موفقیت ساخته شد.")
        print("این مقدار را فقط در Railway Secret ذخیره کن.")
        print("آن را در GitHub یا چت ارسال نکن.")
        print("================================\n")

    except FloodWaitError as error:
        print(
            "تلگرام موقتاً محدودیت ورود اعمال کرده است."
        )
        print(
            "لطفاً پس از", error.seconds,
            "ثانیه دوباره تلاش کن."
        )

    except PhoneNumberInvalidError:
        print("ERROR: شماره تلفن معتبر نیست.")

    except RPCError as error:
        print(
            "خطای ارتباط با تلگرام:",
            type(error).__name__,
        )

    except Exception as error:
        print(
            "خطای غیرمنتظره:",
            type(error).__name__,
        )
        print(
            "جزئیات حساس ورود چاپ نمی‌شوند."
        )

    finally:
        if client.is_connected():
            await client.disconnect()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\nعملیات توسط کاربر متوقف شد.")
        sys.exit(0)
            
