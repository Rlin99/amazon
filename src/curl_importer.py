"""从浏览器“复制为 cURL”的文本中提取会话请求头。"""

from __future__ import annotations

import shlex


class CurlImportError(ValueError):
    """可安全显示给用户的 cURL 导入错误。"""


def _header_values(arguments: list[str]) -> dict[str, str]:
    headers: dict[str, str] = {}
    index = 0
    while index < len(arguments):
        argument = arguments[index]
        value = None
        if argument in ("-H", "--header"):
            index += 1
            if index < len(arguments):
                value = arguments[index]
        elif argument.startswith("--header="):
            value = argument.split("=", 1)[1]
        elif argument.startswith("-H") and len(argument) > 2:
            value = argument[2:]
        if value and ":" in value:
            name, header_value = value.split(":", 1)
            headers[name.strip().lower()] = header_value.strip()
        index += 1
    return headers


def _cookie_value(arguments: list[str], headers: dict[str, str]) -> str:
    """兼容浏览器 cURL 的 -H Cookie 与 -b/--cookie 两种导出格式。"""
    if headers.get("cookie"):
        return headers["cookie"]
    index = 0
    while index < len(arguments):
        argument = arguments[index]
        value = None
        if argument in ("-b", "--cookie"):
            index += 1
            if index < len(arguments):
                value = arguments[index]
        elif argument.startswith("--cookie="):
            value = argument.split("=", 1)[1]
        elif argument.startswith("-b") and len(argument) > 2:
            value = argument[2:]
        if value:
            return value.strip()
        index += 1
    return ""


def extract_credentials(curl_text: str) -> tuple[str, str]:
    """返回 Cookie 和 anti-csrftoken-a2z，绝不记录原始 cURL 内容。"""
    if not curl_text.strip():
        raise CurlImportError("请先粘贴浏览器复制的 cURL 请求")
    try:
        arguments = shlex.split(curl_text, posix=True)
    except ValueError as exc:
        raise CurlImportError("cURL 格式无法解析，请重新从浏览器复制完整请求") from exc
    if not arguments or arguments[0] != "curl":
        raise CurlImportError("请粘贴以 curl 开头的完整请求")
    headers = _header_values(arguments)
    cookie = _cookie_value(arguments, headers)
    token = headers.get("anti-csrftoken-a2z", "")
    if not cookie:
        raise CurlImportError("cURL 中未找到 Cookie 请求头")
    if not token:
        raise CurlImportError("cURL 中未找到 anti-csrftoken-a2z 请求头")
    return cookie, token
