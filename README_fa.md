<div align="center" dir="rtl">

# Anki Card Generator: ساخت فلش‌کارت انکی برای هر زبانی

**فهرست لغت اکسل یا متنی را به دک کامل انکی (Anki) تبدیل کن؛ همراه با معنی، عکس و تلفظ صوتی. برای نروژی و انگلیسی مدخل کامل دیکشنری هم دارد، با جملهٔ مثال و جدول صرف.**

[![Release](https://img.shields.io/github/v/release/mjbahonar/Anki-Card-Generator)](https://github.com/mjbahonar/Anki-Card-Generator/releases)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

[English](README.md) · **فارسی**

[شروع سریع](#quick-start) · [آموزش](docs/guide_fa.md) · [دک‌های آماده](#decks) · [یادداشت انتشار](CHANGELOG.md)

<img src="docs/images/cards.png" alt="فلش‌کارت انکی برای لغت نروژی bok: روی کارت، و پشت کارت با معنی، جدول صرف و تلفظ در حالت روشن و تیره" width="820">

</div>

<div dir="rtl">

Anki Card Generator یک برنامهٔ رایگان و متن‌باز پایتون برای یادگیری زبان است. لغت‌ها را در اکسل یا یک فایل متنی می‌نویسی؛ برنامه آن‌ها را در دیکشنری‌هایی که انتخاب کرده‌ای پیدا می‌کند و یک فایل <code dir="ltr">.apkg</code> برای Anki و AnkiDroid می‌سازد. به درد یادگیری نروژی (بوکمول یا نینوشک) با معنی فارسی، انگلیسی یا اوکراینی، یادگیری انگلیسی، و هر زبان دیگری با Google Translate می‌خورد.

## امکانات

- **۱۴ منبع** برای لغت‌های نروژی و انگلیسی، از جمله Lexin، Bokmålsordboka، Oxford، Cambridge و Fastdic؛ برای زبان‌های دیگر Google Translate، عکس و صدای گوگل
- **تلفظ** با صدای ضبط‌شدهٔ دیکشنری یا صدای گوگل
- **هفت نوع کارت**: لغت، نوشتن، گفتن، شنیدن، جای خالی و دو نوع یادآوری
- **هفت ظاهر** برای کارت‌ها، هر کدام روشن و تیره
- **شکل‌های صرف‌شده**: *gikk* مدخل *gå* را پیدا می‌کند، و کلمه‌ای که چند چیز است همه را فهرست می‌کند؛ روی هر کدام بزنی به مدخلش می‌روی
- **پنجرهٔ تنظیمات** به فارسی و انگلیسی با سه ظاهر (آرام، کلاسیک و macOS)، بدون نیاز به ویرایش فایل
- **ذخیرهٔ نتیجه‌ها**: لغتی که یک بار پیدا شده دوباره دانلود نمی‌شود

<a id="quick-start"></a>

## شروع سریع

پروژه را دانلود یا کلون کن.

**۱. برنامه را باز کن.** در ویندوز روی `Start.bat` دوبار کلیک کن. در سیستم‌های دیگر یا از ترمینال، [پایتون ۳٫۱۱ یا جدیدتر](https://www.python.org/downloads/) را نصب کن و در پوشهٔ برنامه این را بزن:

</div>

```powershell
python main.py --gui
```

<div dir="rtl">

بار اول هر چه کم باشد دانلود می‌شود: بسته‌های پایتون و بعد یک مرورگر برای خواندن دیکشنری‌ها (Chromium، حدود ۳۲۰ مگابایت). اگر پایتون نداشته باشی، `Start.bat` پیشنهاد می‌کند نصبش کند. پیشرفت دانلود در صفحهٔ **نصب و آدرس‌ها** دیده می‌شود. اگر می‌خواهی کروم یا اجِ خودت استفاده شود، همان‌جا **توقف** را بزن و آن را در «مرورگر برنامه» انتخاب کن.

**۲. لغت‌ها را بنویس.** در صفحهٔ نصب و آدرس‌ها **ساختن از روی قالب** را بزن و لغت‌ها را در فایل تازهٔ `Input.xlsx` زیر `Word` بنویس. بقیهٔ ستون‌ها اختیاری‌اند. فایل خودت را هم می‌توانی انتخاب کنی.

**۳. دکمهٔ اجرا را بزن.** زبان پنجره پایین نوار کناری عوض می‌شود.

در صفحهٔ نصب و آدرس‌ها همهٔ فایل‌ها و پوشه‌های برنامه (پایگاه داده، صدا، خروجی، رسانهٔ Anki و استایل کارت) و کلید آیکون منوی استارت و دسکتاپ هم هست. برای نوار وظیفه، در منوی استارت روی آن راست‌کلیک کن و **Pin to taskbar** را بزن. پنجرهٔ سیاه برنامه کوچک‌شده باز می‌شود؛ بستنش برنامه را می‌بندد.

**۴. دک را وارد کن.** فایل <code dir="ltr">.apkg</code> را از پوشهٔ `Output` در Anki یا AnkiDroid باز کن.

تنظیمات پیش‌فرض برای لغت نروژی با معنی انگلیسی از Lexin است. برای لغت انگلیسی یا دیکشنری‌های دیگر [آموزش](docs/guide_fa.md#languages) را ببین.

<img src="docs/images/settings-window-fa.png" alt="صفحهٔ دیکشنری‌ها در پنجرهٔ تنظیمات" width="820">

## نوع کارت‌ها

با پر کردن ستون `Type`، آن ردیف به تمرین تبدیل می‌شود. [روش نوشتن هر نوع](docs/guide_fa.md#exercise-cards)

<img src="docs/images/exercises.png" alt="کارت‌های تمرین: reverse، type، gap، sentence و listen" width="100%">

## ظاهر کارت‌ها

<img src="docs/images/card-styles.png" alt="یک کارت در هفت ظاهر، و ظاهر Colours در حالت تیره" width="820">

<a id="decks"></a>

## دک‌های آمادهٔ انکی

با همین برنامه ساخته شده‌اند و آمادهٔ وارد کردن‌اند:

| دک | کارت‌ها | دانلود |
| --- | --- | --- |
| [لغت‌های NTNU NOW1](Created%20Decks/NTNU-NOW1/readme.md) | ۱۲۸۴ لغت نروژی، به ترتیب درس | [<code dir="ltr">.apkg</code>](https://github.com/mjbahonar/Anki-Card-Generator/raw/main/Created%20Decks/NTNU-NOW1/NOW1.apkg) · [AnkiWeb](https://ankiweb.net/shared/info/630357078) |
| [فعل‌های بی‌قاعدهٔ نروژی](Created%20Decks/Norwegian%20Irregular%20Verbs/readme.md) | ۷۲ فعل، از پرکاربردترین | [<code dir="ltr">.apkg</code>](https://github.com/mjbahonar/Anki-Card-Generator/raw/main/Created%20Decks/Norwegian%20Irregular%20Verbs/Norwegian%20Irregular%20Verbs.apkg) · [AnkiWeb](https://ankiweb.net/shared/info/1268460783) |

## درخواست‌ها و دک‌های شما

- **زبان یا دیکشنری دیگری می‌خواهی؟** [یک Issue باز کن](https://github.com/mjbahonar/Anki-Card-Generator/issues/new) و نام زبان یا آدرس دیکشنری را بنویس.
- **با این برنامه دک ساخته‌ای؟** اگر دوست داشتی، [یک Issue باز کن](https://github.com/mjbahonar/Anki-Card-Generator/issues/new) و فایل <code dir="ltr">.apkg</code> (به‌صورت zip) یا لینکش را بفرست تا آن را در دک‌های آمادهٔ بالا بگذاریم.

## پرسش‌ها

**روی گوشی هم کار می‌کند؟** خروجی یک فایل معمولی <code dir="ltr">.apkg</code> است که انکی کامپیوتر، AnkiDroid و AnkiMobile آن را وارد می‌کنند.

**می‌توانم کارت نروژی با معنی فارسی بسازم؟** بله. زبان ترجمهٔ Lexin را فارسی بگذار.

**برای آلمانی، اسپانیایی یا زبان دیگری هم هست؟** بله. زبان مبدأ را تنظیم کن و Google Translate را روشن کن، و اگر خواستی عکس را هم؛ معنی خودت را هم می‌توانی در اکسل بنویسی. دیکشنری‌های کامل فقط برای نروژی و انگلیسی‌اند.

**برای لغت انگلیسی هم هست؟** بله، با Oxford، Cambridge، Fastdic و چند دیکشنری دیگر. [آموزش](docs/guide_fa.md#languages) را ببین.

**حساب کاربری یا کلید API می‌خواهد؟** نه.

## راهنماها

- [آموزش](docs/guide_fa.md): از فهرست لغت تا دک آماده
- [راهنمای فنی](docs/technical_fa.md): همهٔ تنظیمات، رفع خطا و توسعه
- [راهنمای پایگاه داده](docs/database_fa.md): استفاده از داده‌های ذخیره‌شده در برنامه‌های خودت

## مجوز

کد با [مجوز MIT](LICENSE) منتشر شده است. محتوا و صدای دیکشنری‌ها متعلق به ناشران آن‌هاست.

</div>
