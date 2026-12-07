# نصاب تعاملی Docker

scripts/bootstrap.sh مستقل و از installer.py با build-bootstrap.py تولید می‌شود؛ CI تطابق را بررسی می‌کند. api و worker دو process از همان monolith/image هستند. PostgreSQL خصوصی، Caddy ورودی عمومی، application غیرroot با cap_drop/no-new-privileges/filesystem فقط‌خواندنی است؛ Docker به تنهایی امنیت مطلق نمی‌دهد.

## یک فرمان

برای Ubuntu حداقلی بدون curl، فرمان نهایی پس از انتشار، یک prelude خودکار apt برای curl/ca-certificates خواهد داشت و سپس bootstrap را دریافت می‌کند؛ کاربر نباید این بسته‌ها را جداگانه نصب کند. این prelude و تمام نصاب باید از terminal و با sudo اجرا شوند. URL واقعی فقط پس از release موفق ارائه می‌شود.
پس از انتشار موفق، لینک واقعی bootstrap همان tag برای `curl -fsSL ... | sudo bash` ارائه می‌شود. لینک کاندید منتشرنشده را فعال معرفی نکنید. خود curl برای اجرای فرمان curl باید موجود باشد؛ سایر پیش‌نیازها خودکار نصب می‌شوند. تمام promptها از /dev/tty هستند و pipe دانلود آنها را مصرف نمی‌کند. Python و کتابخانه‌های پروژه داخل image نصب می‌شوند، نه با pip روی host.

Ubuntu **24.04**، sudo، اینترنت و دامنه صحیح لازم‌اند. سیستم دیگر قبل از نصب بسته رد می‌شود. DNS A/AAAA باید به این سرور اشاره کند و TCP 80/443 آزاد باشد؛ نصاب بدون credential/مجوز، DNS provider یا firewall خارجی را تغییر نمی‌دهد. Caddy HTTPS را خودکار دریافت/تمدید می‌کند؛ health داخلی معادل موفقیت TLS عمومی نیست.

| منو | عملیات |
|---|---|
| Install | نسخه دقیق منتشرشده، تأیید prerelease، SHA256، استخراج امن، دامنه/اسرار، build، DB/migration/seed/static، worker/proxy و superadmin اختیاری |
| Update | فقط نسخه جدیدتر، build، backup قبل از توقف، migration/health، حفظ project/volume/اسرار |
| Status / Logs | نسخه/وضعیت واقعی Compose و log محدود با redaction اسرار محیط |
| Doctor | دیسک، Compose، وضعیت سرویس، Django deploy check، DNS و health عمومی HTTPS |
| Backup | pg_dump custom خصوصی؛ شکست/فایل ناقص مانع update می‌شود |
| Restart / Superadmin | restart با تأیید یا createsuperuser با رمز مخفی؛ بدون رمز پیش‌فرض |
| Recover | اجرای مجدد کد جدید staged بعد از شکست/قطع، بدون overwrite backup اصلی یا restore خودکار DB |

## حفاظت عملیات
state خصوصی در /var/lib/enterprise-lms و root پیش‌فرض /opt/enterprise-lms؛ releases نسخه‌دار و current اتمیک. Compose project ثابت و image هر نسخه مستقل‌اند. .env خصوصی در root deployment باقی می‌ماند؛ shell source نمی‌شود، substitution خطرناک رد می‌شود و کلیدها در update بازتولید نمی‌شوند.

checksum، محدودیت استخراج، رد traversal/link/special file/duplicate/.env/.git/backups و قفل خصوصی /run/enterprise-lms اجباری‌اند. SHA256 صحت نسبت به asset دریافت‌شده از GitHub/TLS است، نه امضای مستقل ناشر. downgrade، reinstall روی state/پوشه موجود و حذف volume ممنوع‌اند.

نصب legacy قبلی بدون state این نصاب **خودکار adopt نمی‌شود**؛ مهاجرت آن نیازمند بررسی مجزای project/volume واقعی است، نه حدس نام volume یا ساخت دیتابیس تازه. شکست قبل از migration می‌تواند کد قبلی را بالا بیاورد؛ بعد از شروع migration، قدیمی خودکار restart نمی‌شود و Recover همان کد جدید را دوباره اجرا می‌کند. restore DB/اصلاح migration ناسازگار تصمیم عملیاتی جداست. .env/کلید رمزنگاری و backup باید امن خارج از سرور نگهداری شوند.

تست واحد subprocess/network را mock می‌کند؛ deploy واقعی Ubuntu نیست. CI bootstrap روی Ubuntu 24.04 مسیر pipe/پیش‌نیازها را بررسی می‌کند؛ نتیجه موفق CI فقط پس از اجرای GitHub قابل ادعاست. smoke محلی Docker جای نصب کامل و TLS سرور مالک نیست. متن terminal انگلیسی است؛ UI وب فارسی/RTL.
