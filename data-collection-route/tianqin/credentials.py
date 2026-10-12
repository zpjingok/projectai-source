"""Safe local credential loading for the Tianqin index pipeline."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Callable, Mapping


DEFAULT_CREDENTIALS_PATH = Path(__file__).resolve().parent / "新建文本文档.txt"


class CredentialError(RuntimeError):
    """Credential failure whose message never includes credential content."""


def _decode_credentials(raw: bytes) -> str:
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16", errors="strict")
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw.decode("utf-8-sig", errors="strict")
    try:
        return raw.decode("utf-8", errors="strict")
    except UnicodeDecodeError:
        return raw.decode("gb18030", errors="strict")


def load_credentials_file(path: Path) -> tuple[str, str]:
    """Read exactly two credential lines; never expose data in errors."""
    try:
        content = _decode_credentials(Path(path).read_bytes())
    except (OSError, UnicodeError, LookupError):
        raise CredentialError("天勤凭据文件无法读取或编码无效") from None

    content = content.replace("\r\n", "\n")
    if "\r" in content:
        raise CredentialError("天勤凭据文件格式无效：请使用两行文本")
    if content.endswith("\n"):
        content = content[:-1]
    lines = content.split("\n")
    if len(lines) != 2:
        raise CredentialError("天勤凭据文件格式无效：必须恰好包含账号和密码两行")
    username, password = lines[0].strip(), lines[1]
    if not username or not password:
        raise CredentialError("天勤凭据文件格式无效：账号或密码为空")
    return username, password


def resolve_credentials(
    *,
    credentials_file: Path | None = None,
    login_dialog: bool = False,
    env: Mapping[str, str] | None = None,
    default_file: Path = DEFAULT_CREDENTIALS_PATH,
    dialog_provider: Callable[[str, str], tuple[str, str]] | None = None,
) -> tuple[str, str]:
    """Resolve in order: explicit file, complete env, default file, dialog."""
    values = os.environ if env is None else env
    if credentials_file is not None:
        return load_credentials_file(Path(credentials_file))

    username = values.get("TQ_AUTH_USERNAME", "").strip()
    password = values.get("TQ_AUTH_PASSWORD", "")
    if username and password:
        return username, password

    if Path(default_file).is_file():
        return load_credentials_file(Path(default_file))

    if login_dialog:
        if dialog_provider is None:
            raise CredentialError("天勤登录窗口不可用")
        try:
            dialog_username, dialog_password = dialog_provider(username, password)
        except CredentialError:
            raise
        except Exception as exc:
            raise CredentialError(f"天勤登录窗口不可用：{type(exc).__name__}") from None
        dialog_username = dialog_username.strip()
        if not dialog_username or not dialog_password:
            raise CredentialError("天勤登录窗口未提供完整账号和密码")
        return dialog_username, dialog_password

    raise CredentialError("天勤凭据缺失：请配置凭据文件、完整环境变量或使用 --login-dialog")
