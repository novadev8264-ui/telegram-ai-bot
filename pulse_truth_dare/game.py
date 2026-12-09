import asyncio
import html
import logging
import os
import random

import httpx
from telegram import InlineKeyboardButton, InlineKeyboardMarkup
from telegram.constants import ChatType
from telegram.error import BadRequest
from telegram.ext import CommandHandler, CallbackQueryHandler

OWNER_ID = int(os.getenv("OWNER_ID", "7361198009"))
MAX_PLAYERS = 10
QUESTION_COUNTS = (5, 10, 15, 20)

MODE_NAMES = {
    "ordinary": "معمولی",
    "positive": "مثبت",
    "negative": "منفی",
    "mixed": "ترکیبی",
}

# بانک سؤال داخلی؛ اگر پروژه‌ات بانک سؤال جداگانه‌ای دارد، می‌توانی این بخش
# را با بانک اصلی خودت جایگزین کنی.
QUESTION_BANK = {
    "ordinary": {
        "truth": [
            "آخرین باری که از ته دل خندیدی چه زمانی بود؟",
            "تا حالا شده چیزی را پنهان کنی تا کسی ناراحت نشود؟",
            "بیشتر از همه از چه چیزی می‌ترسی؟",
            "اگر دوستانت قرار بود برایت یک لقب بامزه انتخاب کنند، چه لقبی می‌گذاشتند؟",
            "اگر فردا صبح با یک مهارت فوق‌العاده بیدار می‌شدی، دوست داشتی چه مهارتی باشد؟",
            "خاطره‌ای که هیچ‌وقت فراموش نمی‌کنی چیست؟",
            "تا حالا شده درباره کسی قضاوت کنی و بعد نظرت عوض شود؟",
            "اگر یک روز کامل وقت آزاد داشته باشی، چطور می‌گذرانی؟",
            "اگر زندگی‌ات یک فیلم بود، اسم فیلم و ژانرش چه می‌شد؟",
            "چه چیزی را دوست داری امسال تجربه کنی؟",
            "اگر گروه شما یک تیم مسابقه‌ای بود، تو چه نقشی داشتی و چرا؟",
            "کدام مهارت روزمره را دوست داری بهتر انجام بدهی؟",
            "اگر می‌توانستی به گذشته یک توصیه کوتاه بدهی، چه می‌گفتی؟",
            "چه موضوعی هست که دوست داری بیشتر درباره‌اش یاد بگیری؟",
            "بهترین راه آرام شدن بعد از یک روز شلوغ چیست؟",
            "کدام ویژگی یک دوست خوب برایت مهم‌تر است؟",
            "چه کاری را وقتی تنها هستی بیشتر دوست داری انجام بدهی؟",
            "اگر یک سفر کوتاه انتخاب کنی، طبیعت را ترجیح می‌دهی یا شهر؟",
            "چه چیزی باعث می‌شود به یک نفر اعتماد کنی؟",
            "اگر بتوانی یک روز را دوباره تجربه کنی، کدام روز را انتخاب می‌کنی؟",
        ],
        "dare": [
            "خبر فوری و خنده‌دار گروه را با لحن گوینده اخبار اعلام کن!",
            "اسم سه خوراکی را در پنج ثانیه بگو.",
            "یک تعریف صادقانه از بازیکن سمت راستت بکن.",
            "تا نوبت بعدی فقط با یک کلمه جواب بده.",
            "یک جمله را با لحن ربات‌ها بیان کن.",
            "یک ضرب‌المثل را با زبان خودت توضیح بده.",
            "یک آهنگ را بدون گفتن اسمش زمزمه کن.",
            "با سه کلمه‌ای که گروه انتخاب می‌کند، در ۲۰ ثانیه یک داستان عجیب و بامزه بساز!",
            "نام پنج شهر را در ده ثانیه بگو.",
            "یک جمله را با لحن گزارشگر ورزشی بیان کن.",
            "یک وسیله معمولی اطرافت را مثل یک اختراع میلیاردی تبلیغ کن!",
            "یک چیستان ساده برای گروه تعریف کن.",
            "یک خاطره بامزه از مدرسه یا کار گروهی تعریف کن.",
            "یک جمله بساز که همه کلماتش با یک حرف شروع شوند.",
            "یک پیام تشویقی کوتاه برای گروه بگو.",
            "یک ضرب‌المثل را بدون گفتن کلمات اصلی توضیح بده.",
            "تا نوبت بعدی هر جمله را با یک کلمه مثبت تمام کن.",
            "سه کاربرد غیرمعمول برای یک مداد نام ببر.",
            "یک شخصیت خیالی بساز و خودش را معرفی کن.",
            "مثل مجری مسابقه تلویزیونی، بازیکن بعدی را با هیجان معرفی کن!",
        ],
    },
    "positive": {
        "truth": [
            "به کدام ویژگی خودت افتخار می‌کنی؟",
            "چه کسی بیشترین تأثیر مثبت را روی تو گذاشته؟",
            "بهترین تعریفی که شنیده‌ای چه بوده؟",
            "چه چیزی خیلی سریع حالت را بهتر می‌کند؟",
            "از کدام موفقیت کوچک خودت خوشحالی؟",
            "دوست داری در آینده چه کار خوبی انجام بدهی؟",
            "چه کسی با یک رفتار ساده روزت را بهتر کرده است؟",
            "کدام توانایی دوستت را تحسین می‌کنی؟",
            "چه چیزی در گروه باعث می‌شود احساس خوبی داشته باشی؟",
            "آخرین باری که به کسی کمک کردی چه زمانی بود؟",
            "چه هدف کوچکی را دوست داری به‌زودی انجام بدهی؟",
            "کدام عادت خوب را می‌خواهی ادامه بدهی؟",
            "چه چیزی در طبیعت برایت آرامش‌بخش است؟",
            "از چه تجربه تازه‌ای چیز خوبی یاد گرفتی؟",
            "اگر قرار باشد یک روز را به کمک به دیگران اختصاص بدهی، چه می‌کنی؟",
            "چه جمله‌ای به تو انگیزه می‌دهد؟",
            "کدام خاطره خانوادگی یا دوستانه برایت دلنشین است؟",
            "چه چیزی را در خودت بهتر از سال گذشته می‌بینی؟",
            "چه کاری را انجام دادی که باعث شد به خودت افتخار کنی؟",
            "چه ویژگی خوبی را در یکی از اعضای گروه می‌بینی؟"
        ],
        "dare": [
            "از هر بازیکن یک ویژگی مثبت بگو.",
            "یک جمله انگیزشی برای گروه بساز.",
            "از کسی که دوست داری تشکر کن.",
            "یک خاطره شاد تعریف کن.",
            "برای بازیکن بعدی یک آرزوی خوب بکن.",
            "تا نوبت بعدی با انرژی مثبت صحبت کن.",
            "برای هر بازیکن یک لقب دوستانه و محترمانه بساز.",
            "یک شعر یا جمله کوتاه بداهه درباره دوستی بگو.",
            "با سه کلمه «امید»، «باران» و «لبخند» یک جمله بساز.",
            "یک تعریف صادقانه از خودت بگو.",
            "یک راه ساده برای کمک به هم‌گروهی‌ها پیشنهاد بده.",
            "ده ثانیه نقش مجری یک برنامه شاد را بازی کن.",
            "یک خاطره خوب را در دو جمله تعریف کن.",
            "یک آرزوی خوب برای همه بازیکنان بگو.",
            "یک نام تازه و خلاقانه برای گروه پیشنهاد بده.",
            "یک جمله تشویقی را با سه لحن متفاوت بگو.",
            "یک موفقیت کوچک گروهی را تصور کن و جشن بگیر.",
            "یک راه برای خوش‌آمدگویی به عضو جدید گروه اجرا کن.",
            "یک جمله خنده‌دار اما محترمانه بساز.",
            "برای گروه یک شعار مثبت و کوتاه بساز."
        ],
    },
    "negative": {
        "truth": [
            "کدام عادتت را دوست داری تغییر بدهی؟",
            "چه کاری را عقب می‌اندازی؟",
            "آخرین باری که اشتباهت را پذیرفتی کی بود؟",
            "چه چیزی زود عصبانیت می‌کند؟",
            "از چه تصمیمی درس مهمی گرفتی؟",
            "در چه موضوعی باید بیشتر تمرین کنی؟",
            "چه کاری را می‌توانی بهتر برنامه‌ریزی کنی؟",
            "چه زمانی برای تصمیم‌گیری عجله کردی؟",
            "کدام مهارت ارتباطی را دوست داری تقویت کنی؟",
            "وقتی اشتباه می‌کنی، چه چیزی کمکت می‌کند ادامه بدهی؟",
            "چه عادتی گاهی وقتت را می‌گیرد؟",
            "در چه موقعیتی بهتر است قبل از پاسخ مکث کنی؟",
            "کدام کار کوچک را باید منظم‌تر انجام بدهی؟",
            "چه چیزی باعث می‌شود تمرکزت کم شود؟",
            "چه مسئولیتی را می‌توانی بهتر انجام بدهی؟",
            "کدام سوءتفاهم را می‌شد با گفت‌وگو حل کرد؟",
            "چه موضوعی را باید زودتر و شفاف‌تر مطرح می‌کردی؟",
            "چه چیزی را از یک اشتباه اخیر یاد گرفتی؟",
            "برای مدیریت زمان چه تغییری می‌توانی ایجاد کنی؟",
            "چه کاری را می‌توانی با درخواست کمک، بهتر انجام بدهی؟"
        ],
        "dare": [
            "یک اشتباه بی‌ضرر و خنده‌دار خودت را تعریف کن.",
            "تا نوبت بعدی حق استفاده از کلمه «نه» را نداری.",
            "یک جمله سخت را سه بار سریع تکرار کن.",
            "با لحن بسیار جدی یک لطیفه تعریف کن.",
            "یک عذرخواهی نمایشی بابت دیر رسیدن به یک قرار خیالی انجام بده.",
            "یک دقیقه درباره موضوعی ساده سخنرانی کن.",
            "یک جمله سخت‌خوان را آرام و واضح سه بار بگو.",
            "یک لطیفه بی‌ضرر و کوتاه تعریف کن.",
            "یک وسیله معمولی را مثل فروشنده حرفه‌ای معرفی کن.",
            "یک داستان یک‌دقیقه‌ای با پایان غیرمنتظره بساز.",
            "یک جمله را با لحن ربات و سپس لحن گوینده اخبار بگو.",
            "یک معمای ساده مطرح کن و جوابش را بعد از چند ثانیه بگو.",
            "یک خاطره خیالی خنده‌دار در سه جمله تعریف کن.",
            "بدون استفاده از نام رنگ‌ها، یک رنگ را توصیف کن.",
            "یک جمله را طوری بگو که انگار در یک فیلم حماسی هستی.",
            "سه کلمه نامرتبط را در یک جمله معنادار جا بده.",
            "یک تبلیغ کوتاه برای یک لیوان آب اجرا کن.",
            "یک خبر کاملاً خیالی اما خنده‌دار برای گروه بساز.",
            "یک جمله را با سرعت کم و سپس با سرعت معمولی تکرار کن.",
            "یک وسیله ساده را بدون نام بردن از آن برای گروه توصیف کن."
        ],
    },
}

