# سامانه آموزش سازمانی

**وضعیت: فاز ۳ — کاندید `v0.3.0-alpha.1`، نه یک LMS کامل. انتشار فقط با release موفق GitHub معتبر است.**

این پروژه از پایه با backend واقعی، PostgreSQL و دسترسی سازمانی ساخته می‌شود. توسعه هر فاز بعدی فقط با تأیید مالک ادامه دارد. مرجع الزام‌آور کار تمام ایجنت‌ها: [AGENTS.md](AGENTS.md).

## قابلیت‌های فعلی
- modular monolith با Django 5.2 LTS و API نسخه‌دار؛ دیتابیس PostgreSQL 17.
- هویت تلفنی canonical E.164 با ارقام فارسی/عربی، password hash و کاربران بدون رمز برای توسعه OTP.
- سازمان، capability، نقش template/اختصاصی و grant با محدوده سازمان یا UUID دوره.
- مجوزهای scope-aware و deny-by-default؛ فعال‌بودن کاربر/سازمان/نقش/grant همگی بررسی می‌شوند.
- پنل superadmin واقعی و فارسی در `/admin/`؛ مدیریت کاربران، سازمان‌ها، نقش‌ها و grantها.
- login/logout مدیریتی با CSRF، session و rate limit قفل‌شده در PostgreSQL؛ API مشاهده هویت و context سازمان.
- audit مدیریتی و health check واقعی دیتابیس؛ نصب container، TLS، backup و pipeline انتشار.

**فاز دوم اضافه شد:** پنل‌های یکپارچه Django SSR با Bootstrap RTL محلی، ورود مدیریتی و learner، OTP hash/TTL/single-use با django-otp، صف SMS واقعی با django-q2/PostgreSQL، تنظیمات رمزنگاری‌شده provider با cryptography، CSP و delegation امن نقش/اعضا. ارسال زنده کاوه‌نگار هنوز نیازمند کلید/template و تست مالک است. جزئیات در docs/PHASE-2.md و انتخاب پکیج‌ها در docs/PACKAGE-DECISIONS.md.

**فاز سوم:** دوره، enrollment، شماره تکی/لیست/Excel، داشبورد دوره مجاز و نصاب TUI اضافه شده‌اند. عضویت/نقش learner به تنهایی OTP نمی‌دهد؛ enrollment فعال دوره منتشرشده لازم است. [شرح فاز](docs/PHASE-3.md) و [نصاب](docs/INSTALLER.md).

**هنوز وجود ندارد:** اتصال عملیاتی PlugNMeet، آزمون، گزارش حضور و نمره؛ هیچ مسیر یا داده ساختگی برای آنها وجود ندارد.

## نصب روی سرور واقعی

پیش‌نیاز: **Ubuntu 24.04 amd64/arm64**، دسترسی sudo، یک دامنه با رکورد DNS صحیح، پورت‌های TCP 80/443 آزاد و اینترنت برای دریافت image/dependencyها. برآورد اولیه فاز هسته: ۲ vCPU، ۴ GB RAM و ۲۰ GB دیسک؛ سرور PlugNMeet جداست و منابع رسانه‌ای به این عدد اضافه می‌شود.

نصاب standalone برای اجرای یک‌فرمانی curl از GitHub طراحی شده؛ پس از انتشار، لینک واقعی bootstrap همان نسخه ارائه می‌شود. پیش‌نیازها قبل از منو خودکار آماده می‌شوند؛ Python پروژه، pip، PostgreSQL و Compose دستی لازم نیستند. خود curl برای اجرای فرمان curl باید روی host وجود داشته باشد. راهنمای [نصب و عملیات](docs/INSTALLER.md).

installer، در صورت نبودن، Docker و Compose را از بسته‌های Ubuntu نصب می‌کند؛ کلید تصادفی و رمز دیتابیس را در `.env` با permission 600 می‌سازد؛ دیتابیس، migration، seed، static files، Gunicorn و Caddy را راه‌اندازی می‌کند. در پایان شماره و رمز superadmin به‌صورت interactive دریافت می‌شود. هیچ رمز پیش‌فرض مشترکی وجود ندارد.

دامنه با HTTPS به سامانه متصل می‌شود؛ `/` ورود پیامکی، `/management/login/` ورود پنل‌های مدیریتی و `/admin/` ابزار داخلی فقط سوپرادمین است. دریافت certificate به DNS و دسترسی پورت‌ها وابسته است. installer بدون DNS یا با تداخل پورت تضمین نمی‌شود. health داخلی backend از certificate عمومی مستقل است؛ دریافت موفق certificate را جدا بررسی کنید.

برای شماره مدیریتی در فرم Django admin، شماره canonical مانند `+989121234567` وارد کنید. API login شماره فارسی/محلی را نیز نرمال می‌کند. password login learner عمداً غیرفعال است.

