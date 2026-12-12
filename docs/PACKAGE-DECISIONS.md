# دفتر ارزیابی پکیج‌ها — 2026-12-04

## فاز ۶ — بررسی گزارش، 2026-12-11
- metadata PyPI و مستند رسمی openpyxl دوباره بررسی شدند: نسخه فعلی 3.1.5، license MIT و write_only/WriteOnlyCell برای تولید XLSX با حافظه محدود. نسخه قفل‌شده موجود حفظ شد؛ نوشتن ZIP/XML یا engine Excel از صفر نداریم.
- مستند جاری django-import-export نیز بررسی شد؛ ابزار معتبر برای Resource/admin import/export است و تنظیم IMPORT_EXPORT_ESCAPE_FORMULAE_ON_EXPORT دارد. گزارش این پروژه aggregation بین Enrollment/رویداد/Attempt با scope و فایل چندبرگه است، نه export عمومی مدل. افزودن Resource/tablib برای این خروجی محدود ضروری نیست؛ openpyxl مناسب‌تر و از قبل موجود است. این تصمیم به معنی معیوب‌بودن پکیج نیست.
- حضور glue دامنه‌ای روی رویدادهای معتبر Django ORM و datetime استاندارد است: pairing SID، union بازه‌ها، سقف جلسه، گزارش موقت و خطای حجم. پکیج Excel این قواعد RBAC/حضور را پوشش نمی‌دهد؛ ادعای engine آماده با پوشش ۸۰٪ یا تضمین بدون باگ نداریم.
- دفاع formula injection علاوه بر نوع text، پیشوندهای خطرناک پس از whitespace را escape می‌کند؛ سلول‌های نام/شماره/عنوان و numeric نمره با بازخوانی فایل واقعی تست می‌شوند. موتور موجود همراه defusedxml برای ورودی Excel فاز ۳ حفظ شد.
- منابع: https://pypi.org/project/openpyxl/ ، https://openpyxl.readthedocs.io/en/3.1/optimized.html ، https://django-import-export.readthedocs.io/en/stable/installation.html . metadata PyPI، source نصب‌شده WriteOnlyCell/worksheet و مستند official بررسی شدند؛ audit نهایی و CI مستقل باقی می‌مانند.

## فاز ۵ — آزمون، بررسی 2026-12-10

| گزینه | تصمیم | شاهد/محدودیت |
|---|---|---|
| django-quiz-app 0.5.1 | رد نسخه بررسی‌شده | MIT، مخزن tomwalker/django_quiz commit `63e61cb57868c33c3c5bd0c0f360b12ae19d367f`. setup حداقل Django 1.8.19 و Python 2.6/2.7 دارد؛ source از ugettext_lazy و is_authenticated() حذف‌شده استفاده می‌کند. با Django 5.2/Python 3.13 سازگاری ادعا نمی‌شود؛ مدل sitting مجوز tenant/enrollment و autosave revision پروژه را پوشش نمی‌دهد. |
| django-survey-and-report 1.5.0 | رد برای موتور آزمون این پروژه | release 2026-09-27، source Pierre-Sassoulas/django-survey commit `6ce5592deeacea10bee2f1612dbde55055070091`. survey بالغ با login و multi-step است، اما timed attempt، کلید درست/نمره‌دهی سازمانی و scope ما را پوشش نمی‌دهد. LICENSE source، AGPL-3.0 است؛ انتخاب license پروژه هنوز با مالک است و وابستگی copyleft بدون تصمیم مالک تحمیل نمی‌شود. این رد ادعای باگ‌داربودن پکیج نیست. |
| django-survey 0.0.3 / django-quiz 1.0 | بدون استفاده | metadata/maintenance و artifact قابل اتکا برای نیاز حاضر کافی نیستند؛ django-survey release ۲۰۱۱ و URL قدیمی code.google دارد. نام پکیج شاهد اعتبار نیست. |
| django-formtools 2.7 | استفاده | BSD، release 2026-07-09، Django>=5.2؛ source commit `93d2de65874e8cc73207f3bcb886f029ae03512a` بررسی شد. FormPreview اعتبارسنجی، preview و revalidation/HMAC را فراهم می‌کند؛ form الحاقی فقط انتخاب‌های کاربر را دارد، نه کلید درست. signature با primitive salted_hmac Django به user/attempt متصل می‌شود. |
| ساخت/validation/persistence | Django فرم، formset و ORM/transaction موجود | تولید فرم سؤال/گزینه، محدودیت count، row lock، constraint و CSRF از framework بالغ. engine چندمرحله‌ای از پکیج، دامنه امتحان از سرویس‌های پروژه است؛ موتور رسانه یا framework فرم از صفر نوشته نشده. |
| زمان/پردازش expiry | timezone Django و django-q2 موجود | deadline ثابت سرور، job دقیقه‌ای، lazy expiry و finalization idempotent؛ زمان مرورگر مرجع قبولی نیست. |

