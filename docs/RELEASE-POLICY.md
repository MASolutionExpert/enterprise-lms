# قانون انتشار و تأیید

## prerelease
1. هر تغییر معنادار در git ثبت و بلافاصله push می‌شود؛ تغییرات ریزِ در حال ویرایش به checkpoint قابل تست گروه‌بندی می‌شوند.
2. پیش از commit، secret scan و تست انجام شود؛ `.env` و backup هرگز commit نشوند.
3. `VERSION` و `pyproject.toml` را با SemVer prerelease جدید هماهنگ کنید.
4. tag مثل `v0.1.0-alpha.2` push شود؛ workflow `prerelease.yml` تمام CI را روی همان tag دوباره اجرا می‌کند.
5. پس از موفقیت، installer archive و SHA256SUMS در GitHub **prerelease** منتشر می‌شود؛ CI ناکام release تولید نمی‌کند.
6. مالک نسخه را روی سرور واقعی آزمایش و نتیجه را در issue پذیرش یا گفتگو ثبت می‌کند.

script `scripts/checkpoint.sh` lint، migration check، test، secret pattern guard، commit، push branch و push prerelease tag را در یک مسیر اجرا می‌کند. احراز GitHub از محیط امن `GH_TOKEN`/credential helper است؛ توکن در script یا مخزن قرار نمی‌گیرد. full-history secret scan در CI نیز انجام می‌شود.

CI برای branch main هر push را ثبت و بررسی می‌کند؛ به دلیل نیاز حفظ سریع تغییرات، push مستقیم automation مجاز است، اما artifact قابل نصب فقط از tag با CI موفق صادر می‌شود. releaseها باید append-only باشند؛ tag منتشرشده rewrite یا حذف نشود.

## stable
- بعد از **تأیید صریح Milad Alefn روی سرور واقعی**، owner acceptance issue در همین مخزن ثبت شود.
- workflow دستی `promote.yml` با tag prerelease دقیق و URL آن issue اجرا شود.
- GitHub environment به نام `production-release` باید required reviewer مالک داشته باشد؛ workflow نبود reviewer را fail می‌کند.
- دستی‌بودن trigger و required reviewer، مانع stable خودکار بعد از CI می‌شوند. متن تأیید کاربر جایگزین review محیط GitHub نیست و برعکس؛ هر دو لازم‌اند.
- stable tag از همان SHA آزموده‌شده ساخته می‌شود؛ source یا installer در promotion دوباره build نمی‌شود و assetهای prerelease عیناً منتقل می‌شوند. شماره build در `VERSION` برای ردیابی همان artifact باقی می‌ماند؛ نام stable در release metadata ثبت می‌شود.
- activation workflow توسط owner و review همان owner مجاز است؛ برای تیم چندنفره می‌توان prevent_self_review را فعال کرد.
- بعد از تحویل هر فاز منتظر اجازه شروع فاز بعد بمانید؛ promotion به معنای اجازه توسعه مرحله بعد نیست.

## مجوز token و تداوم

برای ساخت repo، push workflowها، release و تنظیم environment، credential باید دسترسی لازم به repository و workflowها داشته باشد. token افشاشده در گفتگو باید revoke/rotate شود. استفاده جاری فقط برای عملیات صریح درخواست‌شده بوده و در هیچ فایل پروژه یا git config ذخیره نمی‌شود؛ برای جلسه بعدی credential جدید از مسیر امن دریافت شود.

وجود pipeline در source، اجرای موفق آن یا انتشار موفق release را اثبات نمی‌کند؛ نتیجه هر اجرا و release URL باید جداگانه گزارش شود. برای حفظ کار خارج از محیط موقت، مخزن remote مرجع است؛ automatic background work خارج از درخواست یا schedule فعال ادعا نشود.
