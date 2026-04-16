"""Telegram notifier with retries and webhook fallback."""

from __future__ import annotations

import asyncio

import aiohttp
from tenacity import (
    AsyncRetrying,
    RetryError,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from src.logging_setup import get_logger
from src.signals import Signal

logger = get_logger(__name__)


class TelegramNotifier:
    def __init__(
        self,
        token: str,
        chat_id: str,
        webhook_url: str = "",
        retries: int = 3,
        timeout: float = 10.0,
    ):
        self.token = token
        self.chat_id = chat_id
        self.webhook_url = webhook_url
        self.retries = max(1, retries)
        self.timeout = timeout

    def _format(self, s: Signal) -> str:
        emoji = "🟢" if s.side == "long" else "🔴"
        sl_pct = abs((s.sl / s.entry - 1) * 100) if s.entry else 0
        tp1_pct = abs((s.tp1 / s.entry - 1) * 100) if s.entry else 0
        return (
            f"{emoji} {s.symbol} {s.side.upper()} @ {s.entry:,.6g}\n"
            f"SL {s.sl:,.6g} ({sl_pct:.2f}%) | TP1 {s.tp1:,.6g} ({tp1_pct:.2f}%)\n"
            f"Size {s.size} | Lev {s.leverage}x | Conf {s.confidence*100:.0f}%\n"
            f"Reason: {s.reason}"
        )

    async def _post(self, session: aiohttp.ClientSession, url: str, payload: dict) -> None:
        async with session.post(url, json=payload) as resp:
            if resp.status >= 400:
                body = await resp.text()
                raise aiohttp.ClientResponseError(
                    resp.request_info, resp.history, status=resp.status, message=body
                )

    async def send(self, signal: Signal) -> bool:
        if not self.token or not self.chat_id:
            logger.info("telegram_disabled_no_credentials")
            return await self._send_webhook(signal)

        text = self._format(signal)
        url = f"https://api.telegram.org/bot{self.token}/sendMessage"
        timeout = aiohttp.ClientTimeout(total=self.timeout)

        try:
            async with aiohttp.ClientSession(timeout=timeout) as session:
                async for attempt in AsyncRetrying(
                    stop=stop_after_attempt(self.retries),
                    wait=wait_exponential(min=1, max=8),
                    retry=retry_if_exception_type((aiohttp.ClientError, asyncio.TimeoutError)),
                    reraise=True,
                ):
                    with attempt:
                        await self._post(session, url, {"chat_id": self.chat_id, "text": text})
                logger.info("telegram_sent", symbol=signal.symbol, side=signal.side)
                ok = True
        except (TimeoutError, RetryError, aiohttp.ClientError) as e:
            logger.error("telegram_send_failed", error=str(e))
            ok = False

        # Fire webhook in addition (best effort).
        await self._send_webhook(signal)
        return ok

    async def _send_webhook(self, signal: Signal) -> bool:
        if not self.webhook_url:
            return False
        timeout = aiohttp.ClientTimeout(total=self.timeout)
        try:
            async with (
                aiohttp.ClientSession(timeout=timeout) as session,
                session.post(self.webhook_url, json=signal.to_dict()) as resp,
            ):
                if resp.status >= 400:
                    logger.warning("webhook_http_error", status=resp.status)
                    return False
            return True
        except (TimeoutError, aiohttp.ClientError) as e:
            logger.warning("webhook_failed", error=str(e))
            return False