FormPreview «موتور کامل آزمون آماده» نیست؛ زمان‌بندی، scoring، immutability، tenant/RBAC و revision قواعد دامنه اختصاصی هستند و صادقانه همین‌طور معرفی می‌شوند. هیچ گزینه بررسی‌شده پوشش امن ۸۰٪ نیاز را اثبات نکرد؛ برای رسیدن به عدد دلخواه، ضعف امنیت یا ناسازگاری پنهان نشد و fork بی‌دلیل ساخته نشد. `form_hmac` فقط داده فرم انتخاب کاربر را pickle.dumps می‌کند؛ داده شبکه pickle.loads نمی‌شود. کلید پاسخ وارد آن فرم یا signature نیست.

منابع بررسی: https://pypi.org/project/django-formtools/ ، https://django-formtools.readthedocs.io/en/latest/preview.html ، https://github.com/jazzband/django-formtools ، https://pypi.org/project/django-survey-and-report/ ، https://github.com/Pierre-Sassoulas/django-survey ، https://pypi.org/project/django-quiz-app/ ، https://github.com/tomwalker/django_quiz . نسخه نصب مرجع `uv.lock` است؛ «بدون باگ» تضمین نمی‌شود.

## فاز ۴ — PlugNMeet، بررسی دسامبر ۲۰۲۶

| بخش | تصمیم | شاهد و مرز |
|---|---|---|
| Python SDK PlugNMeet | plugnmeet-sdk 1.0.2، Apache-2.0 — فعلاً رد | مخزن vector-mj/plugnmeet-sdk commit `87b9c6bc8657e350d2cc1bd616b1c32e78928c10`، Python>=3.8، async aiohttp/attrs. source بررسی‌شده timeout محدود صریح، DNS pin/SSRF و منع redirect لازم را پوشش نمی‌دهد، ClientSession تازه و چاپ content_type دارد. برچسب Production/Stable شاهد بلوغ کافی برای الزام امنیتی ما نیست؛ درصد پوشش/بدون باگ ادعا نمی‌شود. |
| JWT webhook | PyJWT 2.15.1، MIT — استفاده | بررسی HS256 با الگوریتم allowlist، issuer/nbf/exp و hash بدنه؛ JWT دستی نوشته نمی‌شود. |
| HTTPS transport | urllib3 2.8.0 و certifi 2026.11.20 — استفاده | primitive بالغ pool/TLS/timeout/CA؛ adapter محدود قرارداد رسمی HMAC، مقصد عمومی pinشده، بدون redirect/retry و پاسخ bounded. موتور وبینار بازنویسی نشده است. |
| داده/دسترسی/UI | ORM/transaction/forms/session Django و Bootstrap RTL موجود | constraintها، scoped RBAC، CSRF و rendering یکپارچه؛ بدون framework جدید یا HTTP داخلی. |

منابع: https://pypi.org/project/plugnmeet-sdk/ ، https://github.com/vector-mj/plugnmeet-sdk ، https://pypi.org/project/PyJWT/ ، https://github.com/jpadilla/pyjwt . قرارداد official docs/server/protocol و SDK PHP مطابق [PLUGNMEET.md](PLUGNMEET.md) مقایسه شد؛ تفاوت created_at رشته‌ای source و createdAt عددی مستندات در receiver تست شده است. glue کوچک روی پکیج بالغ به SDK فاقد کنترل‌های ضروری ترجیح دارد؛ هیچ fork بی‌دلیل اضافه نشد.