QUESTION_BANK["mixed"] = {
    kind: QUESTION_BANK["ordinary"][kind]
    + QUESTION_BANK["positive"][kind]
    + QUESTION_BANK["negative"][kind]
    for kind in ("truth", "dare")
}
# سؤال‌های اختصاصی کاربر فقط در حالت «ترکیبی» نمایش داده می‌شوند.
QUESTION_BANK["mixed"]["truth"].extend([
    "مسخره‌ترین کاری که تا حالا جلوی کراشت کردی چی بوده؟",
    "اگه گوشیت الان دست نفر سمت راستت باشه، از چی بیشتر می‌ترسی؟",
    "توی این جمع کی از همه بیشتر چرت‌وپرت می‌گه؟",
    "تا حالا شده جلوی آینه با خودت دعوا کنی؟",
    "ضایع‌ترین سوتی زندگیت چی بوده؟",
    "اگه قرار باشه با یکی از این جمع ۲۴ ساعت توی آسانسور گیر کنی، کی رو انتخاب می‌کنی؟",
    "کی توی این جمع بیشتر ادای آدمای خفن رو درمیاره؟",
    "تا حالا به کسی پیام دادی و بعدش از خجالت گوشیتو خاموش کردی؟",
    "بدترین دروغی که گفتی و لو رفت چی بوده؟",
    "اگه قرار باشه یکی از این جمع رو بلاک کنی، کیه؟",
    "کی از همه بیشتر حرف مفت می‌زنه؟",
    "عجیب‌ترین چیزی که توی گوگل سرچ کردی چی بوده؟",
    "تا حالا شده پیام کسی رو ببینی و عمداً جواب ندی؟ چرا؟",
    "توی این جمع کی بیشتر احتمال داره معروف بشه، ولی به خاطر یه سوتی؟",
    "مسخره‌ترین لقبی که بهت دادن چی بوده؟",
    "اگه مجبور باشی با یکی از این جمع ازدواج کنی، کی رو انتخاب می‌کنی؟",
    "کی توی این جمع بیشتر از همه خودش رو می‌گیره؟",
    "تا حالا شده از خنده یه جای کاملاً نامناسب بزنی زیر خنده؟",
    "بزرگ‌ترین سوتی عشقی زندگیت چی بوده؟",
    "کی توی این جمع بیشتر احتمال داره وسط دعوا گریه کنه؟",
    "اگه زندگی تو فیلم بود، اسم فیلم چی می‌شد؟",
    "تا حالا به کسی گفتی دوستت دارم ولی منظورت اصلاً این نبوده؟",
    "کی از همه بیشتر نیاز به آپدیت مغزی داره؟ 😂",
    "بدترین بهونه‌ای که برای نرفتن به جایی آوردی چی بوده؟",
    "اگه قرار باشه یکی از این جمع رو یک هفته تحمل کنی، کی رو انتخاب می‌کنی؟",
    "تا حالا شده استوری کسی رو چندین بار چک کنی؟",
    "کی توی این جمع بیشتر احتمال داره با دیوار بحث کنه؟",
    "بچگانه‌ترین کاری که هنوز انجام می‌دی چیه؟",
    "اگه قرار باشه راز یکی از این جمع رو بدونی، راز کی رو انتخاب می‌کنی؟",
    "کی بیشتر از همه ادعاش می‌شه ولی عملش صفره؟",
    "تا حالا شده از کسی خوشت بیاد ولی به همه بگی ازش متنفری؟",
    "خجالت‌آورترین عکسی که ازت وجود داره چه شکلیه؟",
    "کی توی این جمع بیشتر احتمال داره با یه حرف ساده قهر کنه؟",
    "اگه قرار باشه یه نفر رو به جزیره تبعید کنی، کیه؟",
    "مسخره‌ترین چیزی که بابتش حسودی کردی چی بوده؟",
    "تا حالا شده وانمود کنی چیزی رو می‌فهمی ولی هیچی نفهمیده باشی؟",
    "کی توی این جمع بیشتر احتمال داره با اعتمادبه‌نفس کامل اشتباه کنه؟",
    "بدترین کراشی که داشتی چه ویژگی‌ای داشت؟",
    "اگه مجبور باشی یکی از این جمع رو مدیر زندگیت کنی، کیه؟",
    "کی از همه بیشتر قیافه مظلوم می‌گیره ولی شیطونه؟",
    "تا حالا شده جلوی کسی زمین بخوری و وانمود کنی اتفاقی نیفتاده؟",
    "اگه بتونی ذهن یکی از این جمع رو بخونی، ذهن کی رو انتخاب می‌کنی؟",
    "کی بیشتر احتمال داره با یه ساندویچ عاشق بشه؟",
    "بزرگ‌ترین گندی که زدی و گردن نگرفتی چی بوده؟",
    "اگه قرار باشه یکی از این جمع رو به عنوان دلقک گروه انتخاب کنی، کیه؟",
    "تا حالا شده از روی حسادت یه نفر رو آنفالو کنی؟",
    "کی بیشتر از همه فکر می‌کنه خیلی خوش‌شانسه؟",
    "اگه قرار باشه با یکی از این جمع بری سفر و هیچ‌وقت برنگردی، کیه؟",
    "بدترین ویژگی اخلاقی خودت چیه؟",
    "اگه همه این جمع بخوان پشت سرت یه لقب بذارن، فکر می‌کنی چی می‌ذارن؟"
])
QUESTION_BANK["mixed"]["dare"].extend([
    "۳۰ ثانیه مثل مرغ راه برو و صدا دربیار.",
    "به مدت یک دقیقه با لهجه‌ای عجیب حرف بزن.",
    "جلوی همه ادای یکی از افراد جمع رو دربیار.",
    "یه آهنگ غمگین رو مثل خواننده اپرا بخون.",
    "۲۰ ثانیه با خودت دعوا کن.",
    "مثل آدمی که تازه از خواب بیدار شده راه برو.",
    "یه تبلیغ حرفه‌ای برای دمپایی درست کن.",
    "پنج بار پشت سر هم بگو «شش سیخ جیگر سیخی شیش هزار».",
    "ادای کسی رو دربیار که برای اولین بار عاشق شده.",
    "با یه صندلی مصاحبه عاشقانه کن.",
    "تا دو دور با صدای بچه پنج‌ساله حرف بزن.",
    "یه رقص کاملاً مسخره اجرا کن.",
    "ادای معلم عصبانی رو دربیار.",
    "۳۰ ثانیه بدون خندیدن به بقیه زل بزن.",
    "یه داستان ترسناک تعریف کن ولی با صدای کارتونی.",
    "وانمود کن برنده جایزه اسکار شدی.",
    "یه سخنرانی انگیزشی برای یک قاشق انجام بده.",
    "مثل ربات راه برو و حرف بزن.",
    "اسم همه افراد جمع رو با لحن گزارشگر فوتبال صدا کن.",
    "یه شعر بداهه درباره نفر سمت چپت بساز.",
    "۳۰ ثانیه ادای گربه رو دربیار.",
    "وانمود کن داری با فضایی‌ها تماس تصویری می‌گیری.",
    "یه آهنگ عاشقانه برای یک لیوان بخون.",
    "با جدیت کامل از یه بالش خواستگاری کن.",
    "تا یک دور هر جمله‌ای می‌گی با «به نام خدای سوتی‌ها» شروع کن.",
    "ادای کسی رو دربیار که پولدار شده و تازه به همه فخر می‌فروشه.",
    "با چشم بسته یه نقاشی از خودت بکش.",
    "یه رپ بداهه درباره گروه اجرا کن.",
    "۲۰ ثانیه مثل پنگوئن راه برو.",
    "نقش یه آدم خیلی حسود رو بازی کن.",
    "به مدت یک دقیقه هرچی می‌گی با قافیه بگو.",
    "ادای کسی رو دربیار که داره با اینترنت ضعیف تماس می‌گیره.",
    "یه خبر فوری درباره گم شدن مغز خودت اعلام کن.",
    "به نفر روبه‌روت یه تعریف خیلی عجیب و خنده‌دار بکن.",
    "مثل مجری اخبار، اتفاقات همین جمع رو گزارش کن.",
    "۱۵ ثانیه بدون استفاده از دست‌ها برقص.",
    "ادای کسی رو دربیار که یه راز خیلی مهم داره ولی نمی‌تونه بگه.",
    "یه آهنگ کودکانه رو با لحن خواننده‌های غمگین بخون.",
    "به مدت یک دور فقط با سؤال جواب بده.",
    "برای جورابت یه اسم و شخصیت بساز.",
    "ادای آدمی رو دربیار که برای اولین بار برف دیده.",
    "یه سخنرانی جدی درباره اهمیت چیپس ارائه بده.",
    "۳۰ ثانیه مثل شخصیت‌های فیلم اکشن حرف بزن.",
    "یه دیالوگ عاشقانه با دیوار اجرا کن.",
    "به مدت یک دقیقه هر بار اسمت رو صدا زدن بگو «جانم ای اسطوره!»",
    "یه رقص اختراعی به اسم رقص بدبختی اجرا کن.",
    "ادای کسی رو دربیار که تازه فهمیده امتحان داشته و خبر نداشته.",
    "با صدای خیلی جدی از نفر کناری بابت وجود داشتنش تشکر کن.",
    "یه تبلیغ برای فروش هوای داخل اتاق بساز.",
    "۴۵ ثانیه نقش خودت رو بازی کن، ولی با ۱۰۰ برابر اعتمادبه‌نفس بیشتر!"
])

