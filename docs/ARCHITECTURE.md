# معماری و نقشه راه

## تصمیم‌های پایه

برای هسته، Django LTS انتخاب شد: authentication، password hashing، CSRF، migration و admin بر ابزار نگهداری‌شده متکی هستند. API با DRF، persistence با PostgreSQL و deployment با Docker Compose/Gunicorn/Caddy است. modular monolith برای شروع، مرز دامنه‌ای مستقل را بدون هزینه microserviceهای زودهنگام فراهم می‌کند.

ماژول‌های فعلی: identity، organizations، access، audit، integrations، portal، courses (شامل enrollment)، webinars، exams و reports. reports یک ماژول همان monolith است؛ حضور از رویداد معتبر و نمرات از Attempt خوانده می‌شوند، نه تماس HTTP داخلی. تصمیم تأییدشده فرانت: Django SSR Modular Monolith با Template/Form و Bootstrap RTL محلی؛ شرح ADR-002-SSR-PACKAGE-FIRST.md مرجع است.

ساختار نهایی مسیرها و UI ممکن است با نیازهای تکمیلی اصلاح شود؛ backend، migration و test قبل از UI الزام ثابت است.

## مدل دسترسی

`User -> Grant(user, organization, role, resource_type, resource_id) -> Role -> Capability`

Role با organization خالی، template قابل استفاده در چند سازمان است؛ role با organization مشخص فقط برای همان سازمان قابل تخصیص است. grant همیشه سازمان دارد، حتی اگر role template باشد. مجوز scoped هر بار از database خوانده می‌شود؛ لغو grant بلافاصله مؤثر است.

مرکز policy در `modules/access/policy.py` است. capability ناشناخته، کاربر anonymous/inactive، سازمان inactive، role/grant inactive و scope نامعتبر همگی deny می‌شوند. superadmin برای capability شناخته‌شده دسترسی سراسری دارد، اما به سازمان inactive دسترسی عملیاتی نمی‌گیرد.

course-scoped grant تنها روی UUID مشخص عمل می‌کند و organization-wide را فعال نمی‌کند. سازمان-wide permission روی دوره‌های همان سازمان ارث می‌رسد. در فاز دوره، policy باید organization واقعی دوره را از database دریافت کند؛ UUID دریافتی از client قابل اعتماد نیست.

قیدهای database جلوی scope ناقص و grant تکراری را می‌گیرند. تطابق سازمان role/grant در service/model و در policy دفاعی بررسی می‌شود؛ در PostgreSQL فعلاً trigger یا RLS نداریم. دسترسی سازمانی **application-level** است؛ هر endpoint جدید باید integration test منفی cross-tenant داشته باشد. این نسخه مجوز delegation مدیریتی به اپراتور نمی‌دهد؛ grantها فقط در پنل superadmin تغییر می‌کنند.

## فازها و شرط تحویل

| فاز | خروجی | معیار اصلی پذیرش |
|---|---|---|
| ۱ | هسته، PostgreSQL، RBAC، superadmin، نصب و CI/release | نصب تازه، scope isolation، backup، عدم دسترسی اپراتور به admin کل |
| ۲ | تنظیمات رمزنگاری‌شده providerها، SMS واقعی/OTP، پنل‌های اصلی و delegation امن | OTP واقعی، تک‌مصرفی، محدودیت‌ها و role/scope enforcement |
| ۳ | دوره، enrollment، شماره تکی/لیست/Excel و dashboard learner | فقط شماره مجاز دوره را می‌بیند؛ duplicate/error گزارش می‌شود |
| ۴ | PlugNMeet، لینک حفاظت‌شده، join token و ثبت رویداد معتبر | تست روی سرور واقعی PlugNMeet، webhook verification و replay/idempotency؛ محاسبه حضور در فاز ۶ |
| ۵ | انتخاب و integration موتور آزمون معتبر، question bank، attempts و نمره | آزمایش نمره‌دهی، زمان سرور، autosave، منع پاسخ زودهنگام و duplicate submission |
| ۶ | گزارش حضور/نمره و Excel با privacy و formula protection | reconcile رویدادها و export مطابق scope اپراتور |
| ۷ | مرحله آخر: cleanup، hardening، performance، restore و مستندات کامل | تأیید مالک، آزمون بار/restore و release پایدار نهایی |

هر ردیف فقط با تأیید صریح مالک شروع می‌شود؛ stable یک فاز به معنای LMS کامل نیست. انتخاب نهایی موتور آزمون در آغاز فاز ۵ با بررسی maintenance، license و integration انجام می‌شود. «بدون ایراد» تضمین مطلق ممکن نیست؛ معیار، تست‌های اثبات‌پذیر و موتور معتبر نگهداری‌شده است.

## سیاست integration و داده
- secretهای PlugNMeet و SMS در فاز ۲ با cryptography و کلید مستقل deployment encrypted-at-rest هستند؛ مقدار آنها در UI یا log بازنمایی نمی‌شود.
- API خارجی از backend فراخوانی می‌شود؛ کلید به UI یا learner نمی‌رود.
- PostgreSQL فقط در شبکه internal است. api در شبکه internal و public برای خروج HTTPS به PlugNMeet قرار دارد، اما هیچ پورت host منتشر نمی‌کند؛ ورودی تنها از Caddy است. worker برای SMS خروج شبکه دارد. adapter وبینار همه IPهای DNS را عمومی بررسی و اتصال TLS را به IP انتخاب‌شده با hostname/SNI اصلی pin می‌کند؛ redirect/retry ممنوع‌اند. شبکه public نام شبکه Compose است، نه مجوز دسترسی عمومی به پورت api.
- OTP برای شماره فاقد enrollment پاسخ عمومی می‌دهد ولی حساب/کلاس مجاز ایجاد نمی‌کند؛ ارسال انبوه و هزینه پیامک کنترل شود.
- نام ورودی آزمون نباید هویت تلفنی تأییدشده را تغییر دهد؛ survey پیش از آزمون فقط تکمیل profile است.
- حضور، جلسه رسانه‌ای و attempt آزمون رکوردهای مستقل با foreign key به enrollment و organization خواهند داشت.
- شماره‌های import شده و نام‌ها داده شخصی هستند؛ retention، رضایت و دسترسی گزارش قبل از production نهایی تعیین شود.
