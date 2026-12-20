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
    # PE differentiator draft templates (wording pending owner review — see docs/12).
    "QUEUE_POSITION": (
        "नमस्ते {farmer_name}, {service_name} के लिए कतार में आपका नंबर #{position} है "
        "(टोकन #{token_no}, गाँव: {village})। अनुमानित तारीख: {eta_date}।"
    ),
    "REPLAN_APPLIED": (
        "नमस्ते {farmer_name}, {reason} के कारण आपकी बुकिंग #{token_no} ({service_name}) "
        "का नया समय तय हुआ है। नई तारीख: {date}, समय: {time}। कतार में आपकी जगह वही रहेगी।"
    ),
    "AREA_DISPUTE": (
        "बुकिंग #{token_no}: दावा क्षेत्र {claimed_acres} एकड़ और मापा क्षेत्र {measured_acres} एकड़ "
        "में ±{tolerance_pct}% से अधिक अंतर है। बिल समीक्षा तक ड्राफ्ट में है।"
    ),
    "EMPLOYEE_STATUS": (
        "नमस्ते {employee_name}, आपका खाता स्थिति अपडेट: {status_label}। संदेश ({actor_name}): {message}"
    ),
    "EMPLOYEE_LEAVE": (
        "नमस्ते {employee_name}, आपकी छुट्टी स्वीकृत/दर्ज की गई है: "
        "{start_text} से {end_text} तक। कारण ({actor_name}): {reason}"
    ),
}


# English fallbacks (docs/04 §4.13): same placeholders as the Hindi templates. Used when a
# recipient's language is English or if a Hindi template is ever missing.
TEMPLATES_EN: dict[str, str] = {
    "BOOKING_CONFIRMED": (
        "Hello {farmer_name}, your booking #{token_no} is confirmed.\n"
        "Service: {service_name}\n"
        "Date: {date}  Time: {time}\n"
        "Operator: {operator_name} ({operator_phone})\n"
        "Dharti Agri Rentals"
    ),
    "BOOKING_WAITLISTED": (
        "Hello {farmer_name}, your booking #{token_no} is in the queue. "
        "Your position: {position}. Estimated date: {eta_date}. We will confirm the date soon."
    ),
    "RAIN_RESCHEDULED": (
        "Hello {farmer_name}, because of rain your booking #{token_no} has been rescheduled. "
        "New date: {date}, time: {time}. Your queue place is unchanged. Sorry for the trouble."
    ),
    "BREAKDOWN_DELAY": (
        "Hello {farmer_name}, a machine breakdown is delaying your booking #{token_no}. "
        "New estimated date: {date}. Sorry for the delay."
    ),
    "JOB_OTP": (
        "Work on your field is complete: {area} acres. "
        "Share this code with the operator to confirm: {otp}"
    ),
    "BILL": (
        "Hello {farmer_name}, bill {invoice_no} ({date})\n"
        "Service: {service_name}\n"
        "Quantity: {qty_text}\n"
        "Rate: Rs. {rate}\n"
        "Bill total: Rs. {total}\n"
        "Total due: Rs. {balance_due}\n"
        "Due date: {due_date}\n"
        "Payment: Cash / UPI / after harvest"
    ),
    "STUBBLE_ADVICE": (
        "Please do not burn stubble after harvest. Burning can forfeit government scheme "
        "benefits and block MSP crop sales. We suggest straw reaping around {date}. "
        "Tell us if you accept."
    ),
    "TOOL_OVERDUE": (
        "Hello {farmer_name}, {tool_name} was due back on {due_date}. Please return it; "
        "a late fee of Rs. {late_fee} per day applies."
    ),
    "MECHANIC_ALERT": (
        "{machine} needs attention: {description}. Location: {village}. Please check soon."
    ),
    "REMINDER_1": (
        "Hello {farmer_name}, bill {invoice_no} was due on {due_date}. "
        "Rs. {balance_due} is outstanding. Please pay on time."
    ),
    "REMINDER_2": (
        "Hello {farmer_name}, Rs. {balance_due} is still outstanding on bill {invoice_no} "
        "(due {due_date}). Please pay soon."
    ),
    "REMINDER_3": (
        "Hello {farmer_name}, Rs. {balance_due} on bill {invoice_no} has been pending for "
        "several days (due {due_date}). Please pay immediately, otherwise further bookings "
        "may be held."
    ),
    # PE differentiator draft templates (wording pending owner review — see docs/12).
    "QUEUE_POSITION": (
        "Hello {farmer_name}, you are #{position} in the queue for {service_name} "
        "(token #{token_no}, village: {village}). Estimated date: {eta_date}."
    ),
    "REPLAN_APPLIED": (
        "Hello {farmer_name}, because of {reason}, your booking #{token_no} ({service_name}) "
        "has been rescheduled to {date} at {time}. Your queue place is unchanged."
    ),
    "AREA_DISPUTE": (
        "Booking #{token_no}: claimed area {claimed_acres} ac and measured area "
        "{measured_acres} ac differ by more than +/-{tolerance_pct}%. "
        "Bill held in draft for review."
    ),
    "EMPLOYEE_STATUS": (
        "Hello {employee_name}, account status update: {status_label}. "
        "Message from {actor_name}: {message}"
    ),
    "EMPLOYEE_LEAVE": (
        "Hello {employee_name}, your leave has been recorded from {start_text} to {end_text}. "
        "Reason ({actor_name}): {reason}"
    ),
}


def render(template_code: str, context: dict, lang: str = "hi") -> str:
    """Fill a template; raises VALIDATION_ERROR if the code is unknown or a placeholder is
    missing (never send half-rendered text to a farmer). ``lang="en"`` selects the English
    fallback; any other value uses Hindi (falling back to English if a Hindi variant is
    absent)."""
    source = TEMPLATES_EN if str(lang).lower().startswith("en") else TEMPLATES
    template = source.get(template_code) or TEMPLATES_EN.get(template_code)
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