QUESTIONS = QUESTION_BANK


def get_question(mode, question_type, used):
    pool = QUESTIONS.get(mode, QUESTIONS["ordinary"]).get(question_type, [])
    available = [item for item in pool if item not in used]
    if not available:
        return None
    question = random.choice(available)
    used.add(question)
    return question


GAMES = {}
SETUPS = {}
logger = logging.getLogger("PULSE.truth_dare")


def player_name(user):
    return user.full_name or user.first_name or "بازیکن"


def mention(user):
    return f'<a href="tg://user?id={user.id}">{html.escape(player_name(user))}</a>'


def setup_keyboard(voice="female"):
    female_label = "🎙 صدای زنانه ✓" if voice == "female" else "🎙 صدای زنانه"
    male_label = "🎙 صدای مردانه ✓" if voice == "male" else "🎙 صدای مردانه"
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton(female_label, callback_data="td:voice:female"),
            InlineKeyboardButton(male_label, callback_data="td:voice:male"),
        ],
        [
            InlineKeyboardButton("معمولی", callback_data="td:mode:ordinary"),
            InlineKeyboardButton("مثبت", callback_data="td:mode:positive"),
        ],
        [
            InlineKeyboardButton("منفی", callback_data="td:mode:negative"),
            InlineKeyboardButton("ترکیبی", callback_data="td:mode:mixed"),
        ],
        [InlineKeyboardButton("❌ لغو", callback_data="td:cancel_setup")],
    ])


