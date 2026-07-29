"""管理 Amazon 会话凭证；凭证只存在于内存。"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class SessionCredentials:
    cookie: str
    anti_csrf_token: str

    def headers(self) -> dict[str, str]:
        return {
            "Cookie": self.cookie,
            "anti-csrftoken-a2z": self.anti_csrf_token,
        }

    def clear(self) -> None:
        self.cookie = ""
        self.anti_csrf_token = ""

    @property
    def is_complete(self) -> bool:
        return bool(self.cookie.strip() and self.anti_csrf_token.strip())


class SessionService:
    """应用层会话状态，不把任何凭证写入磁盘。"""

    def __init__(self) -> None:
        self._credentials: SessionCredentials | None = None

    @property
    def credentials(self) -> SessionCredentials | None:
        return self._credentials

    def set_credentials(self, cookie: str, anti_csrf_token: str) -> bool:
        self.clear()
        credentials = SessionCredentials(cookie.strip(), anti_csrf_token.strip())
        if not credentials.is_complete:
            return False
        self._credentials = credentials
        return True

    def clear(self) -> None:
        if self._credentials is not None:
            self._credentials.clear()
        self._credentials = None
