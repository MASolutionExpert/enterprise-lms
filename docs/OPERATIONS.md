# عملیات فاز هسته

## مدیریت deployment
نصب تازه و upgrade دو مسیر جدا هستند؛ برای deployment موجود هرگز install را جایگزین upgrade نکنید. فایل `.env` را حفظ کنید و نام پروژه Compose/مسیر deployment را ثابت نگه دارید؛ تغییر نام Compose ممکن است volume جدید بسازد. کپی‌کردن فایل‌های release تازه روی همان پوشه با حفظ `.env` و backups مجاز است؛ directory جدید بدون اتصال عمدی volumeها، upgrade محسوب نمی‌شود.

پس از نصب، روی سرور واقعی:

```sh
sudo docker compose ps
sudo docker compose logs --tail=100 api proxy
sudo docker compose exec api python manage.py check --deploy --fail-level WARNING
```

database و backend هیچ پورت public ندارند. Caddy تنها ورودی اینترنتی است و هدر forwarding را تنظیم می‌کند. سرور باید SSH محدود، firewall مناسب، آپدیت سیستم، مانیتورینگ و backup خارج از سرور داشته باشد. این installer تنظیم SSH/firewall را خودسرانه تغییر نمی‌دهد.

## بازیابی دیتابیس
ابتدا نسخه کد سازگار با backup را انتخاب کنید. restore داده فعلی را تغییر می‌دهد؛ بدون تأیید و backup دوم انجام ندهید. در سرور آزمایشی مستقل، backup را با `pg_restore --list` بررسی و restore rehearsal انجام دهید. در production، app/proxy باید متوقف باشند.

```sh
sudo docker compose stop api proxy
sudo docker compose exec -T db sh -c 'pg_restore --exit-on-error --clean --if-exists --no-owner -U "$POSTGRES_USER" -d "$POSTGRES_DB"' < backups/CHOSEN-BACKUP.dump
sudo docker compose up -d --wait
```

نام CHOSEN-BACKUP باید با فایل واقعی جایگزین شود. migration rollback خودکار تضمین نمی‌شود؛ اگر migration breaking باشد، کد نسخه پیشین و backup پیش از upgrade با هم بازگردانده شوند. restore اسکریپت automatic نیست تا حذف داده ناخواسته رخ ندهد.

## محدودیت‌های عملیاتی
- نصب Docker/Caddy روی Ubuntu واقعی و صدور certificate نیازمند تست مالک است؛ موفقیت تست Python به‌تنهایی نصب واقعی را ثابت نمی‌کند.
- یک instance PostgreSQL و یک host است؛ HA، PITR و object storage هنوز نداریم. worker و queue از فاز دوم با django-q2/ORM broker و همان image برنامه اضافه شده‌اند.
- rate limit در PostgreSQL است؛ cleanup پنجره‌های قدیمی و OTP منقضی هر ۵ دقیقه توسط worker ثبت شده است. اگر worker متوقف باشد cleanup و ارسال اجرا نمی‌شوند؛ وضعیت و queue lag را مانیتور کنید.
- audit در UI غیرقابل تغییر/حذف است، اما مالک database می‌تواند آن را تغییر دهد؛ tamper-proof audit یا external immutable sink هنوز نداریم.
- provider secret encryption از فاز دوم موجود است؛ RLS و MFA مدیریت هنوز نداریم و پیش از بهره‌برداری گسترده باید بررسی شوند.
- imageهای base به نسخه اصلی محدود شده‌اند اما digest immutable ندارند؛ pin digest و امضای supply-chain در فاز hardening انجام شود.
- static volume هنگام upgrade با collectstatic تازه‌سازی می‌شود؛ failure migration موجب توقف app تا بررسی دستی می‌شود، نه restore پنهان یا حذف volume.