def count_keyboard():
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("۵ سؤال", callback_data="td:count:5"),
            InlineKeyboardButton("۱۰ سؤال", callback_data="td:count:10"),
        ],
        [
            InlineKeyboardButton("۱۵ سؤال", callback_data="td:count:15"),
            InlineKeyboardButton("۲۰ سؤال", callback_data="td:count:20"),
        ],
        [InlineKeyboardButton("⬅️ بازگشت", callback_data="td:back_mode")],
    ])


def delivery_keyboard():
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("📩 ارسال خصوصی", callback_data="td:delivery:private"),
            InlineKeyboardButton("👥 ارسال در گروه", callback_data="td:delivery:group"),
        ],
        [InlineKeyboardButton("⬅️ بازگشت", callback_data="td:back_count")],
    ])


def lobby_keyboard():
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("➕ پیوستن به بازی", callback_data="td:join"),
            InlineKeyboardButton("➖ لغو پیوستن", callback_data="td:leave"),
        ],
        [
            InlineKeyboardButton("▶️ شروع بازی", callback_data="td:start"),
            InlineKeyboardButton("❌ لغو بازی", callback_data="td:cancel"),
        ],
    ])


def turn_keyboard(chat_id):
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("💬 حقیقت", callback_data=f"td:truth:{chat_id}"),
            InlineKeyboardButton("🔥 جرأت", callback_data=f"td:dare:{chat_id}"),
        ],
        [InlineKeyboardButton("⏭ رد سؤال", callback_data=f"td:skip:{chat_id}")],
        [
            InlineKeyboardButton("⏭ بازیکن بعدی (مدیر)", callback_data=f"td:next:{chat_id}"),
            InlineKeyboardButton("❌ لغو بازی", callback_data=f"td:cancel:{chat_id}"),
        ],
    ])