در تنظیمات TLS، HSTS با includeSubDomains و preload فعال است؛ دامنه‌ای اختصاصی انتخاب کنید که تمام زیر‌دامنه‌هایش HTTPS داشته باشند. درخواست ثبت در فهرست preload مرورگر خودکار انجام نمی‌شود.

## استفاده از هسته مدیریتی
1. با superadmin سازمان ایجاد کنید.
2. کاربر اپراتور با `is_staff=true` و `is_superuser=false` بسازید.
3. grant فعال برای کاربر، سازمان و نقش `operator` ایجاد کنید.
4. برای scope سازمانی، `resource_type=organization` و `resource_id` خالی بماند.
5. scope دوره باید UUID دوره واقعی همان سازمان باشد؛ UUID دلخواه/سازمان دیگر رد می‌شود.

اپراتور به Django admin سراسری دسترسی ندارد. پنل اختصاصی سازمان و delegation با subset permission در فاز ۲ ساخته شده است. برای نصب موجود، seed مجوز جدید را خودکار به نقش‌های موجود اضافه نمی‌کند؛ users.manage را سوپرادمین در صورت نیاز به نقش اپراتور بدهد. نقش template learner به تنهایی allowlist ورود SMS نیست؛ enrollment فعال دوره منتشرشده لازم است.

## API موجود
| مسیر | رفتار |
|---|---|
| `GET /health/` | اتصال واقعی PostgreSQL و version؛ 503 هنگام خرابی |
| `GET /api/v1/auth/csrf/` | CSRF cookie و token |
| `POST /api/v1/auth/management/login/` | JSON شامل phone/password؛ مدیریت، نه learner |
| `POST /api/v1/auth/logout/` | logout با CSRF |
| `GET /api/v1/me/` | هویت session فعلی |
| `GET /api/v1/organizations/{uuid}/context/` | نیازمند organization.read در همان سازمان |

برای درخواست‌های POST از همان origin، CSRF token را در `X-CSRFToken` و session cookie را همراه درخواست ارسال کنید. CORS عمومی، password token دائمی و bearer بدون انقضا فعال نشده است.

## backup و ارتقا

```sh
sudo bash scripts/bootstrap.sh backup
sudo bash scripts/bootstrap.sh update
```

ارتقا را در همان پوشه deployment انجام دهید و `.env` و volumeها را نگه دارید. backup شامل دیتابیس است؛ `.env` و تنظیمات deployment را جداگانه رمزگذاری و خارج از سرور نگهداری کنید. `docker compose down -v` ممنوع است. بازگردانی دستی و جزئیات downtime در [راهنمای عملیات](docs/OPERATIONS.md).

## توسعه و انتشار

برای توسعه به Python 3.13، uv و PostgreSQL واقعی نیاز است. environmentهای دیتابیس و secret را از مسیر امن تنظیم کنید؛ `.env` با Django به‌صورت خودکار load نمی‌شود و فقط Compose آن را به container منتقل می‌کند.

```sh
uv sync --frozen
uv run python manage.py migrate
uv run python manage.py seed_access
uv run python manage.py test
uv run ruff check .
```

CI شامل PostgreSQL واقعی، lint/format، deployment security checks، consistency migration، dependency audit، secret scan و Docker build است. tagهای prerelease فقط پس از عبور همه gateها release تولید می‌کنند. مراحل گردش کار در [RELEASE-POLICY.md](docs/RELEASE-POLICY.md).

مخزن عمومی است، اما انتخاب مجوز انتشار/بهره‌برداری هنوز توسط مالک انجام نشده است؛ عمومی‌بودن مخزن به‌تنهایی license متن‌باز نیست.

## راه‌اندازی واقعی پیامک
با superadmin به `/settings/integrations/` بروید، کلید و نام template تأیید کاوه‌نگار را وارد و ارسال را فعال کنید. کلید فقط masked است و مقدار قدیمی دوباره render نمی‌شود. API و database خصوصی هستند؛ worker همان برنامه برای ارسال اینترنت دارد. qcluster باید running باشد؛ کد در صف خام ذخیره نمی‌شود. شماره کاربر را در دوره منتشرشده ثبت‌نام کنید و از مسیر `/` OTP را تست کنید.

installer/upgrade، `LMS_ENCRYPTION_KEYS` را مستقل از Django secret و فقط در صورت نبود ایجاد می‌کند. این کلید را کنار backup محیط به‌صورت امن حفظ کنید؛ بدون آن اسرار provider بازیابی نمی‌شوند. SMS در log/UI نمایش داده نمی‌شود و هیچ provider نمایشی/console در runtime نداریم.

`config.preview` فقط برای نمایش محلی/آزمون و سرو static بدون Caddy است؛ production همیشه `config.wsgi` با HTTPS و تنظیمات امن پیش‌فرض اجرا می‌شود. ابزار preview، deployment روی سرور واقعی نیست.
