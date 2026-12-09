# v0.4.0-alpha.1 — فاز ۴، وبینار PlugNMeet

پیش‌انتشار تست‌شده، نه stable/latest و نه LMS کامل. فاز ۵ فقط پس از تأیید جداگانه مالک شروع می‌شود.

## تغییرات
- ماژول واقعی Webinar/Session/Participant/Event با migration و constraintهای PostgreSQL.
- تنظیمات رمزنگاری‌شده و تست API؛ ایجاد/بررسی/پایان اتاق با HMAC رسمی و TLS سخت‌گیرانه، SSRF protection و وضعیت نامطمئن هنگام timeout.
- ورود فراگیر با OTP/enrollment و بازه دوره، moderator با RBAC scoped، token کوتاه‌عمر بدون ذخیره و شناسه بدون شماره تلفن.
- وب‌هوک JWT HS256+hash، snapshot کلید هر جلسه، SID، dedup و session_ended authoritative؛ raw payload نگهداری نمی‌شود.
- تب فارسی/RTL و responsive وبینار در دوره و پنل سراسری اتصال‌ها؛ Django SSR monolith، بدون Node/React.

## همان فرمان نصب/آپدیت

روی terminal سرور Ubuntu 24.04 با sudo:

```bash
sudo bash -c 'set -euo pipefail
if ! command -v curl >/dev/null || ! test -s /etc/ssl/certs/ca-certificates.crt; then apt-get update; apt-get install -y curl ca-certificates; fi
curl -fsSL --retry 3 --proto "=https" https://raw.githubusercontent.com/MASolutionExpert/enterprise-lms/main/scripts/setup.sh | bash'
```

نصب اولیه پیش‌نیازهای host/container و PostgreSQL/Caddy/worker/migrations را خودکار آماده می‌کند. اجرای بعدی جدیدترین release کامل preview را با checksum دریافت و backup اجباری پیش از update می‌گیرد. .env، project و named volumeها حفظ می‌شوند؛ PostgreSQL همچنان major 17 است. downgrade/حذف volume/restore خودکار ممنوع‌اند. backup خارج سرور همچنان مسئولیت مالک است.

api برای خروج HTTPS به PlugNMeet شبکه public Compose دارد ولی پورت host ندارد؛ فقط Caddy ورودی عمومی است، DB internal می‌ماند.

## آزمون مالک و محدودیت
کلید/URL/نسخه واقعی PlugNMeet ارائه نشده؛ اتصال زنده صدا/تصویر و callback روی موتور مالک هنوز تأیید نشده است. موتور رسانه خارجی توسط نصاب LMS نصب نمی‌شود. مطابق [docs/PLUGNMEET.md](PLUGNMEET.md) تنظیم و [docs/PHASE-4.md](PHASE-4.md) را مرحله‌به‌مرحله تست کنید. OTP زنده هم به provider واقعی نیاز دارد.

لغو enrollment صدور token جدید را می‌بندد اما اتصال از قبل برقرار را kick نمی‌کند؛ moderator جلسه را پایان دهد. ضبط خاموش است. این فاز رویداد معتبر ثبت می‌کند، نه محاسبه مدت حضور/نمره/Excel گزارش. آزمون فاز ۵ و گزارش‌گیری فاز ۶ هنوز پیاده نشده‌اند.

تست‌های خودکار PostgreSQL، قرارداد HMAC، TLS واقعی با fixture گواهی/hostname، SSRF، scoped permissions و وب‌هوک با live media end-to-end متفاوت‌اند. هیچ تأیید زنده یا داده نمایشی جعل نشده است. پذیرش مالک را با گزارش بدون اسرار در issue مربوط ثبت کنید؛ CI موفق مجوز stable نیست.