def question_keyboard(chat_id):
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("🔄 سؤال جدید", callback_data=f"td:change:{chat_id}"),
            InlineKeyboardButton("✅ پاسخ دادم", callback_data=f"td:done:{chat_id}"),
        ],
        [InlineKeyboardButton("⏭ رد سؤال", callback_data=f"td:skip:{chat_id}")],
        [
            InlineKeyboardButton("⏭ بازیکن بعدی (مدیر)", callback_data=f"td:next:{chat_id}"),
            InlineKeyboardButton("❌ لغو بازی", callback_data=f"td:cancel:{chat_id}"),
        ],
    ])


def get_game(chat_id):
    return GAMES.get(chat_id)


def get_player(game, user_id):
    return next((p for p in game["players"] if p.id == user_id), None)


def player_progress(game, user_id):
    return game["progress"].get(user_id, 0)


def roster_text(game):
    if not game["players"]:
        return "هنوز بازیکنی وارد بازی نشده است."
    return "\n".join(
        f"{i}. {mention(player)}"
        for i, player in enumerate(game["players"], 1)
    )


async def edit_panel(chat_id, game, context, text, keyboard=None):
    """تمام مراحل بازی را روی همان پیام اولیه ویرایش می‌کند."""
    message_id = game.get("panel_message_id")
    if not message_id:
        logger.error("Game panel message id is missing for chat %s", chat_id)
        return
    try:
        await context.bot.edit_message_text(
            chat_id=chat_id,
            message_id=message_id,
            text=text,
            reply_markup=keyboard,
            parse_mode="HTML",
            disable_web_page_preview=True,
        )
    except BadRequest as exc:
        if "Message is not modified" not in str(exc):
            logger.exception("Could not edit game panel in chat %s", chat_id)
    except Exception:
        logger.exception("Could not edit game panel in chat %s", chat_id)


async def is_manager(context, chat_id, user_id, game):
    if user_id in (OWNER_ID, game["owner_id"]):
        return True
    try:
        member = await context.bot.get_chat_member(chat_id, user_id)
        return member.status in ("administrator", "creator")
    except Exception:
        return False


def next_player(game):
    players = game["players"]
    if not players:
        return None
    for offset in range(len(players)):
        index = (game["turn"] + offset) % len(players)
        player = players[index]
        if player_progress(game, player.id) < game["question_count"]:
            game["turn"] = index
            return player
    return None


async def finish_game(chat_id, context):
    game = GAMES.get(chat_id)
    if not game:
        return
    lines = [
        "🏁 <b>بازی حقیقت و جرأت PULSE تمام شد!</b>",
        "",
        f"حالت بازی: {MODE_NAMES[game['mode']]}",
        f"سؤال برای هر بازیکن: {game['question_count']}",
        f"تعداد بازیکنان: {len(game['players'])}",
        "",
        "<b>گزارش بازیکنان:</b>",
    ]
    for player in game["players"]:
        lines.append(
            f"• {mention(player)} : {player_progress(game, player.id)} "
            f"از {game['question_count']} سؤال"
        )
    await edit_panel(chat_id, game, context, "\n".join(lines), None)
    await send_question_audio(
        chat_id,
        "بازی جرأت یا حقیقت به پایان رسید. از همه بازیکنان ممنونم.",
        context,
        game.get("voice", "female"),
    )
    GAMES.pop(chat_id, None)


