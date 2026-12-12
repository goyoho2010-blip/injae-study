"""브랜드 로고 — 횡성인재육성관(좌) · 대성학력개발연구소(우/하단).

로고는 `assets/`에 PNG로 함께 커밋해 두고, 화면에는 base64 data URI로 넣는다.
(Streamlit Cloud는 저장소 파일을 그대로 쓰므로 `static` 폴더 설정이 필요 없다.)
"""

from __future__ import annotations

import base64
import functools
from pathlib import Path

ASSETS = Path(__file__).parent / "assets"
HWANGSEONG = "hwangseong-logo.png"
DAESUNG = "daesung-logo.png"
APP_TITLE = "9 to 10"


@functools.lru_cache(maxsize=8)
def data_uri(name: str) -> str:
    """assets/파일 → data:image/png;base64,… (없으면 빈 문자열)."""
    path = ASSETS / name
    try:
        raw = path.read_bytes()
    except OSError:
        return ""
    return "data:image/png;base64," + base64.b64encode(raw).decode("ascii")


def img(name: str, cls: str = "", alt: str = "", height: int | None = None) -> str:
    uri = data_uri(name)
    if not uri:
        return ""
    size = f" style='height:{int(height)}px'" if height else ""
    return (f"<img class='{cls}' src='{uri}' alt='{alt}'{size}>")


def hwangseong(cls: str = "logo-hwang", height: int | None = None) -> str:
    return img(HWANGSEONG, cls, "횡성인재육성관", height)


def daesung(cls: str = "logo-daesung", height: int | None = None) -> str:
    return img(DAESUNG, cls, "대성학력개발연구소", height)


def brand_bar_html(right: str = "") -> str:
    """앱 머리 — 좌측 횡성인재육성관 로고, 우측 대성학력개발연구소 로고."""
    return (f"<div class='brand-bar'><div class='brand-left'>{hwangseong()}"
            f"<span class='brand-app'>{APP_TITLE}</span></div>"
            f"<div class='brand-right'>{right}{daesung()}</div></div>")
