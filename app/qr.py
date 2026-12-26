"""二维码生成（离线）：把文本编码为 SVG data URI。

使用 vendored 的 ``qrcode``（BSD-2-Clause，见 ``app/vendor/qrcode/LICENSE``），
只依赖其核心矩阵编码；SVG 由本模块直接拼装，避免引入 PIL / lxml 等第三方依赖。
"""

from __future__ import annotations

import base64
import sys
from pathlib import Path

_VENDOR = Path(__file__).resolve().parent / "vendor"
if str(_VENDOR) not in sys.path:
    sys.path.insert(0, str(_VENDOR))

import qrcode  # noqa: E402  (vendored)


def svg(text: str, *, box: int = 8, border: int = 2, dark: str = "#10211b", light: str = "#ffffff") -> str:
    """返回整张二维码 SVG 字符串；text 为空时抛 ValueError。"""
    payload = str(text or "").strip()
    if not payload:
        raise ValueError("二维码内容不能为空")
    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=box, border=border)
    qr.add_data(payload)
    qr.make(fit=True)
    matrix = qr.get_matrix()
    n = len(matrix)
    size = n * box
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {size} {size}" '
        f'width="{size}" height="{size}" role="img" aria-label="二维码">',
        f'<rect width="{size}" height="{size}" fill="{light}"/>',
        f'<path fill="{dark}" d="',
    ]
    for y, row in enumerate(matrix):
        x = 0
        while x < n:
            if row[x]:
                start = x
                while x < n and row[x]:
                    x += 1
                w = x - start
                parts.append(f"M{start * box} {y * box}h{w * box}v{box}h{-w * box}z")
            else:
                x += 1
    parts.append('"/></svg>')
    return "".join(parts)


def svg_data_uri(text: str, **kwargs) -> str:
    """返回 ``data:image/svg+xml;base64,...``，可直接放进 <img src>。"""
    raw = svg(text, **kwargs).encode("utf-8")
    return "data:image/svg+xml;base64," + base64.b64encode(raw).decode("ascii")


__all__ = ["svg", "svg_data_uri"]
