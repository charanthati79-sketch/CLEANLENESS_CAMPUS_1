"""Record structure and input validation."""
import re
from dataclasses import asdict, dataclass
from datetime import date, datetime

CATEGORIES = ["Litter", "Overflowing Bin", "Washroom", "Water Leakage",
              "Food Waste", "Dust/Dirt", "Other"]
STATUSES = ["Open", "In Progress", "Resolved"]
FIELDS = ["id", "report_date", "location", "category", "rating",
          "status", "reporter", "description"]


class ValidationError(ValueError):
    """Raised when a value breaks a domain rule."""


@dataclass
class Report:
    id: int
    report_date: str   # YYYY-MM-DD
    location: str
    category: str
    rating: int        # 1 = very dirty, 5 = very clean
    status: str
    reporter: str
    description: str

    def to_dict(self):
        return asdict(self)


def _clean(value):
    """Trim, collapse spaces and drop control characters."""
    text = "" if value is None else str(value)
    text = re.sub(r"\s+", " ", text)
    return "".join(ch for ch in text if ch.isprintable()).strip()


def validate_text(value, name, low, high):
    text = _clean(value)
    if not low <= len(text) <= high:
        raise ValidationError(f"{name} must be {low}-{high} characters.")
    return text


def validate_location(value):
    text = validate_text(value, "Location", 3, 60)
    if not re.fullmatch(r"[A-Za-z0-9 .,'&()/-]+", text) or not re.search("[A-Za-z]", text):
        raise ValidationError("Location needs letters and no unusual symbols.")
    # Capitalise word starts so 'main canteen' and 'Main Canteen' group together.
    return " ".join(w[0].upper() + w[1:] for w in text.split())


def validate_choice(value, choices, name):
    text = _clean(value).casefold()
    for choice in choices:
        if choice.casefold() == text:
            return choice
    raise ValidationError(f"{name} must be one of: {', '.join(choices)}.")


def validate_rating(value):
    text = _clean(value)
    if not re.fullmatch(r"[1-5]", text):
        raise ValidationError("Rating must be a whole number from 1 to 5.")
    return int(text)


def validate_date(value, today=None):
    text = _clean(value)
    try:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
            raise ValueError
        parsed = datetime.strptime(text, "%Y-%m-%d").date()
    except ValueError:
        raise ValidationError("Date must be a real date in YYYY-MM-DD format.") from None
    if parsed > (today or date.today()):
        raise ValidationError("Date cannot be in the future.")
    if parsed.year < 2020:
        raise ValidationError("Date cannot be before 2020.")
    return parsed.isoformat()


def make_report(report_id, data):
    """Build a Report from a raw dictionary, validating every field."""
    text_id = _clean(report_id)
    if not re.fullmatch(r"[1-9]\d{0,8}", text_id):
        raise ValidationError("ID must be a positive whole number.")
    return Report(
        id=int(text_id),
        report_date=validate_date(data.get("report_date")),
        location=validate_location(data.get("location")),
        category=validate_choice(data.get("category"), CATEGORIES, "Category"),
        rating=validate_rating(data.get("rating")),
        status=validate_choice(data.get("status") or "Open", STATUSES, "Status"),
        reporter=validate_text(data.get("reporter"), "Reporter", 2, 40),
        description=validate_text(data.get("description"), "Description", 5, 200),
    )
