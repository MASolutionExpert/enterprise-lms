# فاز دوم — هویت، تنظیمات امن و پنل یکپارچه

نسخه: v0.2.0-alpha.1. مالک شروع این فاز را مجاز کرده است؛ هیچ stable یا پذیرش روی سرور واقعی هنوز اعلام نشده است.

## معماری نهایی فرانت این فاز
Django SSR Modular Monolith: Template و Form در همان executable بک‌اند، Bootstrap 5.3.9 RTL و فونت Vazirmatn به‌صورت self-hosted، CSS اختصاصی و JavaScript استاندارد. هیچ React/Next، Node server، CDN، CORS یا JWT واسطه پنل‌ها نداریم. API مدیریت موجود با همان service احراز هویت استفاده می‌شود.

worker ارسال از همان source/image و database برنامه است؛ تفکیک process برای کار background، برنامه را به microservice جدا تبدیل نمی‌کند. صف با django-q2 و ORM broker روی PostgreSQL اجرا می‌شود و Redis لازم نیست.

## قابلیت‌های واقعی
- صفحه ورود مدرن فارسی، ورود مدیریتی، OTP و dashboardهای متناسب با نوع حساب.
- پنل superadmin اختصاصی: ایجاد سازمان، نمای ساختار واقعی و تنظیمات SMS/PlugNMeet؛ admin داخلی همچنان فقط برای superadmin است.
- پنل سازمان: فهرست اعضا، افزودن عضو، نقش‌های اختصاصی و لغو grant با کنترل subset permission.
- پنل learner: ورود SMS، هویت session و نمایش سازمان‌های مجاز؛ دوره ساختگی یا تعداد/نمودار ساختگی وجود ندارد.
- provider کاوه‌نگار با lookup رسمی، مقصد ثابت HTTPS، timeout محدود، منع redirect/retry خودکار ارسال و sanitization خطا.
- ذخیره اسرار provider با cryptography Fernet/MultiFernet و کلید مستقل server environment؛ UI مقدار قدیمی یا ciphertext را نمایش نمی‌دهد.
- تنظیم URL/APIهای PlugNMeet ذخیره می‌شود؛ اتصال، room/token و webhook هنوز فاز چهارم هستند.
- CSP با django-csp و assetهای محلی؛ CSRF، session rotation، password validation و escaping template.

## امنیت OTP و ارسال
django-otp Device/CooldownMixin/ThrottlingMixin استفاده می‌شود؛ plugin اختصاصی hash، TTL و atomic consume را اضافه می‌کند. verification code با salted_hmac مبتنی بر Django secret و password hasher Django ذخیره می‌شود؛ plaintext code در database، session، queue args یا log نیست.

برای ارسال غیرهم‌زمان، یک ciphertext موقت Fernet در device نگهداری می‌شود؛ هنگام claim ارسال پاک می‌شود. احراز هویت فقط بر hash است. task امضاشده django-q2 تنها device ID و challenge UUID دارد. worker پیش از ارسال، TTL و eligibility را دوباره بررسی می‌کند. jobهای stale یا تکراری هیچ پیامک اضافی نمی‌سازند. اگر worker بعد از claim crash کند، ارسال خودکار دوباره انجام نمی‌شود؛ درخواست تازه کاربر با رعایت cooldown لازم است.

TTL: ۱۸۰ ثانیه؛ cooldown: ۶۰ ثانیه؛ حداکثر ۵ خطای کد و backoff تصاعدی؛ ارسال حداکثر ۳ بار برای شماره در ۱۵ دقیقه، ۲۰ درخواست برای IP در ۱۵ دقیقه و سقف جهانی ۵۰۰. پاسخ درخواست شماره مجاز/نامجاز یکسان است و network SMS زمان پاسخ درخواست ورود را تعیین نمی‌کند؛ تضمین زمان کاملاً constant-time در کل شبکه ادعا نمی‌شود.

کد مصرف‌شده دوباره پذیرفته نمی‌شود؛ دو verify هم‌زمان با select_for_update در PostgreSQL فقط یک موفقیت دارند. challenge از session گرفته می‌شود؛ فرم قادر به انتخاب user/challenge دلخواه نیست. درخواست شماره نامجاز حساب نمی‌سازد یا SMS نمی‌فرستد. cleanup هر ۵ دقیقه hash/ciphertext منقضی و پنجره‌های قدیمی rate limit را پاک می‌کند.

## مرز دسترسی learner تا فاز سوم
چون دوره و enrollment هنوز وجود ندارند، login allowlist فعلی فقط grant فعال الگوی مشترک learner بدون permission مدیریتی در سازمان فعال است. این عضویت **اجازه شرکت در هیچ کلاس یا آزمونی نیست**. در فاز سوم eligibility ورود از enrollment فعال مشتق و دسترسی هر دوره جدا enforce می‌شود؛ نقش یا لینک عمومی جای enrollment را نمی‌گیرد. کاربر staff یا superadmin نمی‌تواند از مسیر learner OTP وارد شود.

