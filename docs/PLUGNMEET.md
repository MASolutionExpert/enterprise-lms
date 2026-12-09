# اتصال PlugNMeet — فاز ۴

بررسی قرارداد مستندات رسمی و source در دسامبر ۲۰۲۶؛ این سند ادعای آزمون زنده موتور مالک نیست.

## اطلاعات لازم از مدیر موتور
- URL عمومی HTTPS سرور با مسیر خالی یا `/auth`؛ adapter مسیر `/auth/room/...` را می‌سازد. query/fragment/credential و IP خصوصی پذیرفته نیستند.
- API Key و API Secret همان موتور. Key باید ASCII قابل چاپ بدون فاصله و Secret حداقل ۳۲ بایت و مطابق تنظیم واقعی موتور باشد؛ Secret دلخواه در LMS کلید موتور را تغییر نمی‌دهد.
- URL دقیق کلاینت نصب‌شده، HTTPS بدون query/fragment؛ ورود با `?access_token=` انجام می‌شود. URL واقعی را حدس نزنید.
- نسخه واقعی server/client و فعال‌بودن `webhook_conf`. URL webhook اتاق از `PUBLIC_DOMAIN` نصاب با مسیر `/integrations/plugnmeet/webhook/` ساخته می‌شود.
- خروج HTTPS از api، دسترسی موتور به webhook عمومی LMS، DNS، گواهی معتبر، firewall رسانه و NTP هر دو سرور.

نیازی به LiveKit Secret در LMS یا مرورگر نیست؛ PlugNMeet رسانه را مدیریت می‌کند. نصاب LMS موتور رسانه را provision نمی‌کند.

## پنل و قرارداد
در سوپرادمین بخش اتصال‌ها URL/کلیدها را ثبت و اتصال را فعال کنید. کلید خالی مقدار رمزنگاری‌شده قبلی را حفظ می‌کند. تست API یک room_id تصادفی ناموجود را با isRoomActive بررسی می‌کند؛ status=true و is_active=false احراز معتبر است، نه آماده‌بودن رسانه.

اپراتور مجاز در تب وبینار ظرفیت ۱..۱۰۰۰، مدت ۱..۱۴۴۰ دقیقه و دوربین را تنظیم می‌کند. ضبط خاموش و auto_gen_user_id=false است. شناسه opaque به موتور می‌رود؛ اتصال دوباره همان participant طبق رفتار موتور اتصال قبلی را جایگزین می‌کند، نه تضمین امنیتی دستگاه.

API POST JSON UTF-8 دقیقاً با HMAC-SHA256 امضا و در HASH-SIGNATURE همراه API-KEY فرستاده می‌شود. TLS با IP عمومی DNS pin و hostname/SNI اصلی تأیید می‌گردد. redirect/retry و پاسخ فشرده ممنوع؛ timeout اتصال ۵ و خواندن ۱۰ ثانیه و سقف پاسخ ۲۵۶ KiB است.

وب‌هوک JWT HS256 در Authorization یا Hash-Token، issuer=API Key، exp/nbf و claim sha256 به‌صورت base64 digest باینری دارد. دو header اگر موجود باشند باید برابر باشند. source رسمی protojson با UseProtoNames=true زمان را `created_at` رشته ده‌دهی می‌فرستد؛ `createdAt` عددی مستندات نیز پشتیبانی و تعارض رد می‌شود. سقف body ۶۴ KiB و token ۸ KiB است.

room_created/started/finished، session_ended و participant_joined/left پذیرفته می‌شوند؛ نوع ناشناخته با امضای معتبر نادیده گرفته می‌شود. session_ended مرجع بستن است. event id/hash و session/SID از replay/برخورد جلوگیری می‌کنند. snapshot کلید هر جلسه rotation تنظیمات را از نشست باز جدا می‌کند. نکات محدودیت لغو اتصال در [PHASE-4.md](PHASE-4.md).

## منابع و محدودیت نسخه
- https://www.plugnmeet.org/docs/api/intro
- https://www.plugnmeet.org/docs/api/room/create
- https://www.plugnmeet.org/docs/api/room/join
- https://www.plugnmeet.org/docs/api/room/is-active
- https://www.plugnmeet.org/docs/api/room/room-info
- https://www.plugnmeet.org/docs/others/webhooks
- https://github.com/mynaparrot/plugNmeet-docs — commit `4357af8682b8946cfa72f708a4ef73ebc54650c9`
- https://github.com/mynaparrot/plugNmeet-server — commit `3d349b89d00569935f7835811594dc79f9d93e5a`
- https://github.com/mynaparrot/plugnmeet-protocol — وابستگی سرور `v1.6.4-0.20261207173526-dcc4acb08388`، notifier.go و protobuf webhook بررسی شدند.
- https://github.com/mynaparrot/plugNmeet-sdk-php

این قرارداد تأیید همه نسخه‌های قدیمی موتور نیست. در source notifier بررسی‌شده TLS خروجی موتور InsecureSkipVerify بود؛ receiver ما JWT/hash را تأیید و outbound LMS همیشه TLS را سخت‌گیرانه بررسی می‌کند. تنظیم/اصلاح موتور خارجی را جدا با مدیر آن مرور کنید؛ source موتور در این مخزن تغییر نمی‌کند.