## اصلاح نصاب — 2026-12-08
- مستندات رسمی Docker Compose named volumes و GitHub REST Releases دوباره بررسی شدند: volume از کانتینر مستقل است و latest API پیش‌انتشارها را برنمی‌گرداند. کانال preview از list releases و ترتیب SemVer با شرط asset کامل استفاده می‌کند؛ بدون clone/اجرای کد آزمایش‌نشده main.
- Docker Compose بالغ، PostgreSQL pg_dump، Bash/whiptail و Python standard library موجود حفظ شدند. افزودن Ansible/SDK GitHub/Textual به host برای این دامنه محدود پوشش کافی بدون هزینه bootstrap اضافه ندارد؛ orchestrator یا primitive رمزنگاری تازه ساخته نشد. انتخاب نسخه، کنترل asset و سیاست lifecycle glue پروژه روی API و Compose رسمی‌اند.
- مرزها: SHA256/digest کنترل صحت در اعتماد GitHub/TLS است، نه امضای مستقل؛ major PostgreSQL خودکار ارتقا نمی‌یابد؛ volume جای backup خارج سرور نیست. شرط ۸۰٪ یا «بدون باگ» برای بسته‌ای بدون شواهد ادعا نمی‌شود.
- منابع رسمی بررسی‌شده: https://docs.docker.com/reference/compose-file/volumes/ و https://docs.github.com/en/rest/releases/releases . صفحات رسمی دریافت و رفتار با تست انتخاب release و recreate واقعی PostgreSQL بررسی شد.

## بررسی فاز سوم — 2026-12-06
- openpyxl 3.1.5 (MIT): engine بالغ خواندن xlsx، read_only و نوع سلول؛ انتخاب همراه defusedxml 0.7.1 (PSF) و محدودیت ZIP/XML/ردیف. نسخه قدیمی defusedxml به معنی تضمین نگهداری فعال نیست؛ audit و تست دفاعی همچنان لازم‌اند.
- django-import-export 4.4.6 (BSD) و Resource/dry-run/queryset scoped بررسی شدند؛ import مدل عمومی، ثبت‌نام دو مدل User/Enrollment با حفظ profile و deny حساب مدیریتی را خودکار حل نمی‌کند. برای ورودی محدود یک ستون، openpyxl با glue transaction دامنه‌ای انتخاب شد؛ backend import عمومی موازی اضافه نشد.
- django-courses 1.0a0 در PyPI alpha بود؛ شواهد کافی پوشش RBAC/هویت تلفنی/امنیت سازمانی پیدا نشد. django-lms در PyPI هنگام بررسی 404 بود، نه اینکه تمام جامعه LMS وجود نداشته باشد. Course/Enrollment روی ORM/Forms/transaction بالغ Django ساخته شدند؛ پوشش اثبات‌شده ۸۰٪ توسط پکیج LMS شناسایی نشده و درصد/بدون‌باگ جعل نمی‌شود.
- TUI: whiptail بسته Ubuntu/newt + Python standard library/Bash؛ Textual/Rich برای منوی کوچک host وابستگی pip اضافی ایجاد می‌کنند. whiptail با fallback متنی انتخاب شد؛ کتابخانه‌های برنامه داخل Docker هستند.

منابع: https://pypi.org/project/openpyxl/ ، https://openpyxl.readthedocs.io/ ، https://openpyxl.readthedocs.io/en/3.1/optimized.html ، https://pypi.org/project/defusedxml/ ، https://github.com/tiran/defusedxml ، https://django-import-export.readthedocs.io/en/latest/advanced_usage.html ، https://pypi.org/project/django-courses/ . نسخه/source نصب‌شده و integration تست شدند؛ audit نهایی مستقل است.

