"""Rewrite IPB 4 post HTML so links, images and attachments work here."""

import ipaddress
import re
from datetime import UTC, datetime

from django.conf import settings

BASE_URL_TOKEN = "<___base_url___>"
FILESTORE_RE = re.compile(r"<fileStore\.[A-Za-z_]+>")
ATTACHMENT_LINK_RE = re.compile(
    r"(?:<___base_url___>|https?://[^\"'\s<>]*?)?/?applications/core/interface/file/"
    r"attachment\.php\?id=(\d+)[^\"'\s<>]*"
)
# IPS Pages template tags such as {block="welcome"} or {database="articles"}.
CMS_TAG_RE = re.compile(r"\{(?:block|database|pageblock)=[^}]*\}")
IMG_TAG_RE = re.compile(r"""<img\b(?:[^>"']|"[^"]*"|'[^']*')*>""", re.IGNORECASE)
DATA_SRC_RE = re.compile(r'\sdata-src="([^"]*)"', re.IGNORECASE)
SRC_RE = re.compile(r'(\ssrc=")([^"]*)(")', re.IGNORECASE)


def media_prefix():
    url = settings.MEDIA_URL
    if not url.startswith(("/", "http")):
        url = "/" + url
    return url.rstrip("/") + "/ipb/"


def site_prefix():
    """Path the forum is served under, e.g. "/forums/" or "/"."""
    return "/" + settings.URL_PREFIX


def _fix_lazy_image(match):
    """IPB 4.5+ lazy-loads images: the real URL is in data-src, src is a spacer."""
    tag = match.group(0)
    data_src = DATA_SRC_RE.search(tag)
    if not data_src:
        return tag
    real = data_src.group(1)
    tag = DATA_SRC_RE.sub("", tag)
    if SRC_RE.search(tag):
        return SRC_RE.sub(lambda m: f"{m.group(1)}{real}{m.group(3)}", tag, count=1)
    return tag.replace("<img", f'<img src="{real}"', 1)


def rewrite_html(html, old_urls=()):
    """Turn IPB placeholders and absolute links into links on the new site."""
    if not html:
        return ""
    prefix = site_prefix()
    html = ATTACHMENT_LINK_RE.sub(lambda m: f"{prefix}ipb/attachment/{m.group(1)}/", html)
    html = FILESTORE_RE.sub(media_prefix().rstrip("/"), html)
    # IPB's base URL was the forum's own address, so it maps to our prefix.
    html = html.replace(BASE_URL_TOKEN + "/", prefix).replace(BASE_URL_TOKEN, prefix)
    html = IMG_TAG_RE.sub(_fix_lazy_image, html)
    for old in _url_variants(old_urls):
        # Files in IPB's uploads folder now live in our media folder.
        html = html.replace(old + "/uploads/", media_prefix())
        html = html.replace(old + "/", prefix)
    return html


def _url_variants(old_urls):
    """Each old address with and without www, over http and https."""
    variants = []
    for old in old_urls:
        old = (old or "").rstrip("/")
        match = re.match(r"https?://(?:www\.)?(.+)", old, re.IGNORECASE)
        if not match:
            if old:
                variants.append(old)
            continue
        for scheme in ("https", "http"):
            for www in ("www.", ""):
                url = f"{scheme}://{www}{match.group(1)}"
                if url not in variants:
                    variants.append(url)
    return variants


def from_unix(value):
    if not value:
        return None
    try:
        return datetime.fromtimestamp(int(value), tz=UTC)
    except (ValueError, OverflowError, OSError):
        return None


def clean_ip(value):
    if not value:
        return None
    try:
        return str(ipaddress.ip_address(str(value).strip()))
    except ValueError:
        return None


def id_list(value):
    """Parse IPB's comma-separated id lists such as ',3,7,' into ints."""
    if not value:
        return []
    return [int(v) for v in str(value).split(",") if v.strip().lstrip("-").isdigit()]


def password_for(pass_hash, pass_salt):
    """Encode an IPB password hash for the hashers in apps.accounts.hashers."""
    pass_hash = (pass_hash or "").strip()
    if pass_hash.startswith("$2"):
        return f"ipb_bcrypt${pass_hash}"
    if re.fullmatch(r"[0-9a-f]{32}", pass_hash) and pass_salt:
        return f"ipb_md5${pass_salt}${pass_hash}"
    return "!"  # unusable: the member must reset their password


def birthday_from(row):
    """IPB's bday_day, bday_month and bday_year, with blanks and nonsense as None."""
    day, month, year = (int(row.get(k) or 0) for k in ("bday_day", "bday_month", "bday_year"))
    if not (1 <= month <= 12 and 1 <= day <= 31):
        return {"birthday_day": None, "birthday_month": None, "birthday_year": None}
    return {"birthday_day": day, "birthday_month": month, "birthday_year": year if 1900 <= year <= 2100 else None}


def ipb_datetime(value):
    """IPB calendar dates: 'YYYY-MM-DD HH:MM:SS' in UTC (or a datetime from MySQL)."""
    if not value:
        return None
    if isinstance(value, datetime):
        result = value
    else:
        text = str(value).strip()
        if text.startswith("0000"):
            return None
        try:
            result = datetime.fromisoformat(text.replace(" ", "T"))
        except ValueError:
            return None
    return result if result.tzinfo else result.replace(tzinfo=UTC)


def ipb_array(value):
    """A PHP array IPB stored as JSON (IPB 4) or with PHP's serialize() (older rows)."""
    if value is None or value == "":
        return {}
    if isinstance(value, bytes):
        value = value.decode("utf-8", "replace")
    try:
        import json

        return json.loads(value)
    except ValueError:
        pass
    try:
        result, _ = _php_value(value.encode("utf-8"), 0)
        return result
    except (ValueError, IndexError):
        return {}


def _php_value(data, i):
    """Parse one value of PHP serialize() output from bytes ``data`` at ``i``."""
    kind = data[i:i + 1]
    if kind == b"N":
        return None, i + 2
    end = data.index(b";", i) if kind in (b"i", b"d", b"b") else None
    if kind == b"i":
        return int(data[i + 2:end]), end + 1
    if kind == b"d":
        return float(data[i + 2:end]), end + 1
    if kind == b"b":
        return data[i + 2:end] == b"1", end + 1
    if kind == b"s":
        colon = data.index(b":", i + 2)
        length = int(data[i + 2:colon])
        start = colon + 2  # past :"
        return data[start:start + length].decode("utf-8", "replace"), start + length + 2
    if kind == b"a":
        colon = data.index(b":", i + 2)
        count = int(data[i + 2:colon])
        i = colon + 2  # past :{
        result = {}
        for _ in range(count):
            key, i = _php_value(data, i)
            result[key], i = _php_value(data, i)
        return result, i + 1  # past }
    raise ValueError(f"unsupported PHP value at {i}")
