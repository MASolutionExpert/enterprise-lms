# v0.2.0-alpha.1 — فاز دوم: پنل یکپارچه و ورود امن

پنل‌های Django SSR با Bootstrap RTL محلی، مدیریت سازمان/اعضا/نقش‌ها، تنظیمات رمزنگاری‌شده SMS/PlugNMeet و OTP hashed تک‌مصرفی پیاده شدند. React/Node frontend یا رابط JWT/CORS جدا نداریم.

django-otp، cryptography، django-csp، django-bootstrap5 و django-q2 به کار گرفته شدند. SMS از worker همان monolith و ORM broker PostgreSQL ارسال می‌شود؛ task فقط ID دارد و payload موقت رمزنگاری‌شده پس از claim پاک می‌شود. API key و OTP در HTML/session/log نیستند. delegation دارای subset permission و کنترل cross-tenant است.

ارزیابی source و رد گزینه‌های نامناسب در docs/PACKAGE-DECISIONS.md و شرح کامل فاز/نصب/پذیرش در docs/PHASE-2.md است. در نصب تازه role operator دارای users.manage است؛ نقش‌های نصب موجود بی‌اجازه افزایش مجوز نمی‌گیرند.

این prerelease است، نه stable. کلید و template واقعی کاوه‌نگار هنوز ارائه نشده و ارسال live تأیید نشده است. allowlist ورود learner فعلاً grant learner است؛ enrollment، دوره، کلاس، آزمون و گزارش در فازهای بعد هستند و عضویت سازمان اجازه شرکت در آنها نیست. ادامه فاز سوم و stable نیازمند تأیید مالک است.
۷۰ تست PostgreSQL، بررسی امنیت/migration، audit وابستگی، checksum assetها و مرورگر RTL موفق شدند. worker واقعی task نگهداری را اجرا کرد. installer archive و checksum فقط پس از موفقیت GitHub CI منتشر می‌شوند.
