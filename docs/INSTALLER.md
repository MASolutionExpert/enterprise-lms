# نصب و نگهداری سازمانی — Docker و PostgreSQL پایدار

## قرارداد انتشار

پایان هر فاز یا تغییر قابل تحویل یک prerelease جدید پس از CI منتشر می‌شود؛ تگ‌های قبلی بازنویسی نمی‌شوند. کانال پیش‌فرض **preview** جدیدترین SemVer دارای archive، bootstrap، setup و SHA256SUMS را انتخاب می‌کند، شامل پیش‌انتشارها. preview نام GitHub latest نیست. stable/latest فقط پس از درخواست صریح مالک و از commit آزمایش‌شده منتشر می‌شود.

## پیش‌نیاز سرور

- Ubuntu **24.04** با sudo/root، terminal تعاملی و اینترنت برای GitHub، Ubuntu packages و container registry؛ ابزارهای نرم‌افزاری خودکار نصب می‌شوند.
- برآورد اولیه ۲ vCPU، ۴ GB RAM و ۲۰ GB دیسک؛ حجم کاربران/backup به این مقدار اضافه می‌شود. منابع PlugNMeet جدا هستند.
- از فاز ۴ api خروج HTTPS به موتور عمومی PlugNMeet دارد، اما همچنان پورت host ندارد؛ DB فقط internal است. نصاب LMS سرور رسانه/کلاینت خارجی را نصب نمی‌کند؛ اطلاعات واقعی آن در پنل سوپرادمین ثبت می‌شوند.
- دامنه اختصاصی با A/AAAA صحیح و پورت‌های TCP 80/443 آزاد. نصاب بدون credential/مجوز، DNS provider یا firewall خارجی را تغییر نمی‌دهد.
- OS نامعتبر پیش از نصب بسته رد می‌شود. برای نصب از GitHub عمومی PAT لازم نیست.

## یک فرمان ثابت — نصب یا آپدیت خودکار

این بلوک را یک‌جا در terminal سرور اجرا کنید. نصب جداگانه curl، Python، Docker، Compose یا PostgreSQL لازم نیست:

```bash
sudo bash -c 'set -euo pipefail
if ! command -v curl >/dev/null || ! test -s /etc/ssl/certs/ca-certificates.crt; then apt-get update; apt-get install -y curl ca-certificates; fi
curl -fsSL --retry 3 --proto "=https" https://raw.githubusercontent.com/MASolutionExpert/enterprise-lms/main/scripts/setup.sh | bash'
```

این فرمان عمداً **preview** است؛ اجرای آن روی نصب موجود اجازه update به جدیدترین نسخه آزمایشی را می‌دهد. زمان مناسب انتخاب کنید: هنگام migration/health توقف کوتاه لازم است. cron یا آپدیت بی‌اطلاع مالک فعال نمی‌شود.

### اجرای اول

1. launcher ابزار دریافت را آماده و release کامل را با ترتیب SemVer انتخاب می‌کند؛ draft و بسته ناقص رد می‌شوند.
2. bootstrap همان release با SHA256 و digest GitHub در صورت وجود کنترل می‌شود. سپس Docker/Compose/whiptail و certificates آماده می‌شوند. Python برنامه با dependency قفل‌شده داخل image نصب می‌شود، نه با pip روی host.
3. مسیر پیش‌فرض `/opt/enterprise-lms`، دامنه، تأیید نصب روی همین host و حساب superadmin دریافت می‌شوند. اسرار تصادفی هستند؛ رمز مشترک/پیش‌فرض نداریم.
4. archive checksumدار استخراج امن، image ساخته و PostgreSQL، migrations، permission seed، static، api/worker و Caddy راه‌اندازی می‌شوند.
5. `/` ورود پیامکی، `/management/login/` مدیریتی و `/admin/` مخصوص superadmin است. certificate و SMS واقعی جداگانه آزموده شوند.

### اجرای بعدی — دقیقاً همان فرمان

- state موجود تشخیص داده می‌شود؛ نصب مجدد یا ساخت .env/دیتابیس تازه انجام نمی‌شود.
- جدیدترین release کامل انتخاب می‌شود؛ نسخه برابر بدون build/migration/restart تمام می‌شود و نسخه پایین‌تر رد می‌شود.
- نام/mount volumeهای پایدار، وجود volumeهای فعلی و ثبات major PostgreSQL پیش از build بررسی می‌شوند. تغییر ناسازگار باعث توقف امن است، نه دیتابیس خالی.
- image ابتدا ساخته می‌شود تا برنامه قبلی در زمان build فعال بماند؛ سپس pg_dump خصوصی/غیرخالی اجباری است. شکست backup اجازه توقف یا migration نمی‌دهد.
- api/worker/proxy توقف کوتاه دارند؛ DB حفظ، migrations تمام نسخه‌های بینابینی اجرا و سرویس‌ها با health بالا می‌آیند. current/state پس از موفقیت تغییر می‌کنند.

آپدیت همه تغییرات **منتشرشده** را می‌گیرد، نه commit آزمایش‌نشده main. پریدن به نسخه جدیدتر migrationهای میانی را حذف نمی‌کند؛ Django آنها را به ترتیب اجرا می‌کند. برای تست تک‌تک نسخه‌ها از `--version` استفاده کنید.

## منوی TUI و مدیریت

پس از نصب این نسل نصاب، مسیر current ابزارها را دارد؛ اگر مسیر را تغییر داده‌اید، مسیر واقعی خود را جایگزین کنید:

```bash
sudo bash /opt/enterprise-lms/current/scripts/bootstrap.sh menu
sudo bash /opt/enterprise-lms/current/scripts/setup.sh update
sudo bash /opt/enterprise-lms/current/scripts/bootstrap.sh status
sudo bash /opt/enterprise-lms/current/scripts/bootstrap.sh doctor
sudo bash /opt/enterprise-lms/current/scripts/bootstrap.sh logs
sudo bash /opt/enterprise-lms/current/scripts/bootstrap.sh backup
sudo bash /opt/enterprise-lms/current/scripts/bootstrap.sh recover
```

منو install/update/status/logs/doctor/backup/restart/superadmin/recover دارد؛ انگلیسی است و fallback متنی دارد. prompt از `/dev/tty` می‌آید؛ pipe آن را مصرف نمی‌کند. status/logs/backup/recovery از bootstrap محلی نیاز به دانلود release ندارند؛ آماده‌سازی host در صورت نبود ابزار به اینترنت نیاز دارد.

### نسخه مشخص و stable

```bash
sudo bash /opt/enterprise-lms/current/scripts/setup.sh update --version v0.3.0-alpha.2
sudo bash /opt/enterprise-lms/current/scripts/setup.sh update --channel stable
```

`--version` فقط نسخه کامل منتشرشده را قبول می‌کند؛ downgrade ممنوع است. stable پیش‌انتشار را انتخاب نمی‌کند؛ اگر stable مناسب نداریم بدون تغییر نصب خطا می‌دهد. نسخه مشخص قدیمی‌تر از نسل setup خودکار پشتیبانی نمی‌شود؛ نصب managed `v0.3.0-alpha.1` با فرمان ثابت قابل ارتقاست، اما bootstrap تاریخی آن رابط قدیمی را حفظ می‌کند.

## چرخه عمر داده و کانتینر

| بخش | محل/چرخه عمر | رفتار در update |
|---|---|---|
| ماژول Django | modular monolith؛ api و worker همان image | code/image جایگزین؛ microservice مصنوعی نداریم |
| PostgreSQL 17 | `enterprise-lms_postgres_data` | مستقل از کانتینر؛ تمام داده‌های DB حفظ می‌شوند |
| Static | `enterprise-lms_static_files` | collectstatic محتوای تولیدشدنی را به‌روز می‌کند |
| TLS/Caddy | `enterprise-lms_caddy_data` و `enterprise-lms_caddy_config` | certificate/state محفوظ |
| اسرار | `/opt/enterprise-lms/.env`، mode 600 | خارج release/image؛ دوباره تولید نمی‌شوند |
| کد/current | `/opt/enterprise-lms/releases/<tag>` و symlink `current` | کد قبلی حفظ؛ اشاره‌گر اتمیک پس از health |
| state | `/var/lib/enterprise-lms/installation.json` | خصوصی، root-owned، مستقل از release |
| backup | `/opt/enterprise-lms/backups/*.dump` | pg_dump custom، بیرون image و volume DB |

api/worker غیرroot و read-only با tmpfs، cap_drop ALL و no-new-privileges هستند. DB/api پورت عمومی ندارند؛ Caddy ورودی عمومی و worker دارای خروجی SMS است. Docker امنیت مطلق نیست. image روی host از archive آزموده‌شده و وابستگی قفل‌شده ساخته می‌شود و cache بین updateها استفاده می‌شود؛ این نسخه GHCR image پیش‌ساخته ندارد.

**ممنوع:** حذف volume، down -v، prune خودکار، drop DB، regenerate اسرار، downgrade یا تغییر major PostgreSQL در update عادی. حفظ volume جای backup خارج سرور نیست؛ خرابی دیسک یا حذف دستی می‌تواند داده را از بین ببرد.

## خطا و recovery

قفل `/run/enterprise-lms/installer.lock` عملیات هم‌زمان را رد می‌کند. GitHub/rate-limit/checksum/استخراج نامعتبر قبل از deploy متوقف می‌شوند. traversal، link، فایل ویژه و `.env`/`.git` در archive رد می‌شوند. checksum نسبت به GitHub/TLS و digest همان انتشار است، نه امضای مستقل ناشر؛ launcher اولیه از مخزن رسمی روی HTTPS دریافت می‌شود.

شکست پیش از migration می‌تواند کد قبلی را دوباره بالا بیاورد. بعد از شروع migration، قدیمی خودکار restart نمی‌شود؛ Recover همان release جدید را با حفظ backup اصلی اجرا می‌کند. restore/downgrade DB خودکار نیست؛ اصلاح migration یا restore تأییدشده لازم است. recovery initial نیز بررسی برخورد volume را دور نمی‌زند.

نصب legacy بدون managed state **خودکار adopt نمی‌شود**؛ نام volume حدس زده نمی‌شود. حذف state/volume را با نصب تازه دور نزنید؛ بررسی/مهاجرت جدا لازم است.

pg_dump شامل upload آینده یا .env نیست. DB backup، .env و `LMS_ENCRYPTION_KEYS` را رمزگذاری و خارج سرور نگه دارید. برای upload آینده، volume و طرح backup مستقل قبل از ساخت قابلیت اجباری است. restore دوره‌ای روی محیط مجزا آزموده شود.

## پذیرش و مرز آزمون

تست واحد network/subprocess را mock می‌کند. تست Docker جدا با PostgreSQL واقعی marker را بعد از force-recreate کانتینر و تغییر مسیر release کنترل می‌کند؛ CI آن و bootstrap Ubuntu 24.04 را اجرا می‌کند. این شواهد جای نصب کامل سرور مالک، TLS عمومی، SMS واقعی یا restore کامل backup نیستند. stable و فاز بعد تأیید صریح جداگانه می‌خواهند.
