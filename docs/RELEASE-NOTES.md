# v0.1.0-alpha.2 — تکمیل تصمیم‌های foundation

این checkpoint تصمیم SSR Modular Monolith و package-first تأییدشده توسط مالک را ثبت می‌کند. UI یکپارچه Django Templates با Bootstrap RTL محلی انتخاب شد؛ React/Node frontend و رابط JWT/CORS جدا نداریم.

ارزیابی source برای django-otp، allauth، phone-verify، cryptography، CSP، Bootstrap و SDK کاوه‌نگار ثبت شد. محدودیت ذخیره کد plaintext و timeout/credential exposure SDK فعلی پنهان نشده است. منطق سازمانی با glue حداقلی روی primitiveهای نگهداری‌شده ساخته می‌شود.

قوانین ایجنت، ADR و دفتر package decisions اضافه شدند. actionهای CI به releaseهای رسمی فعلی ارتقا یافتند. این prerelease به معنای تکمیل OTP/UI فاز ۲ یا تأیید سرور واقعی نیست. ورود به فاز ۲ توسط مالک مجاز شده، اما stable همچنان منتظر پذیرش واقعی است.
