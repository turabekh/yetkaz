import logging

import httpx

from app.core.voice.stt import SttRejected, SttUnavailable

log = logging.getLogger("app.stt")


def raise_for_status(provider: str, response: httpx.Response) -> None:
    status = response.status_code
    if status < 400:
        return
    log.warning("stt provider refused", extra={"provider": provider, "status": status})
    if status == 429 or status >= 500:
        raise SttUnavailable(message=f"{provider} returned {status}.")
    raise SttRejected(message=f"{provider} returned {status}.")


async def post(
    provider: str,
    client: httpx.AsyncClient,
    url: str,
    headers: dict[str, str],
    data: dict[str, str | list[str]],
    files: dict[str, tuple[str, bytes, str]],
) -> dict:
    try:
        response = await client.post(url, headers=headers, data=data, files=files)
    except httpx.TimeoutException:
        log.warning("stt provider timed out", extra={"provider": provider})
        raise SttUnavailable(message=f"{provider} timed out.") from None
    except httpx.HTTPError:
        log.warning("stt provider unreachable", extra={"provider": provider})
        raise SttUnavailable(message=f"{provider} could not be reached.") from None
    raise_for_status(provider, response)
    try:
        body = response.json()
    except ValueError:
        raise SttUnavailable(message=f"{provider} returned an unreadable response.") from None
    if not isinstance(body, dict):
        raise SttUnavailable(message=f"{provider} returned an unreadable response.")
    return body
