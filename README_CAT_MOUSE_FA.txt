PULSE - Truth or Dare

ساختار پوشه:

pulse_truth_dare/
    __init__.py
    game.py
    questions.py
    voice_service.py
    create_session.py
    requirements.txt

راه‌اندازی بازی:

۱. پوشه pulse_truth_dare را در ریشه پروژه قرار دهید.
۲. فایل‌های داخل پوشه را ایجاد کنید.
۳. وابستگی python-telegram-bot باید در requirements.txt اصلی پروژه موجود باشد.
۴. هندلر بازی باید در bot.py ثبت شود.

برای اتصال هندلر به bot.py:

from pulse_truth_dare import register_handlers

سپس در تابع اصلی، پس از ساخت application، این خط را اضافه کنید:

register_handlers(application)

دستور شروع بازی:

/truthdare mixed 10

حالت‌های بازی:

ordinary = معمولی
positive = مثبت
negative = منفی
mixed = ترکیبی

تعداد سؤال‌های مجاز:

5، 10، 15، 20

نکات:

- این نسخه فعلاً از حافظه موقت برنامه برای نگهداری بازی استفاده می‌کند.
- با راه‌اندازی مجدد ربات، بازی فعال از بین می‌رود.
- اتصال کامل ویس‌چت هنوز پیاده‌سازی نشده است.
- فایل نشست تلگرام و کلیدهای محرمانه را در GitHub قرار ندهید.
- بازی‌های قبلی PULSE نباید حذف یا بازنویسی شوند.


اتصال صدای بازی به ویس‌چت گروه:
- در Railway متغیرهای API_ID، API_HASH و PULSE_SESSION باید برای اکانت شخصی PULSE تنظیم باشند.
- هنگام اجرای بازی، ویس‌چت گروه باید از قبل فعال باشد.
- ماژول PyTgCalls با اکانت شخصی PULSE به تماس گروه وصل می‌شود و فایل صوتی را داخل تماس پخش می‌کند؛ فایل MP3 به‌عنوان پیام صوتی گروه ارسال نمی‌شود.
- اکانت شخصی PULSE باید عضو گروه باشد و اجازه حضور در ویس‌چت را داشته باشد.
- هرگز API_HASH یا PULSE_SESSION را در GitHub یا چت منتشر نکنید.
