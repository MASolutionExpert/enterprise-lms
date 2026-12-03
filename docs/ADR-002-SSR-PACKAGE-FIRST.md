# ADR-002: یکپارچگی SSR و توسعه package-first

وضعیت: تأیید مالک در گفتگو؛ اجازه تکمیل foundation و شروع فاز ۲ دریافت شد. این اجازه معادل پذیرش روی سرور واقعی یا مجوز stable نیست.

## تصمیم معماری
Django Templates + Django Forms + سرویس‌های Python مشترک + PostgreSQL. فرانت در همان executable Django است و HTTP داخلی به خود برنامه، frontend server جدا، JWT واسطه یا CORS ندارد. CSS/JavaScript Bootstrap RTL به‌صورت self-hosted همراه CSS اختصاصی استفاده می‌شود؛ package CSS با SPA framework یکسان نیست و Node برای نصب/runtime لازم نیست.

برای UI، django-bootstrap5 rendering استاندارد فرم‌ها، label، خطا و widgets را فراهم می‌کند؛ طراحی بصری و جای‌گذاری اجزا اختصاصی است. RBAC در service و view enforce می‌شود، نه فقط در template. APIهای فاز ۱ به‌عنوان قرارداد سازگار حفظ می‌شوند و auth جدید نیز از سرویس مشترک استفاده می‌کند.

## تصمیم package-first
پیش از هر ماژول، maintenance، سازگاری، test، license، امنیت و پوشش نیاز بررسی می‌شود. هدف استفاده از گزینه معتبر با پوشش حدود ۸۰٪ است، نه اجبار استفاده از کتابخانه نامناسب. هیچ ادعای تضمین بدون باگ یا درصد ساختگی پذیرفته نیست. نبود گزینه مناسب موجب glue حداقلی و تست‌شده روی primitiveهای بالغ می‌شود.

## تغییرات foundation
- قوانین SSR، package selection و استثناهای امنیتی ثبت شدند.
- پژوهش OTP، crypto، CSP، SMS و Bootstrap مستند شد.
- release notes عمومی برای هر checkpoint جایگزین فایل ثابت فاز ۱ شد.
- نسخه actionهای CI از releaseهای رسمی فعلی انتخاب شد تا warning Node قدیمی رفع شود.

checkpoint این تصمیم: v0.1.0-alpha.2. implementation قابلیت‌های فاز ۲ در checkpoint مجزا v0.2.0-alpha.1 انجام می‌شود؛ tag قبلی تغییر نمی‌کند.