async def show_turn(chat_id, context):
    game = get_game(chat_id)
    if not game or not game["started"]:
        return
    player = next_player(game)
    if player is None:
        await finish_game(chat_id, context)
        return

    game["current_user"] = player.id
    game["current_type"] = None
    game["current_question"] = None
    number = player_progress(game, player.id) + 1

    text = (
        f"🎯 <b>نوبت {mention(player)} است!</b>\n\n"
        f"سؤال {number} از {game['question_count']}\n"
        f"حالت: {MODE_NAMES[game['mode']]}\n\n"
        "<b>یکی از گزینه‌های حقیقت یا جرأت را انتخاب کن.</b>\n\n"
        f"<b>بازیکنان:</b>\n{roster_text(game)}"
    )
    await edit_panel(chat_id, game, context, text, turn_keyboard(chat_id))
    asyncio.create_task(send_question_audio(
        chat_id,
        f"نوبت {player_name(player)} است. سؤال شماره {number}. "
        "لطفاً حقیقت یا جرأت را انتخاب کن.",
        context,
    ))


async def send_question_audio(chat_id, question, context, voice=None):
    # برای هر پخش، گوینده به‌صورت تصادفی انتخاب می‌شود.
    voice = random.choice(("female", "male"))
    voice_api_url = os.getenv("VOICE_API_URL", "").strip().rstrip("/")
    voice_api_key = os.getenv("VOICE_API_KEY", "").strip()
    if not voice_api_url or not voice_api_key:
        logger.error("VOICE_API_URL or VOICE_API_KEY is not configured")
        return
    try:
        timeout = httpx.Timeout(30.0, connect=8.0)
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.post(
                f"{voice_api_url}/play",
                json={"chat_id": chat_id, "text": question, "voice": voice},
                headers={"X-Voice-Key": voice_api_key},
            )
            response.raise_for_status()
        result = response.json()
        if not result.get("ok"):
            raise RuntimeError("PULSE-VOICE did not confirm playback")
        logger.info("Voice playback completed for chat %s", chat_id)
    except Exception:
        logger.exception("PULSE-VOICE playback failed for chat %s", chat_id)


async def send_question(chat_id, player, game, context):
    question_type = game["current_type"]
    question = game["current_question"]
    label = "حقیقت" if question_type == "truth" else "جرأت"
    question_text = (
        f"{label}\n\n"
        f"بازیکن: {mention(player)}\n\n"
        f"{html.escape(question)}"
    )

    # پنل گروه همیشه همان پیام اولیه است. در حالت خصوصی، متن سؤال به DM
    # بازیکن می‌رود اما کنترل‌های بازی همچنان روی پنل واحد گروه می‌مانند.
    if game["delivery"] == "private":
        try:
            await context.bot.send_message(
                chat_id=player.id,
                text=question_text,
                parse_mode="HTML",
            )
            panel_text = (
                f"📩 سؤال به‌صورت خصوصی برای {mention(player)} ارسال شد.\n\n"
                f"🎯 نوبت {mention(player)}\n"
                f"سؤال {player_progress(game, player.id) + 1} "
                f"از {game['question_count']}\n\n"
                "بازیکن پاسخ را ثبت کند یا سؤال جدید بخواهد."
            )
        except Exception:
            logger.exception("Could not send private question to %s", player.id)
            panel_text = (
                f"⚠️ ارسال خصوصی سؤال برای {mention(player)} ممکن نشد.\n\n"
                f"{question_text}"
            )
    else:
        panel_text = question_text

    await edit_panel(
        chat_id, game, context, panel_text, question_keyboard(chat_id)
    )
    asyncio.create_task(send_question_audio(
        chat_id,
        f"نوبت {player_name(player)} است. {label}. {question}",
        context,
    ))


async def advance_turn(chat_id, context, skipped=False):
    game = get_game(chat_id)
    if not game or game["current_user"] is None:
        return
    current_id = game["current_user"]
    current_player = get_player(game, current_id)
    if current_player is None:
        return

    game["progress"][current_id] = player_progress(game, current_id) + 1
    current_index = game["players"].index(current_player)
    game["turn"] = (current_index + 1) % len(game["players"])
    game["current_user"] = None
    game["current_type"] = None
    game["current_question"] = None
    await show_turn(chat_id, context)


async def start_game(update, context):
    chat = update.effective_chat
    user = update.effective_user
    if not chat or not user or not update.message:
        return
    if chat.type == ChatType.PRIVATE:
        await update.message.reply_text("این بازی فقط داخل گروه قابل اجراست.")
        return
    if chat.id in GAMES or chat.id in SETUPS:
        await update.message.reply_text("در این گروه یک بازی یا پنل ساخت بازی فعال است.")
        return

    sent = await update.message.reply_text(
        "🎮 <b>بازی حقیقت و جرأت PULSE</b>\n\n"
        "حالت سؤال‌ها را انتخاب کن.\n"
        "🎧 قبل از شروع، ویس‌کال گروه را فعال کن؛ حساب صوتی هنگام اعلام اولین نوبت خودکار وارد تماس می‌شود:",
        reply_markup=setup_keyboard(),
        parse_mode="HTML",
    )
    SETUPS[chat.id] = {
        "owner_id": user.id,
        "mode": None,
        "count": None,
        "voice": "female",
        "panel_message_id": sent.message_id,
    }


