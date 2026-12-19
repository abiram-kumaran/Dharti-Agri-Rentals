"""Hindi plain-text message templates (docs/04 §4.13). Self-contained, no links.

PA adds the scheduling templates (BOOKING_CONFIRMED, BOOKING_WAITLISTED, RAIN_RESCHEDULED);
C extends this module with the remaining templates. ``render`` fills every placeholder so
``Outbox.rendered_text`` is always complete (T13 asserts no leftover braces).
"""

from __future__ import annotations

from apps.common.errors import ValidationFailed

TEMPLATES: dict[str, str] = {
    "BOOKING_CONFIRMED": (
        "नमस्ते {farmer_name}, आपकी बुकिंग #{token_no} पक्की हो गई है।\n"
        "सेवा: {service_name}\n"
        "तारीख: {date}  समय: {time}\n"
        "ऑपरेटर: {operator_name} ({operator_phone})\n"
        "धरती एग्री रेंटल्स"
    ),
    "BOOKING_WAITLISTED": (
        "नमस्ते {farmer_name}, आपकी बुकिंग #{token_no} कतार में है। आपका नंबर: {position}। "
        "अनुमानित तारीख: {eta_date}। तारीख पक्की होते ही हम बताएँगे।"
    ),
    "RAIN_RESCHEDULED": (
        "नमस्ते {farmer_name}, बारिश के कारण आपकी बुकिंग #{token_no} की तारीख बदली गई है। "
        "नई तारीख: {date}, समय: {time}। कतार में आपकी जगह वही रहेगी। असुविधा के लिए खेद है।"
    ),
}


def render(template_code: str, context: dict) -> str:
    """Fill a template; raises VALIDATION_ERROR if the code is unknown or a placeholder is
    missing (never send half-rendered text to a farmer)."""
    template = TEMPLATES.get(template_code)
    if template is None:
        raise ValidationFailed(fields={"template_code": [f"Unknown template {template_code}."]})
    try:
        text = template.format(**context)
    except KeyError as exc:
        raise ValidationFailed(
            fields={"payload": [f"Missing placeholder {exc.args[0]} for {template_code}."]}
        ) from exc
    if "{" in text or "}" in text:
        raise ValidationFailed(fields={"payload": ["Template placeholders not fully filled."]})
    return text
