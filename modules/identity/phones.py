import phonenumbers
from django.core.exceptions import ValidationError

DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")


def normalize_phone(value):
    if not isinstance(value, str) or len(value) > 40:
        raise ValidationError("شماره تماس معتبر نیست")
    try:
        number = phonenumbers.parse(value.translate(DIGITS).strip(), "IR")
        if not phonenumbers.is_valid_number(number) or number.extension:
            raise ValueError
        return phonenumbers.format_number(number, phonenumbers.PhoneNumberFormat.E164)
    except (phonenumbers.NumberParseException, ValueError) as exc:
        raise ValidationError("شماره تماس معتبر نیست") from exc
