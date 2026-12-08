# v0.3.0-alpha.2 — نصب/آپدیت یک‌فرمانی و حفاظت داده

این تغییر ادامه فاز سوم است، نه شروع فاز چهارم و نه stable. پایان هر تغییر قابل تحویل prerelease می‌شود؛ GitHub latest فقط با تأیید مالک تعیین می‌شود.

## نصب و آپدیت با همان فرمان

روی terminal سرور Ubuntu 24.04 با sudo:

```bash
sudo bash -c 'set -euo pipefail
if ! command -v curl >/dev/null || ! test -s /etc/ssl/certs/ca-certificates.crt; then apt-get update; apt-get install -y curl ca-certificates; fi
curl -fsSL --retry 3 --proto "=https" https://raw.githubusercontent.com/MASolutionExpert/enterprise-lms/main/scripts/setup.sh | bash'
```

اجرای اول مسیر/دامنه و حساب superadmin را می‌گیرد و تمام پیش‌نیازهای host/container، image قفل‌شده، PostgreSQL/migrations/worker/Caddy را آماده می‌کند. اجرای بعدی نصب managed را تشخیص می‌دهد و جدیدترین release کامل preview را خودکار دریافت می‌کند؛ تغییر لینک یا انتخاب نسخه لازم نیست. نسخه برابر بدون build/restart خارج می‌شود. بسته نصب از release موفق با SHA256/digest است، نه کد main آزمایش‌نشده.

نصب managed `v0.3.0-alpha.1` قابل ارتقاست. نصب legacy بدون state خودکار adopt نمی‌شود. stable و نسخه مشخص از گزینه CLI پشتیبانی می‌شوند؛ downgrade ممنوع است. DNS/firewall خارجی نیازمند تنظیم مالک‌اند.

## حفاظت داده

ماژول‌ها همان Django monolith هستند؛ api/worker image مشترک دارند. named volumeهای DB/static/TLS و .env/state/backups خارج release/image حفظ می‌شوند. قبل از update نام/mount/وجود volume و ثبات major PostgreSQL بررسی می‌شوند؛ pg_dump پیش از توقف اجباری است. حذف volume، down -v، prune، regenerate اسرار یا restore/downgrade خودکار ممنوع است. بعد از شروع migration در صورت شکست، recovery همان کد جدید را دوباره اجرا می‌کند؛ کد قدیمی خودکار restart نمی‌شود.

## تست و پذیرش

تست واحد انتخاب preview/stable/نسخه دقیق، checksum/digest، no-op update، رد downgrade/volume ناسازگار و lifecycle وجود دارد. CI شامل PostgreSQL واقعی، audit/secret scan، Docker build و bootstrap Ubuntu 24.04 است؛ تست Docker مستقل marker داده را بعد از force-recreate DB و تغییر release directory کنترل می‌کند.

این آزمون‌ها جای نصب کامل سرور مالک، TLS عمومی، SMS واقعی یا restore کامل backup نیستند. PlugNMeet عملیاتی، آزمون و گزارش حضور/نمره همچنان فازهای بعدی‌اند. [راهنمای نصب و عملیات](https://github.com/MASolutionExpert/enterprise-lms/blob/main/docs/INSTALLER.md) در مخزن موجود است.
