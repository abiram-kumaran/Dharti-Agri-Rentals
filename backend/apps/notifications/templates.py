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
    "BREAKDOWN_DELAY": (
        "नमस्ते {farmer_name}, मशीन खराब होने से आपकी बुकिंग #{token_no} में देरी हो रही है। "
        "नई अनुमानित तारीख: {date}। देरी के लिए खेद है।"
    ),
    "JOB_OTP": ("आपके खेत का काम पूरा हुआ: {area} एकड़। पुष्टि के लिए यह कोड ऑपरेटर को बताएँ: {otp}"),
    "BILL": (
        "नमस्ते {farmer_name}, बिल {invoice_no} ({date})\n"
        "सेवा: {service_name}\n"
        "मात्रा: {qty_text}\n"
        "दर: ₹{rate}\n"
        "इस बिल का कुल: ₹{total}\n"
        "आपका कुल बकाया: ₹{balance_due}\n"
        "देय तिथि: {due_date}\n"
        "भुगतान: नकद / UPI / फसल बिकने के बाद"
    ),
    "STUBBLE_ADVICE": (
        "फसल कटाई के बाद पराली न जलाएँ। जलाने पर सरकारी योजना के लाभ और MSP पर फसल बिक्री "
        "पर रोक लग सकती है। पराली कटाई (स्ट्रॉ रीपर) के लिए हम {date} के आसपास का समय सुझा "
        "रहे हैं। मंज़ूर हो तो बताएँ।"
    ),
    "TOOL_OVERDUE": (
        "नमस्ते {farmer_name}, {tool_name} की वापसी की तारीख {due_date} थी। कृपया लौटाएँ; "
        "प्रतिदिन ₹{late_fee} विलंब शुल्क लगेगा।"
    ),
    "MECHANIC_ALERT": "{machine} खराब: {description}. जगह: {village}. जल्दी देखें।",
    "REMINDER_1": (
        "नमस्ते {farmer_name}, बिल {invoice_no} की देय तिथि {due_date} थी। "
        "आपका ₹{balance_due} बकाया है। कृपया समय पर भुगतान करें।"
    ),
    "REMINDER_2": (
        "नमस्ते {farmer_name}, बिल {invoice_no} पर आपका ₹{balance_due} बकाया अब भी है "
        "(देय तिथि {due_date})। कृपया जल्द भुगतान करें।"
    ),
    "REMINDER_3": (
        "नमस्ते {farmer_name}, बिल {invoice_no} की ₹{balance_due} बकाया राशि कई दिनों से "
        "लंबित है (देय तिथि {due_date})। कृपया तुरंत भुगतान करें, अन्यथा आगे की बुकिंग "
        "रोकी जा सकती है।"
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
