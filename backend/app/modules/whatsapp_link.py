"""Talking to the WhatsApp Business Platform (Cloud API). No salon rules here."""
import httpx

from app.config import settings

RETRY = {1, 2, 4, 80007, 130429, 131000, 131016, 131056, 131057, 133004}  # busy or temporary, by Meta's error list
REASONS = {
    190: "WhatsApp refused the access token. Paste a new permanent token under Settings, WhatsApp",
    10: "The access token may not send for this number. Check its permissions",
    200: "The access token may not send for this number. Check its permissions",
    100: "WhatsApp did not accept the request. Check the phone number ID and account ID",
    131026: "This number cannot receive the message. It may not use WhatsApp",
    131030: "Test numbers can only write to numbers added in the Meta app",
    131031: "Meta has locked this WhatsApp account",
    131042: "Meta needs a payment method on this WhatsApp account",
    131047: "More than 24 hours since the customer last wrote. Only approved messages can be sent",
    131049: "WhatsApp held this message back to limit how much the customer receives",
    131050: "The customer blocked these messages in WhatsApp",
    132000: "The message template does not match. Create the templates again",
    132001: "The message template is not approved yet, or was not created in this language",
    132015: "Meta paused this template because of low quality",
    132016: "Meta switched this template off because of low quality",
    133005: "The two-step PIN is not correct",
    133010: "This phone number is not registered yet. Use Register this number under Settings, WhatsApp",
}


class WhatsAppError(Exception):
    def __init__(self, message: str, retry: bool = False, code: int | None = None):
        super().__init__(message)
        self.retry, self.code = retry, code


def explain(code: int | None) -> str:
    return REASONS.get(code or 0, f"WhatsApp reported a problem (code {code})" if code else "WhatsApp reported a problem")


def call(token: str, method: str, path: str, **options) -> dict:
    """One API call. The token travels in a header and never appears in an error."""
    try:
        reply = httpx.request(method, f"{settings.whatsapp_api.rstrip('/')}/{path.lstrip('/')}", timeout=20,
                              headers={"Authorization": f"Bearer {token}"}, **options)
    except (httpx.ConnectError, httpx.ConnectTimeout) as error:
        raise WhatsAppError("Could not connect to WhatsApp", retry=True) from error
    except httpx.HTTPError as error:  # it may have arrived, so do not send it twice
        raise WhatsAppError("WhatsApp did not answer in time. The message may have been sent") from error
    try:
        data = reply.json()
    except ValueError:
        data = {}
    if reply.is_success and isinstance(data, dict):
        return data
    problem = data.get("error") if isinstance(data, dict) else None
    code = problem.get("code") if isinstance(problem, dict) else None
    code = code if isinstance(code, int) else None
    raise WhatsAppError(explain(code), retry=reply.status_code == 429 or reply.status_code >= 500 or code in RETRY, code=code)


def media(token: str, media_id: str, limit: int = 20_000_000) -> tuple[bytes, str]:
    """A picture, voice note or document a customer sent. WhatsApp keeps these for a limited time."""
    info = call(token, "GET", media_id)
    url, kind = str(info.get("url", "")), str(info.get("mime_type", ""))
    if not url.startswith("https://") and not settings.whatsapp_api.startswith("http://127.0.0.1"):
        raise WhatsAppError("WhatsApp did not return this file")
    try:
        with httpx.stream("GET", url, headers={"Authorization": f"Bearer {token}"}, timeout=30) as reply:
            if not reply.is_success:
                raise WhatsAppError("This file is no longer available on WhatsApp")
            data = bytearray()
            for part in reply.iter_bytes():
                data += part
                if len(data) > limit:
                    raise WhatsAppError("This file is too large to open here")
    except httpx.HTTPError as error:
        raise WhatsAppError("Could not download this file from WhatsApp") from error
    return bytes(data), kind