## امنیت delegation
- مدیر فقط permissionهای زیرمجموعه scope سازمانی خودش را می‌تواند واگذار کند.
- نقش اختصاصی مربوط به سازمان دیگر، تغییر template مشترک از پنل اپراتور، تغییر نقش فعال خود و تغییر grant خود/سوپرادمین ممنوع است.
- افزودن شماره‌ای که حساب موجود دارد، نام، رمز و وضعیت global آن را تغییر نمی‌دهد.
- تبدیل حساب موجود learner به مدیریتی فقط با اقدام superadmin در مدیریت داخلی انجام می‌شود؛ role assignment به تنهایی پرچم global را تغییر نمی‌دهد.
- ثبت learner رمز ثابت ایجاد نمی‌کند؛ permissionهای مدیریتی برای حساب غیرstaff حتی در grant اشتباه deny هستند.
- دسترسی cross-tenant در view/service بررسی می‌شود؛ مخفی بودن دکمه تنها کنترل امنیت نیست.

برای نصب تازه، template operator دارای users.manage است تا learner اضافه کند، اما roles.manage ندارد. نصب موجود با seed خودکار permission جدید نمی‌گیرد؛ superadmin باید users.manage را با تصمیم صریح به نقش موردنظر بدهد.

## نصب و ارتقا
نصاب Ubuntu 24.04 همچنان تمام وابستگی‌ها را راه‌اندازی می‌کند. upgrade ابتدا backup می‌گیرد و کلید Fernet مستقل را فقط در صورت نبودن به .env اضافه می‌کند؛ کلید موجود overwrite نمی‌شود. سپس app/worker/proxy متوقف، migration/seed اجرا و static assets تازه‌سازی می‌شود.

Compose: PostgreSQL private، API private، Caddy ورودی public؛ فقط worker برای ارسال SMS egress اینترنتی دارد. qcluster به‌صورت service restartable اجرا می‌شود. برای مانیتورینگ، وضعیت worker، log qcluster، queue lag و پیامک‌های failed را بررسی کنید؛ قید running بودن process به معنی دریافت واقعی SMS نیست.

کلید رمزنگاری همراه backup محیط، به‌صورت امن و خارج از سرور نگهداری شود. برای rotation، کلید تازه اول LMS_ENCRYPTION_KEYS و کلید قدیمی بعد از آن قرار می‌گیرد؛ حذف قدیمی فقط پس از re-encrypt همه داده‌های قدیمی مجاز است. re-encrypt bulk خودکار در این نسخه ارائه نشده است.

## تست و پذیرش واقعی
۷۰ تست با PostgreSQL 17 واقعی موفق شد، شامل verify هم‌زمان، idempotency worker و cleanup. lint/format، security deployment check، migration consistency، asset checksum و pip-audit موفق بودند؛ audit نهایی آسیب‌پذیری شناخته‌شده‌ای گزارش نکرد. مرورگر در عرض ۱۴۴۰ و ۳۹۰ پیکسل RTL، فونت محلی و نبود overflow/خطای console را تأیید کرد. worker واقعی یک task نگهداری را با موفقیت اجرا کرد؛ این تست ارسال live SMS نیست.
تست‌های PostgreSQL شامل OTP TTL/replay/concurrency، failure/cooldown، SMS adapter، crypto/rotation، scope، escalation، CSRF، XSS و مخفی بودن اسرار هستند. mock فقط در تست و برای مرز خارجی SMS است؛ console/fake provider در برنامه قابل انتخاب نیست.

تست live کاوه‌نگار انجام نشده است چون API Key و الگوی تأیید واقعی هنوز وارد نشده‌اند. شماره مجاز را خودتان در پنل اضافه کنید، provider را با اطلاعات واقعی تنظیم و روی سرور واقعی آزمایش کنید. نتیجه callback lookup به معنی تأیید دریافت توسط گوشی نیست.

## چک‌لیست مالک
- [ ] ارتقا با حفظ database/.env، backup و کلید رمزنگاری قبلی.
- [ ] ورود مدیریتی و ساخت دو سازمان؛ بررسی جداسازی اعضا و permissionها.
- [ ] تلاش برای افزایش دسترسی خود، واگذاری permission بالاتر و ورود اپراتور به تنظیمات کل رد شود.
- [ ] افزودن learner با شماره واقعی، نقش learner و بدون رمز ثابت.
- [ ] API key/template کاوه‌نگار فقط در پنل امن وارد و ارسال واقعی OTP تست شود.
- [ ] OTP اشتباه، منقضی، تکراری و هم‌زمان پذیرفته نشود؛ SMS به شماره نامجاز ارسال نشود.
- [ ] کلید/کد در HTML، session یا log نمایش داده نشود.
- [ ] نقش learner هیچ دسترسی به دوره/آزمون نساخته‌شده یا مدیریت سازمان نداشته باشد.
- [ ] پذیرش فاز دوم و اجازه شروع فاز سوم جداگانه اعلام شود.
