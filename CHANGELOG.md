# Changelog

## 0.2.0-alpha.1 — فاز ۲
- پنل‌های Django SSR با Bootstrap RTL، فونت محلی، فرم‌های واقعی و CSP.
- تنظیمات provider با Fernet/MultiFernet و کلید مستقل محیط؛ secret masking.
- OTP hashed/peppered با django-otp، TTL، cooldown، backoff و atomic single-use.
- ارسال غیرهم‌زمان کاوه‌نگار با django-q2/ORM broker، signed tasks و worker همان image.
- delegation محدود به permission subset، منع self-escalation و حفظ profile حساب موجود.
- installer/upgrade با worker و encryption key، cleanup امنیتی و تست PostgreSQL concurrency.
- live SMS و enrollment دوره هنوز نیازمند مرحله/تست مربوط‌اند؛ هیچ stable اعلام نشده است.

## 0.1.0-alpha.2 — تکمیل foundation
- ثبت تصمیم SSR Modular Monolith و package-first با ارزیابی source.
- ارتقای actionهای CI و release notes مستقل هر checkpoint.

## 0.1.0-alpha.1 — فاز ۱
- هسته modular Django/PostgreSQL و custom phone user.
- نقش، capability، سازمان، grant با scope سازمان/دوره و policy deny-by-default.
- پنل superadmin فارسی واقعی؛ ورود API مدیریت با CSRF و rate limit دیتابیس.
- audit، health دیتابیس، migrations و seed idempotent.
- Docker/Compose، TLS proxy، installer Ubuntu 24.04، backup و upgrade.
- CI روی PostgreSQL، lint، security/dependency/secret checks، prerelease و approval-gated promotion.
- قوانین ایجنت، معماری مرحله‌ای و بررسی رسمی PlugNMeet.
- رفع آسیب‌پذیری‌های dependency کشف‌شده در بررسی اولیه؛ ارتقای DRF به شاخه اصلاح‌شده 3.18.

این نسخه شامل دوره، OTP، وبینار عملیاتی، آزمون یا گزارش نهایی نیست و stable اعلام نشده است.
