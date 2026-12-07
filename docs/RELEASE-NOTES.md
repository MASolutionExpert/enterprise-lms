# v0.3.0-alpha.1 — دوره و نصاب تعاملی

فاز سوم: Course/Enrollment با PostgreSQL و RBAC واقعی، شماره تکی/لیست/Excel با openpyxl و defusedxml، import اتمیک، خطای ردیف، dedup، لغو و فعال‌سازی ثبت‌نام و پنل فارسی SSR.

OTP و داشبورد learner فقط از enrollment فعال دوره منتشرشده هستند؛ عضویت سازمان به تنهایی ورود نمی‌دهد و اعضای قدیمی خودکار ثبت‌نام نمی‌شوند. session SMS تأییدشده لازم است؛ cross-tenant/course-scope در backend کنترل می‌شود.

نصاب standalone whiptail/CLI: پیش‌نیازهای Ubuntu 24.04/Docker پیش از منو، release دقیق با opt-in prerelease و SHA256، دامنه/اسرار، migration/worker/Caddy و superadmin تعاملی. منوی install/update/status/logs/doctor/backup/restart/superadmin/recover؛ حفظ project/volume/کلید، منع downgrade و عدم restore خودکار DB. api/worker غیرroot و فقط‌خواندنی هستند.

prerelease است، نه stable یا LMS کامل. وبینار عملیاتی، آزمون و گزارش مربوط به فازهای بعدند. SMS واقعی/TLS و نصب کامل سرور مالک تست پذیرش می‌خواهند؛ mock نصاب معادل deploy واقعی Ubuntu نیست. نصب legacy بدون state خودکار adopt نمی‌شود. راهنما: docs/PHASE-3.md، docs/INSTALLER.md و docs/PACKAGE-DECISIONS.md.

انتشار فقط پس از CI موفق معتبر است. stable و شروع فاز چهارم تأیید جداگانه مالک می‌خواهند.