## فاز سوم — بررسی 2026-12-06
- openpyxl **3.1.5** (MIT): انتخاب برای خواندن xlsx در read_only، تشخیص نوع سلول و استفاده مجدد در export آینده. engine خواندن Excel از پکیج است؛ normalization، محدودیت منابع و transaction ثبت‌نام glue دامنه‌ای هستند.
- defusedxml **0.7.1** (PSF): همراه openpyxl برای مقابله با XML entity؛ نسخه قدیمی‌تر به معنی تضمین maintenance فعال نیست. محدودیت ZIP، ردیف/ستون و تست ورودی مخرب همچنان لازم‌اند.
- django-import-export **4.4.6** (BSD): بررسی شد؛ Resource، dry-run و scoped queryset مناسب import مدل عمومی‌اند، اما نیاز این فاز یک ستون شماره به دو مدل User/Enrollment با حفظ profile، deny حساب مدیریتی و یک transaction است. افزودن import مدل عمومی یا admin parallel، قواعد scope را خودکار حل نمی‌کند. openpyxl زیربنای بالغ کمتر و مناسب‌تری برای همین ورودی محدود است.
- django-courses **1.0a0**: PyPI بررسی شد؛ alpha بودن و عدم شواهد کافی پوشش RBAC/enrollment تلفنی/امنیت سازمانی باعث عدم انتخاب شد. django-lms در PyPI هنگام بررسی 404 بود؛ این به معنی نبود تمام پروژه‌های LMS جامعه نیست.
- Course/Enrollment با Django ORM/Forms/transactions ساخته شدند؛ هیچ موتور LMS بالغ با پوشش اثبات‌شده حدود ۸۰٪ الزامات خاص این فاز شناسایی نشد. درصد پوشش یا «بدون باگ» جعل نمی‌شود.
- TUI: whiptail بسته سیستم Ubuntu بر پایه newt، همراه Python standard library و Bash برای bootstrap. Textual/Rich برای برنامه‌های پیچیده‌تر مفیدند اما اضافه‌کردن pip محیط host فقط برای یک منوی مدیریت، وابستگی و bootstrap اضافه ایجاد می‌کند؛ whiptail و fallback متنی انتخاب شدند. نصب کتابخانه‌های برنامه داخل Docker باقی می‌ماند.

منابع بررسی: https://pypi.org/project/openpyxl/ ، https://openpyxl.readthedocs.io/ ، https://openpyxl.readthedocs.io/en/3.1/optimized.html ، https://pypi.org/project/defusedxml/ ، https://github.com/tiran/defusedxml ، https://django-import-export.readthedocs.io/en/latest/advanced_usage.html ، https://pypi.org/project/django-courses/ . نسخه‌ها، source XML و قابلیت read_only با dependency نصب‌شده و تست integration بررسی شدند؛ audit نهایی مستقل انجام می‌شود.

معیارها: maintenance/source رسمی، license، سازگاری Python 3.13 و Django 5.2، کیفیت تست، امنیت و پوشش نیاز سازمانی. نسخه lockfile مرجع نصب است. «بدون باگ» یا درصد پوشش اثبات‌نشده ادعا نمی‌شود.

| بخش | گزینه و تصمیم | دلیل/مرز |
|---|---|---|
| auth/session/forms/ORM | Django 5.2 LTS — استفاده | زیرساخت نگهداری‌شده؛ بازنویسی primitiveها ممنوع |
| OTP lifecycle | django-otp 1.7.5 — استفاده | Device، CooldownMixin، ThrottlingMixin و primitive تولید token؛ plugin دامنه‌ای برای hash، محدودیت ثابت و مصرف اتمیک لازم است |
| passwordless phone auth | django-allauth 65.23.0 — فعلاً رد برای SMS | source فرایند login_by_code مقدار code را plaintext در session state می‌گذارد؛ الزام عدم ذخیره OTP خام را پوشش نمی‌دهد؛ پکیج معتبر است اما برای این نیاز مناسب نیست |
| phone verification | django-phone-verify — رد | security_code در CharField و __str__ شامل code است؛ با سیاست hash و عدم افشای OTP ناسازگار |
| رمزنگاری provider secrets | cryptography 51.0.0 — استفاده | Fernet/MultiFernet، کلید مستقل محیط و rotation؛ نه الگوریتم دست‌ساز |
| CSP | django-csp 4.0 — استفاده | policy استاندارد header و middleware با self-hosted assets |
| UI SSR | django-bootstrap5 26.4 + Bootstrap 5.3.9 RTL — استفاده | rendering فرم/خطا، اجزای responsive و UI پایه به‌جای نوشتن framework جدید؛ طراحی/منطق دامنه اختصاصی |
| SMS کاوه‌نگار | SDK PyPI 1.1.2 — رد نسخه فعلی | release سال ۲۰۱۸، نبود timeout در requests.post و repr شامل API key؛ source مخزن جدید این موارد را اصلاح کرده ولی release PyPI یکسان نیست |
| SMS transport | Requests نگهداری‌شده + adapter کوچک مطابق protocol رسمی | timeout، بررسی TLS، مقصد ثابت، عدم retry ارسال و عدم افشای خطای provider؛ تا release مناسب SDK منتشر شود؛ glue است نه موتور SMS مستقل |
| شماره تلفن | phonenumbers موجود — استفاده | canonical E.164 و اعتبارسنجی؛ تغییر غیرضروری schema user انجام نمی‌شود |
| بازبینی RBAC موجود | django-guardian 3.5.2 و rules 3.5 — فعلاً بدون جایگزینی | guardian مجوز object و rules predicate را پوشش می‌دهند، نه role template سازمانی، deny و delegation subset پروژه؛ افزودن backend مجوز دوم بدون پوشش کافی ریسک ناسازگاری دارد. مدل foundation حفظ و قواعد دامنه با ORM/transaction بالغ Django تست شدند |
| صف ارسال | django-q2 1.11.1 — استفاده | ORM broker روی PostgreSQL، signed tasks، worker همان monolith؛ جداسازی زمان پاسخ ورود از network SMS. task فقط device ID/challenge دارد و OTP خام در صف نیست |

