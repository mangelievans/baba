import html
import http.client
import json
import logging
import os
import urllib.error
import urllib.request


logger = logging.getLogger(__name__)
RESEND_EMAILS_URL = "https://api.resend.com/emails"


def send_verification_otp(to_email, code):
    api_key = os.environ.get("MAIL_API_KEY", "").strip()
    if not api_key:
        print(
            "BabaFy verification code for {}: {}".format(to_email, code),
            flush=True
        )
        return True

    mail_from = os.environ.get("MAIL_FROM", "").strip()
    if not mail_from:
        logger.error("MAIL_FROM must be configured when MAIL_API_KEY is set.")
        return False

    escaped_code = html.escape(str(code))
    payload = {
        "from": mail_from,
        "to": [to_email],
        "subject": "Your BabaFy verification code",
        "text": "Your BabaFy verification code is {}.".format(code),
        "html": (
            "<p>Your BabaFy verification code is "
            "<strong>{}</strong>.</p>".format(escaped_code)
        )
    }
    request = urllib.request.Request(
        RESEND_EMAILS_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": "Bearer {}".format(api_key),
            "Content-Type": "application/json"
        },
        method="POST"
    )

    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            if not 200 <= response.status < 300:
                logger.error(
                    "Email API returned an unexpected HTTP status: %s",
                    response.status
                )
                return False
    except urllib.error.HTTPError as error:
        logger.error("Email API rejected OTP delivery (HTTP %s).", error.code)
        return False
    except (
        urllib.error.URLError,
        http.client.HTTPException,
        TimeoutError,
        OSError
    ) as error:
        logger.warning("Could not reach the email API: %s", error)
        return False

    return True
