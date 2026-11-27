import hashlib
import json
from datetime import date
from decimal import Decimal, InvalidOperation, localcontext


MAX_TRANSCRIPT_CHARS = 5000
MAX_MONEY_RUPEES = 9_007_199_254_740_991
MAX_WORKSITE_LENGTH = 120
MAX_EMPLOYER_LENGTH = 120
_CENT = Decimal("0.01")


class ValidationError(ValueError):
    pass


def _decimal(value, field, *, allow_none=False, positive=False):
    if value is None and allow_none:
        return None
    if isinstance(value, bool) or not isinstance(value, (str, int, float, Decimal)):
        raise ValidationError(f"{field} must be a number.")
    try:
        number = Decimal(str(value).strip())
    except (InvalidOperation, ValueError):
        raise ValidationError(f"{field} must be a number.") from None
    if not number.is_finite() or number < 0 or (positive and number == 0):
        raise ValidationError(f"{field} must be a valid positive number.")
    if number > MAX_MONEY_RUPEES:
        raise ValidationError(f"{field} is too large.")
    try:
        cent_value = number.quantize(_CENT)
    except InvalidOperation:
        raise ValidationError(f"{field} is too large.") from None
    if number != cent_value:
        raise ValidationError(f"{field} can have at most two decimal places.")
    return number


def _optional_text(value, field, max_length):
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValidationError(f"{field} must be text.")
    value = value.strip()
    if len(value) > max_length:
        raise ValidationError(f"{field} must be {max_length} characters or fewer.")
    return value or None


def normalize_work_details(values, *, require_complete=False):
    fields = {
        "employer",
        "worksite",
        "work_date",
        "daily_wage",
        "days_worked",
        "overtime_hours",
        "amount_received",
    }
    if not isinstance(values, dict) or set(values) != fields:
        raise ValidationError("Work details are incomplete or contain unknown fields.")

    employer = _optional_text(values["employer"], "Employer", MAX_EMPLOYER_LENGTH)
    worksite = _optional_text(values["worksite"], "Worksite", MAX_WORKSITE_LENGTH)
    work_date = _optional_text(values["work_date"], "Work date", 10)
    if work_date:
        try:
            parsed_date = date.fromisoformat(work_date)
        except ValueError:
            raise ValidationError("Enter a valid work date.") from None
        if parsed_date.isoformat() != work_date:
            raise ValidationError("Enter a valid work date.")

    daily_wage = _decimal(values["daily_wage"], "Daily wage", allow_none=True)
    days_worked = _decimal(
        values["days_worked"], "Days worked", allow_none=True, positive=True
    )
    overtime_hours = _decimal(
        values["overtime_hours"], "Overtime hours", allow_none=True
    )
    amount_received = _decimal(
        values["amount_received"], "Amount received", allow_none=True
    )

    for field, value in (("Daily wage", daily_wage), ("Amount received", amount_received)):
        if value is not None and value != value.to_integral_value():
            raise ValidationError(f"{field} must be a whole number of rupees.")

    details = {
        "employer": employer,
        "worksite": worksite,
        "work_date": work_date,
        "daily_wage": int(daily_wage) if daily_wage is not None else None,
        "days_worked": format(days_worked, ".2f") if days_worked is not None else None,
        "overtime_hours": (
            format(overtime_hours, ".2f") if overtime_hours is not None else None
        ),
        "amount_received": (
            int(amount_received) if amount_received is not None else None
        ),
    }

    if require_complete:
        missing = [
            label
            for field, label in (
                ("employer", "employer"),
                ("work_date", "work date"),
                ("daily_wage", "daily wage"),
                ("days_worked", "days worked"),
                ("amount_received", "amount received"),
            )
            if details[field] is None
        ]
        if missing:
            raise ValidationError(
                "Enter the required details: " + ", ".join(missing) + "."
            )

    return details


def validate_transcript(value):
    if not isinstance(value, str) or not value.strip():
        raise ValidationError("Work notes are required.")
    transcript = value.strip()
    if len(transcript) > MAX_TRANSCRIPT_CHARS:
        raise ValidationError(
            f"Work notes must be {MAX_TRANSCRIPT_CHARS} characters or fewer."
        )
    return transcript


def format_money(amount):
    formatted = format(Decimal(amount), "f")
    if "." not in formatted:
        return formatted + ".00"
    whole, fraction = formatted.split(".", maxsplit=1)
    fraction = fraction.rstrip("0")
    return whole + "." + fraction.ljust(2, "0")


def format_decimal_quantity(value):
    formatted = format(Decimal(value), "f")
    if "." not in formatted:
        return formatted + ".00"
    whole, fraction = formatted.split(".", maxsplit=1)
    return whole + "." + fraction.ljust(2, "0")


def work_record_dict(row):
    record = dict(row)
    with localcontext() as context:
        context.prec = 100
        earned = Decimal(record["daily_wage"]) * Decimal(record["days_worked"])
        pending = earned - Decimal(record["amount_received"])
        record["total_earned"] = format_money(earned)
        record["pending_balance"] = format_money(pending)
    return record


def record_fingerprint(details, transcript):
    canonical = json.dumps(
        {"details": details, "transcript": transcript},
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()