## بررسی source
- django-allauth: BaseConfirmAuthenticationCodeProcess.generate_code مقدار self.state['code'] را ذخیره می‌کند.
- django-phone-verify: SMSVerification.security_code و __str__ خام بررسی شد.
- django-otp: Device، CooldownMixin و ThrottlingMixin و توصیه قفل device قبل از verify بررسی شد؛ SideChannelDevice پیش‌فرض token خام دارد و به همین دلیل از آن subclass نمی‌کنیم.
- SDK کاوه‌نگار 1.1.2 نصب‌شده روی PyPI و source رسمی commit `864110495594fbf838c1e7c42b326ea1048918a2` مقایسه شدند؛ source جدید timeout و masking دارد، اما در package نصب‌شده نیست.

## پوشش نیاز
UI framework، فرم/validation، رمزنگاری، session و کنترل‌های عمومی OTP از پکیج‌های بالغ گرفته می‌شوند. enrollment سازمانی، subset permission در delegation، atomic consume و اتصال provider قواعد اختصاصی پروژه هستند. عدد ۸۰٪ برای OTP سازمانی تأیید نشده و به‌عنوان حقیقت گزارش نمی‌شود؛ گزینه‌ای که کد خام را ذخیره کند صرفاً برای کاهش کدنویسی پذیرفته نیست.

## منابع رسمی
- https://django-otp-official.readthedocs.io/
- https://github.com/django-otp/django-otp
- https://docs.allauth.org/en/latest/
- https://github.com/pennersr/django-allauth
- https://github.com/CuriousLearner/django-phone-verify
- https://github.com/kavenegar/kavenegar-python
- https://kavenegar.com/rest.html
- https://github.com/pyca/cryptography
- https://github.com/mozilla/django-csp
- https://github.com/zostera/django-bootstrap5
- https://getbootstrap.com/docs/5.3/getting-started/rtl/

live SMS بدون کلید و template مالک هنوز آزمایش نشده است؛ fake/console adapter وارد runtime نمی‌شود.
در بازبینی foundation، README/source رسمی guardian و rules بررسی شد: https://github.com/django-guardian/django-guardian و https://github.com/dfunckt/django-rules . این دو پکیج معتبرند اما پوشش ۸۰٪ نیاز RBAC چندسازمانی فعلی اثبات نشد؛ موتور مجوز موازی اضافه نشده است.
برای queue، SignedPackage و امضای پیش از deserialize و max_attempts بررسی شد. محتوای موقت ارسال با Fernet در device نگهداری و هنگام claim پاک می‌شود؛ verification فقط hash است. ارسال ambiguous/crashed خودکار retry نمی‌شود تا پیامک تکراری ساخته نشود. صف توسعه داخلی و worker از همان source/image است، نه microservice مستقل. منبع: https://django-q2.readthedocs.io/
