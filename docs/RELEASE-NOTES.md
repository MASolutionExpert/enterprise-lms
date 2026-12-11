# v0.5.0-alpha.1 — فاز ۵، آزمون سازمانی

پیش‌انتشار پس از CI موفق؛ stable/latest فقط با تأیید مالک. مرحله بعد گزارش تجمیعی/Excel است، نه cleanup نهایی.

## تغییرات
- ماژول Exam/Question/Choice/Attempt/Answer با migration/constraint PostgreSQL؛ ساخت آزمون و بانک سؤال در تب دوره با RBAC scoped.
- تک/چندگزینه‌ای، امتیاز وزن‌دار مجموعه دقیق، انتشار با ساختار قفل‌شده و یک نوبت فرد؛ کلید درست فقط مدیریت.
- ورودی نام/شماره OTP تأییدشده و enrollment فعال؛ deadline واقعی سرور و سقف پایان دوره/آزمون، نه زمان client.
- django-formtools 2.7 برای مرور/تأیید با HMAC متصل به user/attempt و revalidation؛ package-first با رد مستند گزینه‌های ناسازگار/نامناسب.
- autosave اتمیک با revision، منع lost update، ارسال/expiry idempotent، job دقیقه‌ای django-q2 و نتیجه خصوصی واقعی.
- SSR فارسی/RTL responsive با دارایی محلی؛ بدون frontend server/API bridge. گزارش تجمیعی و Excel هنوز فاز ۶ هستند.

## نصب اولیه یا آپدیت
روی terminal سرور Ubuntu 24.04 با sudo همان فرمان ثابت را اجرا کنید:

```bash
sudo bash -c 'set -euo pipefail
if ! command -v curl >/dev/null || ! test -s /etc/ssl/certs/ca-certificates.crt; then apt-get update; apt-get install -y curl ca-certificates; fi
curl -fsSL --retry 3 --proto "=https" https://raw.githubusercontent.com/MASolutionExpert/enterprise-lms/main/scripts/setup.sh | bash'
```

نصاب preview کامل و checksum را دریافت، backup اجباری و migration اجرا می‌کند؛ PostgreSQL 17 و named volume/.env/project حفظ می‌شوند. django-formtools داخل image و expiry schedule با seed_access نصب می‌شوند؛ pip/Node دستی لازم نیست. backup خارج سرور نگه دارید.

## پذیرش
راهنمای کامل، قواعد امتیاز و تست سرور واقعی در [PHASE-5.md](PHASE-5.md) و انتخاب پکیج‌ها در [PACKAGE-DECISIONS.md](PACKAGE-DECISIONS.md) است. تست محلی/CI جای OTP واقعی و نصب سرور مالک نیست. بدون JavaScript، پاسخ/مرور/ارسال کار می‌کند اما autosave ندارید؛ بعد از deadline فقط داده ذخیره‌شده نمره می‌گیرد. چند نوبت، تشریحی، randomization و proctoring خارج این فاز هستند.
