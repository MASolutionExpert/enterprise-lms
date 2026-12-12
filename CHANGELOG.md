# Changelog

## 0.6.0-alpha.1 — فاز ۶
- گزارش دوره با مجوز مستقل reports.read و reports.export در scope دوره/سازمان؛ کش خصوصی، CSRF، throttle و audit بدون داده شخصی.
- محاسبه deterministic حضور از رویدادهای معتبر، مرتب‌سازی دیررس، اتصال‌های SID مستقل و union بازه‌ها؛ عدم دوبرابرشماری اتصال هم‌زمان، پایان جلسه و زمان گزارش سقف‌اند.
- گزارش موقت/هشدار کیفیت داده، حفظ فراگیر لغوشده، نمره نهایی واقعی؛ نوبت فعال یا شرکت‌نکرده صفر نمایشی ندارد.
- خروجی openpyxl چهاربرگه فارسی/RTL، متن امن ضد formula injection، شماره text، فیلتر مشترک و دانلود همه نتایج منطبق مستقل از صفحه.
- ایندکس PostgreSQL session/occurred_at، صفحه‌بندی ۵۰ نفر، سقف منابع و خطای صریح به‌جای truncation.
- ۳۵ تست جدید حضور، scope/IDOR، Excel واقعی، CSRF، لغو مجوز حین ساخت فایل، زمان/رویداد دیررس، pagination و query bound؛ راهنمای پذیرش فاز ۶.

## 0.5.0-alpha.1 — فاز ۵، آزمون
- بررسی source/license گزینه‌های quiz/survey؛ استفاده از django-formtools 2.7 برای preview/revalidation و Django forms/formset/ORM؛ نه ادعای پوشش ۸۰٪ اثبات‌نشده.
- Exam/Question/Choice/Attempt/Answer با migration و constraintهای PostgreSQL، یک نوبت کاربر و ساختار منتشرشده غیرقابل ویرایش.
- تک‌گزینه‌ای/چندگزینه‌ای، ۱..۱۰۰ سؤال و ۲..۸ گزینه، امتیاز دقیق مجموعه درست؛ بدون نمره منفی/جزئی.
- ورودی نام/شماره با OTP واقعی و enrollment، scope exams.manage و منع IDOR؛ کلید پاسخ در صفحات/JSON فراگیر نیست.
- autosave اتمیک و revision ضد بازنویسی، مرور HMAC متصل به user/attempt، ارسال idempotent و نمره فقط server-side.
- deadline سرور با سقف پایان دوره/آزمون، expiration از داده ذخیره‌شده و job واقعی django-q2؛ پنل RTL responsive و نتیجه خصوصی.
- نصب/آپدیت همان فرمان قبلی با حفظ DB/volume/کلیدها؛ گزارش تجمیعی و Excel هنوز فاز بعد هستند.

## 0.4.0-alpha.1 — فاز ۴، اتصال PlugNMeet
- ماژول webinar/session/participant/event با migration و constraintهای PostgreSQL؛ تنها یک جلسه باز در هر دوره.
- ایجاد، بررسی وضعیت، پایان و صدور join token با HMAC رسمی؛ timeout به وضعیت نامطمئن تبدیل می‌شود، نه موفقیت نمایشی.
- HTTPS با IP عمومی pinشده و اعتبارسنجی hostname/SNI؛ منع SSRF، redirect، retry خودکار و پاسخ بزرگ/فشرده.
- ورود learner فقط با session پیامکی تأییدشده، enrollment فعال و بازه دوره؛ moderator فقط با webinars.manage در scope همان دوره.
- JWT HS256 و hash بدنه وب‌هوک، snapshot رمزنگاری‌شده کلید هر جلسه، رویداد idempotent و پایان authoritative.
- پنل SSR فارسی/RTL تنظیمات و عملیات وبینار، تست واقعی TLS و تست قرارداد/دسترسی روی PostgreSQL.
- سیاست Referrer صفحه فرم same-origin برای سازگاری CSRF؛ no-referrer فقط redirect توکن، با حفظ header backend در Caddy.
- نصب/آپدیت همان فرمان ثابت؛ PlugNMeet خارجی، آزمون و محاسبه گزارش حضور هنوز خارج این فاز هستند.

## 0.3.0-alpha.2 — اصلاح نصب و چرخه عمر داده
- قانون انتشار prerelease در پایان هر تغییر قابل تحویل؛ stable/latest فقط با تأیید صریح مالک.
- setup ثابت برای نصب اولیه یا update خودکار به جدیدترین release کامل preview؛ stable و نسخه دقیق اختیاری.
- دانلود bootstrap از همان release با checksum/digest؛ انتخاب SemVer به‌جای latest API که prerelease را حذف می‌کند.
- update نسخه برابر بدون build/migration/restart؛ جلوگیری از downgrade و حفظ .env/project/volume.
- بررسی نام/mount و وجود volumeهای فعلی و ثبات major PostgreSQL پیش از build/backup؛ رد برخورد volume در نصب تازه.
- تست واقعی PostgreSQL marker بعد از recreate کانتینر/تغییر directory release در CI؛ راهنمای کامل نصب و recovery.

## 0.3.0-alpha.1 — فاز ۳ (کاندید)
- Course/Enrollment با migration، کنترل course scope واقعی، transaction و audit.
- شماره تکی/لیست/Excel با openpyxl و defusedxml، گزارش خطای ردیف، dedup و import اتمیک.
- OTP و داشبورد learner فقط بر پایه enrollment مجاز و session SMS تأییدشده؛ نقش learner به تنهایی ورود نمی‌دهد.
- پنل SSR دوره، فراگیران، لغو/فعال‌سازی و pagination بدون داده نمایشی.
- نصاب standalone با whiptail، پیش‌نیاز خودکار Ubuntu/Docker، انتخاب release+SHA256، menu عملیات و recovery امن.
- api/worker غیرroot و filesystem فقط‌خواندنی؛ CI bootstrap تعاملی Ubuntu 24.04 افزوده شد.
- انتشار فقط پس از تأیید دسترسی GitHub و موفقیت CI؛ live SMS/TLS سرور مالک هنوز تأیید نشده‌اند.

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