async def game_callback(update, context):
    query = update.callback_query
    if not query or not query.message:
        return
    data = query.data.split(":")
    if len(data) < 2 or data[0] != "td":
        await query.answer("درخواست نامعتبر است.", show_alert=True)
        return

    action = data[1]
    panel_chat_id = query.message.chat.id
    chat_id = panel_chat_id
    user = query.from_user

    actions_with_group_id = {
        "truth", "dare", "change", "done", "skip", "next", "cancel"
    }
    if action in actions_with_group_id:
        if len(data) < 3:
            await query.answer("شناسه گروه در این دکمه وجود ندارد.", show_alert=True)
            return
        try:
            chat_id = int(data[2])
        except (TypeError, ValueError):
            await query.answer("شناسه گروه نامعتبر است.", show_alert=True)
            return
        if chat_id != panel_chat_id:
            await query.answer("این دکمه متعلق به پنل دیگری است.", show_alert=True)
            return

    if action == "cancel_setup":
        setup = SETUPS.get(chat_id)
        if not setup or setup["panel_message_id"] != query.message.message_id:
            await query.answer("این پنل دیگر فعال نیست.", show_alert=True)
            return
        if user.id not in (setup["owner_id"], OWNER_ID):
            await query.answer("فقط سازنده پنل می‌تواند آن را لغو کند.", show_alert=True)
            return
        SETUPS.pop(chat_id, None)
        await query.answer("پنل لغو شد.")
        await query.edit_message_text("❌ پنل ساخت بازی لغو شد.")
        return

    if action in ("back_mode", "back_count", "mode", "count", "delivery", "voice"):
        setup = SETUPS.get(chat_id)
        if not setup or setup["panel_message_id"] != query.message.message_id:
            await query.answer("این پنل دیگر فعال نیست.", show_alert=True)
            return
        if user.id not in (setup["owner_id"], OWNER_ID):
            await query.answer("فقط سازنده پنل می‌تواند تنظیمات را تغییر دهد.", show_alert=True)
            return

        if action == "back_mode":
            await query.answer()
            await query.edit_message_text("حالت سؤال‌ها را انتخاب کن:", reply_markup=setup_keyboard(setup.get("voice", "female")))
            return
        if action == "back_count":
            await query.answer()
            await query.edit_message_text("تعداد سؤال برای هر بازیکن را انتخاب کن:", reply_markup=count_keyboard())
            return

        if len(data) < 3:
            await query.answer("اطلاعات انتخاب ناقص است.", show_alert=True)
            return
        value = data[2]

        if action == "voice":
            if value not in ("female", "male"):
                await query.answer("صدای انتخابی معتبر نیست.", show_alert=True)
                return
            setup["voice"] = value
            await query.answer("صدای مردانه انتخاب شد." if value == "male" else "صدای زنانه انتخاب شد.")
            await query.edit_message_reply_markup(reply_markup=setup_keyboard(value))
            return

        if action == "mode":
            if value not in QUESTIONS:
                await query.answer("حالت انتخابی معتبر نیست.", show_alert=True)
                return
            setup["mode"] = value
            await query.answer()
            await query.edit_message_text("تعداد سؤال برای هر بازیکن را انتخاب کن:", reply_markup=count_keyboard())
            return

        if action == "count":
            try:
                count = int(value)
            except ValueError:
                await query.answer("تعداد نامعتبر است.", show_alert=True)
                return
            if count not in QUESTION_COUNTS:
                await query.answer("تعداد انتخابی معتبر نیست.", show_alert=True)
                return
            setup["count"] = count
            await query.answer()
            await query.edit_message_text("سؤال‌ها کجا ارسال شوند؟", reply_markup=delivery_keyboard())
            return

        if action == "delivery":
            if value not in ("private", "group"):
                await query.answer("روش ارسال نامعتبر است.", show_alert=True)
                return
            if not setup["mode"] or not setup["count"]:
                await query.answer("ابتدا تنظیمات بازی را کامل کن.", show_alert=True)
                return

            game = {
                "owner_id": setup["owner_id"],
                "players": [user],
                "mode": setup["mode"],
                "question_count": setup["count"],
                "delivery": value,
                "voice": setup.get("voice", "female"),
                "progress": {user.id: 0},
                "used": {},
                "turn": 0,
                "current_user": None,
                "current_type": None,
                "current_question": None,
                "started": False,
                "panel_message_id": setup["panel_message_id"],
            }
            GAMES[chat_id] = game
            SETUPS.pop(chat_id, None)
            await query.answer()
            await query.edit_message_text(
                "🎮 <b>بازی حقیقت و جرأت PULSE ساخته شد!</b>\n\n"
                f"سازنده: {mention(user)}\n"
                f"حالت: {MODE_NAMES[game['mode']]}\n"
                f"سؤال برای هر بازیکن: {game['question_count']}\n"
                f"روش ارسال: {'خصوصی' if value == 'private' else 'داخل گروه'}\n"
                f"صدای گوینده: {'مردانه' if game['voice'] == 'male' else 'زنانه'}\n"
                "حداکثر بازیکنان: ۱۰\n\n"
                "برای ورود به بازی دکمه پیوستن را بزنید.\n"
                "حداقل دو بازیکن برای شروع لازم است.\n\n"
                f"<b>بازیکنان:</b>\n{roster_text(game)}",
                reply_markup=lobby_keyboard(),
                parse_mode="HTML",
            )
            return

    game = get_game(chat_id)
    if not game or game.get("panel_message_id") != query.message.message_id:
        await query.answer("این بازی دیگر فعال نیست.", show_alert=True)
        return

    game = get_game(chat_id)
    if not game or game.get("panel_message_id") != query.message.message_id:
        await query.answer("این بازی دیگر فعال نیست.", show_alert=True)
        return

    if action == "join":
        if game["started"]:
            await query.answer("بازی شروع شده است.", show_alert=True)
            return
        if get_player(game, user.id):
            await query.answer("قبلاً وارد بازی شده‌ای.", show_alert=True)
            return
        if len(game["players"]) >= MAX_PLAYERS:
            await query.answer("ظرفیت بازی تکمیل است.", show_alert=True)
            return
        game["players"].append(user)
        game["progress"][user.id] = 0
        await query.answer("به بازی پیوستی!")
        await edit_panel(
            chat_id, game, context,
            "🎮 <b>بازی حقیقت و جرأت PULSE</b>\n\n"
            f"حالت: {MODE_NAMES[game['mode']]}\n"
            f"سؤال برای هر بازیکن: {game['question_count']}\n"
            "برای شروع، حداقل دو بازیکن لازم است.\n\n"
            f"<b>بازیکنان ({len(game['players'])}/۱۰):</b>\n{roster_text(game)}",
            lobby_keyboard(),
        )
        return

    if action == "leave":
        if game["started"]:
            await query.answer("بازی شروع شده و امکان خروج وجود ندارد.", show_alert=True)
            return
        if user.id == game["owner_id"]:
            await query.answer("سازنده باید بازی را لغو کند.", show_alert=True)
            return
        player = get_player(game, user.id)
        if not player:
            await query.answer("شما عضو بازی نیستی.", show_alert=True)
            return
        game["players"].remove(player)
        game["progress"].pop(user.id, None)
        await query.answer("از بازی خارج شدی.")
        await edit_panel(
            chat_id, game, context,
            "🎮 <b>بازی حقیقت و جرأت PULSE</b>\n\n"
            f"حالت: {MODE_NAMES[game['mode']]}\n"
            f"سؤال برای هر بازیکن: {game['question_count']}\n"
            "برای شروع، حداقل دو بازیکن لازم است.\n\n"
            f"<b>بازیکنان ({len(game['players'])}/۱۰):</b>\n{roster_text(game)}",
            lobby_keyboard(),
        )
        return

    if action == "start":
        if not await is_manager(context, chat_id, user.id, game):
            await query.answer("فقط سازنده، ادمین گروه یا مالک ربات اجازه دارد.", show_alert=True)
            return
        if game["started"]:
            await query.answer("بازی قبلاً شروع شده است.", show_alert=True)
            return
        if len(game["players"]) < 2:
            await query.answer("برای شروع حداقل دو بازیکن لازم است.", show_alert=True)
            return
        random.shuffle(game["players"])
        game["started"] = True
        game["turn"] = 0
        await query.answer("بازی شروع شد!")
        await show_turn(chat_id, context)
        return

    if action == "cancel":
        if not await is_manager(context, chat_id, user.id, game):
            await query.answer("فقط مدیران بازی می‌توانند آن را لغو کنند.", show_alert=True)
            return
        GAMES.pop(chat_id, None)
        await query.answer("بازی لغو شد.")
        await query.edit_message_text("❌ بازی حقیقت و جرأت لغو شد.")
        return

    if not game["started"]:
        await query.answer("ابتدا بازی را شروع کنید.", show_alert=True)
        return

    if action == "next":
        if not await is_manager(context, chat_id, user.id, game):
            await query.answer("این گزینه فقط برای مدیران بازی است.", show_alert=True)
            return
        if game["current_user"] is None:
            await query.answer("نوبت فعالی وجود ندارد.", show_alert=True)
            return
        await query.answer("نوبت بعدی")
        await advance_turn(chat_id, context, skipped=True)
        return

    if user.id != game["current_user"]:
        await query.answer("این نوبت متعلق به شما نیست.", show_alert=True)
        return
    player = get_player(game, user.id)
    if player is None:
        await query.answer("بازیکن در این بازی پیدا نشد.", show_alert=True)
        return

    if action in ("truth", "dare"):
        key = (user.id, action)
        used = game["used"].setdefault(key, set())
        question = get_question(game["mode"], action, used)
        if question is None:
            await query.answer(
                "سؤال تازه و بدون تکرار در این بخش باقی نمانده است.",
                show_alert=True,
            )
            return
        game["current_type"] = action
        game["current_question"] = question
        await query.answer()
        await send_question(chat_id, player, game, context)
        return

    if action == "change":
        if not game["current_type"]:
            await query.answer("ابتدا حقیقت یا جرأت را انتخاب کن.", show_alert=True)
            return
        key = (user.id, game["current_type"])
        used = game["used"].setdefault(key, set())
        question = get_question(game["mode"], game["current_type"], used)
        if question is None:
            await query.answer(
                "سؤال تازه و بدون تکرار در این بخش باقی نمانده است.",
                show_alert=True,
            )
            return
        game["current_question"] = question
        await query.answer("سؤال جدید")
        await send_question(chat_id, player, game, context)
        return

    if action in ("done", "skip"):
        if not game["current_question"]:
            await query.answer("هنوز سؤالی انتخاب نشده است.", show_alert=True)
            return
        await query.answer("ثبت شد." if action == "done" else "رد شد.")
        await advance_turn(chat_id, context, skipped=(action == "skip"))
        return

    await query.answer("دستور ناشناخته است.", show_alert=True)


def register_handlers(application):
    application.add_handler(CommandHandler("truthdare", start_game))
    application.add_handler(CallbackQueryHandler(game_callback, pattern=r"^td:"))
        
