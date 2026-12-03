# بررسی اتصال PlugNMeet

بررسی در 2026-12-04 بر اساس مستندات رسمی و مثال SDK انجام شد. سایت مستندات هنگام fetch مستقیم Cloudflare 403 برمی‌گرداند؛ نسخه رسمی مخزن مستندات با commit `df3cc6abe45bf2490d1ce8ba815a774919d473d9` بررسی شد. **هیچ اتصال عملیاتی به سرور کاربر در فاز ۱ انجام نشده است.**

## تنظیمات لازم در پنل superadmin آینده
- server URL با HTTPS و base API path `/auth`.
- API Key و API Secret همان سرور؛ secret باید encrypted-at-rest و فقط masked باشد.
- client/join URL مطابق نسخه واقعی client نصب‌شده؛ URL نهایی نباید حدس زده شود.
- public HTTPS webhook URL سامانه، فعال‌شده در config سرور یا metadata هنگام ایجاد room.
- room defaults: عنوان، ظرفیت، زمان شروع/پایان، duration و انتخاب‌های ضبط/دسترسی.
- timeout/retry و mapping organization/course/session به `room_id` اختصاصی و participant identity داخلی.
- سیاست recording، retention و ویژگی‌های در دسترس نسخه/مجوز سرور.

برای این اتصال دریافت LiveKit API secret یا رمز حساب زیرساخت از مرورگر لازم نیست؛ موتور PlugNMeet آن را سمت سرور خودش مدیریت می‌کند. موارد محیطی نظیر TURN، DNS و TLS سرور رسانه باید در deployment PlugNMeet درست باشند و جدا از نصب LMS تست شوند.

## احراز API رسمی

همه فراخوانی‌ها `POST` با JSON به server URL + `/auth` + method path هستند. برای نمونه `/auth/room/create` و `/auth/room/getActiveRoomInfo`.

headerهای رسمی:

```text
API-KEY: <server-api-key>
HASH-SIGNATURE: <lowercase hexadecimal HMAC-SHA256>
Content-Type: application/json
```

امضا روی **دقیقاً بایت‌های همان JSON خامی** ساخته می‌شود که ارسال شده‌اند؛ کلید HMAC همان API Secret است. stringify دوباره بدنه بعد از امضا باعث عدم تطابق می‌شود. credentials نمونه demo برای production مناسب نیستند و در پروژه ذخیره نمی‌شوند.

در فاز ۴، adapter باید create/get/end room و دریافت participant token را طبق schema نسخه سرور پیاده کند؛ enrollment و permission باید قبل از صدور token کنترل شود. room_id از UUID داخلی مشتق می‌شود و join token learner نباید moderator باشد.

## تأیید webhook و حضور

طبق مستندات، headerهای `Authorization` و `Hash-Token` یک JWT امضاشده حاوی SHA256 بدنه دارند. مثال رسمی PHP ابتدا JWT را decode/verify و سپس claim `sha256` را با hash باینری بدنه که base64 شده مقایسه می‌کند. این الگو با HMAC header فراخوانی API یکسان نیست.

در implementation باید الگوریتم و key طبق server/SDK pin شود، JWT signature و زمان اعتبار بررسی شود، hash بدنه constant-time مقایسه شود، `event.id` یکتا ثبت و replay/duplicate بدون اثر مضاعف مدیریت شود. نام eventها و payload schema باید به نسخه server واقعی کاربر تطبیق داده شوند.

رویدادهای اصلی: `room_created`، `room_started`، `participant_joined`، `participant_left`، `room_finished` و `session_ended`.

`room_started/room_finished` از LiveKit می‌آیند و ممکن است برای اتاقی که کسی واردش نشده رخ ندهند. `room_created` و `session_ended` توسط خود PlugNMeet ارسال می‌شوند؛ **session_ended پایان authoritative** است. در حضور، قطع ارتباط، چند device، reconnect و رویداد نامرتب باید تست شوند. اتصال‌های هم‌زمان یک نفر با union بازه‌های زمانی جمع شوند، نه جمع ساده مدت هر اتصال.

شناسه session از `room.room_id` و `room.sid` و participant از user ID داخلی نگاشت می‌شود؛ شماره تلفن بهتر است به عنوان public identity در اتاق پخش نشود. صرف کلیک روی لینک دوره مدرک حضور نیست.

## منابع رسمی
- https://www.plugnmeet.org/docs/api/intro
- https://www.plugnmeet.org/docs/api/room/create
- https://www.plugnmeet.org/docs/others/webhooks
- https://github.com/mynaparrot/plugNmeet-docs
- https://github.com/mynaparrot/plugNmeet-sdk-php/blob/main/examples/webhook.php
- https://github.com/mynaparrot/plugNmeet-server

پیش از فاز ۴ لازم است URL و نسخه سرور واقعی، URL client، credentials امن، تنظیم webhook و سیاست recording از مالک دریافت شود.
