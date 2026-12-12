# v0.6.0-alpha.1 — فاز ۶، گزارش حضور و نمرات

پیش‌انتشار پس از CI موفق؛ stable/latest فقط با تأیید مالک. مرحله بعد فاز ۷، مرحله آخر است و بدون تأیید جداگانه شروع نمی‌شود.

## تغییرات
- تب گزارش دوره با reports.read و خروجی مستقل reports.export؛ هر دو برای export لازم‌اند. فراگیر و scope دیگر ممنوع‌اند.
- حضور واقعی از رویدادهای معتبر؛ pairing اتصال، union هم‌پوشانی، reconnect و رویداد دیررس، سقف پایان جلسه و نتیجه موقت جلسه باز.
- نمرات واقعی Attempt نهایی با نام/شماره و حفظ ثبت‌نام لغوشده؛ نوبت فعال یا شرکت‌نکرده نمره خالی دارد، نه صفر نمایشی.
- فیلتر نام/شماره، ثبت‌نام، جلسه و آزمون؛ UI ۵۰ نفر در هر صفحه و Excel تمام داده منطبق با سقف امن.
- openpyxl موجود برای ۴ برگه فارسی/RTL، header ثابت، شماره text و دفاع formula injection؛ دانلود POST/CSRF، throttle، audit و no-store.
- migration فقط ایندکس رویداد PostgreSQL را اضافه می‌کند؛ داده و volumeها پاک نمی‌شوند. package runtime جدیدی اضافه نشده است.

## نصب اولیه یا آپدیت
روی terminal سرور Ubuntu 24.04 با sudo همان فرمان ثابت را اجرا کنید:

```bash
sudo bash -c 'set -euo pipefail
if ! command -v curl >/dev/null || ! test -s /etc/ssl/certs/ca-certificates.crt; then apt-get update; apt-get install -y curl ca-certificates; fi
curl -fsSL --retry 3 --proto "=https" https://raw.githubusercontent.com/MASolutionExpert/enterprise-lms/main/scripts/setup.sh | bash'
```

نصاب preview کامل و checksum را دریافت، backup اجباری و migration اجرا می‌کند؛ PostgreSQL 17 و named volume/.env/project حفظ می‌شوند. وابستگی‌ها داخل image هستند؛ pip/Node دستی لازم نیست. backup خارج سرور نگه دارید؛ ایندکس جدول بزرگ در پنجره نگهداری ساخته شود.

## پذیرش
راهنمای قواعد حضور، سقف‌ها و پذیرش در docs/PHASE-6.md مخزن همین tag است. «غایب» یعنی بدون حضور ثبت‌شده، نه اثبات دریافت همه webhookها. مدت جلسه باز موقت است؛ GET گزارش نوبت آزمون را نهایی نمی‌کند. آستانه/درصد حضور، اصلاح دستی و خروجی async بزرگ خارج این فاز هستند. ۳۵ تست جدید و مجموعه محلی ۲۲۷تستی بررسی شدند؛ CI هر tag container/persistence/bootstrap را دوباره اجرا می‌کند. تست محلی/CI جای OTP واقعی، PlugNMeet واقعی مالک یا پذیرش سرور او نیست.
