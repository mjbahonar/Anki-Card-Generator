<div align="center" dir="rtl">

# Anki Card Generator

**یک فهرست سادهٔ لغت را به دک کامل Anki تبدیل کن؛ همراه با معنی دیکشنری، مثال و تلفظ.**

[![Release](https://img.shields.io/github/v/release/mjbahonar/Anki-Card-Generator)](https://github.com/mjbahonar/Anki-Card-Generator/releases)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

[English](README.md) · **فارسی**

[شروع سریع](#quick-start) · [آموزش](docs/guide_fa.md) · [دک‌های آماده](#decks) · [یادداشت انتشار](CHANGELOG.md)

<img src="docs/images/cards.png" alt="کارت لغت bok: روی کارت، و پشت کارت در حالت روشن و تیره" width="820">

</div>

<div dir="rtl">

لغت‌ها را در اکسل یا یک فایل متنی می‌نویسی. برنامه آن‌ها را در دیکشنری‌هایی که انتخاب کرده‌ای پیدا می‌کند و یک فایل <code dir="ltr">.apkg</code> برای Anki و AnkiDroid می‌سازد.

## امکانات

- **۱۴ منبع** برای لغت‌های نروژی و انگلیسی، از جمله Lexin، Bokmålsordboka، Oxford، Cambridge و Fastdic
- **تلفظ** با صدای ضبط‌شدهٔ دیکشنری یا صدای گوگل
- **شش نوع کارت**: لغت، نوشتن، گفتن، شنیدن، جای خالی و یادآوری
- **هفت ظاهر** برای کارت‌ها، هر کدام روشن و تیره
- **پنجرهٔ تنظیمات** به فارسی و انگلیسی، بدون نیاز به ویرایش فایل
- **ذخیرهٔ نتیجه‌ها**: لغتی که یک بار پیدا شده دوباره دانلود نمی‌شود

<a id="quick-start"></a>

## شروع سریع

به [پایتون ۳٫۱۱ یا جدیدتر](https://www.python.org/downloads/) نیاز داری. پروژه را دانلود یا کلون کن و ترمینال را در پوشهٔ آن باز کن.

**۱. نصب** (فقط یک بار)

</div>

```powershell
python -m pip install -r requirements.txt
python -m playwright install chromium
```

<div dir="rtl">

**۲. لغت‌ها را بنویس.** از `Template.xlsx` یک کپی با نام `Input.xlsx` بساز و لغت‌ها را زیر `Word` بنویس. بقیهٔ ستون‌ها اختیاری‌اند.

**۳. پنجرهٔ تنظیمات را باز کن** و دکمهٔ **اجرا** را بزن. زبان پنجره پایین نوار کناری عوض می‌شود.

</div>

```powershell
python main.py --gui
```

<div dir="rtl">

**۴. دک را وارد کن.** فایل <code dir="ltr">.apkg</code> را از پوشهٔ `Output` در Anki یا AnkiDroid باز کن.

تنظیمات پیش‌فرض برای لغت نروژی با معنی انگلیسی از Lexin است. برای لغت انگلیسی یا دیکشنری‌های دیگر [آموزش](docs/guide_fa.md#languages) را ببین.

<img src="docs/images/settings-window-fa.png" alt="صفحهٔ دیکشنری‌ها در پنجرهٔ تنظیمات" width="820">

## نوع کارت‌ها

با پر کردن ستون `Type`، آن ردیف به تمرین تبدیل می‌شود. [روش نوشتن هر نوع](docs/guide_fa.md#exercise-cards)

<img src="docs/images/exercises.png" alt="کارت‌های تمرین: reverse، type، gap، sentence و listen" width="100%">

## ظاهر کارت‌ها

<img src="docs/images/card-styles.png" alt="یک کارت در هفت ظاهر، و ظاهر Colours در حالت تیره" width="820">

<a id="decks"></a>

## دک‌های آماده

با همین برنامه ساخته شده‌اند و آمادهٔ وارد کردن‌اند:

| دک | کارت‌ها | دانلود |
| --- | --- | --- |
| [لغت‌های NTNU NOW1](Created%20Decks/NTNU-NOW1/readme.md) | ۱۲۸۴ لغت نروژی، به ترتیب درس | [<code dir="ltr">.apkg</code>](https://github.com/mjbahonar/Anki-Card-Generator/raw/main/Created%20Decks/NTNU-NOW1/NOW1.apkg) · [AnkiWeb](https://ankiweb.net/shared/info/630357078) |
| [فعل‌های بی‌قاعدهٔ نروژی](Created%20Decks/Norwegian%20Irregular%20Verbs/readme.md) | ۷۲ فعل، از پرکاربردترین | [<code dir="ltr">.apkg</code>](https://github.com/mjbahonar/Anki-Card-Generator/raw/main/Created%20Decks/Norwegian%20Irregular%20Verbs/Norwegian%20Irregular%20Verbs.apkg) · [AnkiWeb](https://ankiweb.net/shared/info/1268460783) |

## راهنماها

- [آموزش](docs/guide_fa.md): از فهرست لغت تا دک آماده
- [راهنمای فنی](docs/technical_fa.md): همهٔ تنظیمات، رفع خطا و توسعه
- [راهنمای پایگاه داده](docs/database_fa.md): استفاده از داده‌های ذخیره‌شده در برنامه‌های خودت

## مجوز

کد با [مجوز MIT](LICENSE) منتشر شده است. محتوا و صدای دیکشنری‌ها متعلق به ناشران آن‌هاست.

</div>
