# گزارش تحویل فاز اول

## نسخه و دامنه
نسخه پیشنهادی تحویل: **v0.1.0-alpha.1 — prerelease**. این فاز تنها هسته واقعی قابل توسعه سامانه است، نه سامانه کامل آموزش سازمانی. هیچ داده نمایشی، OTP شبیه‌سازی‌شده، اتاق وبینار جعلی یا آزمون نمونه به‌عنوان قابلیت عملیاتی ارائه نشده است.

## خروجی‌های ساخته‌شده
1. backend modular با Django LTS، API نسخه‌دار، PostgreSQL و migrationهای واقعی.
2. user تلفنی E.164، نرمال‌سازی فارسی/عربی، یکتایی شماره و password hash استاندارد.
3. سازمان‌ها، permission catalog، نقش‌های template/سازمانی و grant دارای scope؛ deny-by-default.
4. پنل superadmin فارسی واقعی برای مدیریت کاربران/سازمان/نقش/grant؛ پنل global برای اپراتور بسته است.
5. ورود/خروج API مدیریتی با CSRF، session، سقف تلاش و قفل سطرهای rate limit در PostgreSQL.
6. audit غیرقابل تغییر از UI، health check اتصال database، seed idempotent.
7. نصب Docker/Compose با PostgreSQL، Gunicorn، Caddy/TLS، تولید secrets، backup و upgrade.
8. pipeline CI، بسته prerelease با checksum و promotion stable نیازمند owner review.
9. قانون ایجنت، نقشه راه و پژوهش مستند اتصال PlugNMeet.

## آزمون‌ها
۳۱ تست integration/unit با **PostgreSQL 17 واقعی** اجرا شده است؛ پوشش موارد شامل cross-tenant، grant تکراری، scope دوره، role مخرب از bulk update، inactiveها، CSRF، ورود واقعی، learner password denial، admin isolation، audit، rate limit و database outage است.

بررسی اولیه dependency پنج آسیب‌پذیری شناخته‌شده در نسخه قدیمی DRF یافت؛ dependency به نسخه اصلاح‌شده 3.18.3 ارتقا و lockfile بازتولید شد. اجرای نهایی pip-audit هیچ آسیب‌پذیری شناخته‌شده‌ای گزارش نکرد؛ lint، deployment security check و migration consistency موفق بودند. Docker image ساخته شد و مشکل permission پوشه staticfiles پیش از تحویل اصلاح شد. Compose schema و secret scan تاریخچه Git نیز موفق بودند. نتیجه GitHub CI جدا از این تست‌های محلی بررسی می‌شود؛ checklist پذیرش روی سرور مالک هنوز اجرا نشده است.

## PlugNMeet
مقادیر پایه لازم: URL سرور، API Key، API Secret، URL client، webhook عمومی HTTPS و defaults اتاق. API رسمی با `API-KEY` و `HASH-SIGNATURE` حاصل HMAC-SHA256 روی JSON خام کار می‌کند. webhook الگوی JWT + SHA256 بدنه دارد؛ صرف HMAC header API برای webhook کافی نیست. `session_ended` پایان authoritative است. جزئیات و منابع در PLUGNMEET.md.

## چک‌لیست پذیرش مالک روی سرور واقعی
- [ ] نصب تازه روی Ubuntu 24.04 بدون رمز پیش‌فرض و بدون حذف دیتابیس قبلی.
- [ ] HTTPS و certificate دامنه صحیح؛ app و db مستقیماً از اینترنت در دسترس نباشند.
- [ ] ساخت superadmin با شماره canonical و ورود موفق به admin فارسی.
- [ ] ایجاد دو سازمان، اپراتور و grant؛ دسترسی فقط به سازمان مجاز.
- [ ] اپراتور با is_staff اما بدون is_superuser نتواند وارد admin کل شود.
- [ ] غیرفعال‌کردن grant/role/سازمان دسترسی API را بلافاصله لغو کند.
- [ ] health قطع database را 503 نشان دهد؛ داده‌ها پس از restart containerها حفظ شوند.
- [ ] backup تولید و restore روی محیط آزمایشی مستقل بررسی شود.
- [ ] prerelease artifact و SHA256SUMS از GitHub دریافت و تطبیق داده شوند.
- [ ] تأیید صریح نسخه و، جداگانه، اجازه شروع فاز ۲ داده شود.

## فاز بعد، فقط با تأیید
فاز ۲: تنظیمات امن providerها و SMS واقعی، OTP تک‌مصرفی و محدودیت‌ها، پنل‌های اصلی فارسی RTL و مدیریت نقش/scope بدون privilege escalation. قبل از آن باید provider پیامک، اطلاعات template/API از مسیر امن، دامنه واقعی و نسخه سیستم‌عامل سرور مشخص شوند.

مرحله پایانی پروژه فاز ۷ است و هنوز شروع نشده است. بعد از هر فاز، هم برای پذیرش و هم برای شروع فاز بعد منتظر تأیید مالک می‌مانیم.
