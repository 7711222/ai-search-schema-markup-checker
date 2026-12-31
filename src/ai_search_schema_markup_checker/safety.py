"""Guards against hostile input: web pages, fact files, page lists and drafts written by someone else."""

from __future__ import annotations

import html
import ipaddress
import re
import socket
from urllib.parse import urlsplit

import yaml

# Control characters can clear a terminal or change what it shows. The rest reverse the order text is shown in.
CONTROL = re.compile("[\x00-\x08\x0b-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]")
TAG = re.compile(r"<(?=[a-zA-Z/!?])")
SAFE_TAG = re.compile(
    r"</?(?:h[1-6]|p|br|hr|ul|ol|li|dl|dt|dd|strong|em|b|i|span|div|section|address|blockquote|table|thead|tbody|tr|th|td)\s*/?>"
    r"""|</a>|<a href="(?:https?://|mailto:|tel:|/|\#)[^"<>]*">|<!--(?!-?>)[^<>]*-->""", re.I)
SCRIPT_LINK = re.compile(r"(?:javascript|vbscript)\s*:|data:\s*\w+/", re.I)


def plain(text: str) -> str:
    """Text from a page or file, safe to print."""
    return CONTROL.sub("", text)


def unsafe_fact(value) -> str:
    """Why a value can't be a fact, or "". Facts are plain text, so any HTML tag is refused."""
    if isinstance(value, dict):
        value = [*value.keys(), *value.values()]
    if isinstance(value, list):
        return next(filter(None, map(unsafe_fact, value)), "")
    text = str(value)
    if TAG.search(html.unescape(text)) or CONTROL.search(text) or _script_link(text):
        return f'"{plain(text)[:60]}" holds code, not plain text. Write the fact without HTML tags or script links.'
    return ""


def unsafe_copy(text: str) -> list[str]:
    """What in the visible text could run code or load something when pasted into a page. Simple formatting is fine."""
    found = [text[m.start():].split(">", 1)[0][:60] + ">" for m in TAG.finditer(text) if not SAFE_TAG.match(text, m.start())]
    if _script_link(text):
        found.append("a script link")
    return list(dict.fromkeys(found))


def _script_link(text: str) -> bool:
    return bool(SCRIPT_LINK.search(re.sub(r"[\x00-\x1f]", "", html.unescape(text))))


class _NoAliases:
    """A few lines of YAML that point at each other can unfold into billions of values."""

    def compose_node(self, parent, index):
        if self.check_event(yaml.events.AliasEvent):
            raise yaml.composer.ComposerError(None, None, "shortcuts (& and *) aren't allowed here, write the value out",
                                              self.peek_event().start_mark)
        return super().compose_node(parent, index)


class SafeLoader(_NoAliases, yaml.SafeLoader):
    pass


_NUMBER = re.compile(r"0[xX][0-9a-fA-F]*|[0-9]+")


def _numeric_ipv4(host: str) -> ipaddress.IPv4Address | None:
    """An IPv4 address written as plain numbers: 2130706433, 0x7f000001, 0177.0.0.1 or 127.1.

    Mac and Linux open these as addresses and Windows may not, so the answer must not depend on the computer.
    """
    parts = host.split(".")
    if len(parts) > 1 and parts[-1] == "":
        parts.pop()  # one dot at the end is allowed
    if not 1 <= len(parts) <= 4 or not all(_NUMBER.fullmatch(part) for part in parts):
        return None
    try:
        numbers = [int(part[2:] or "0", 16) if part[:2].lower() == "0x"
                   else int(part, 8) if len(part) > 1 and part[0] == "0" else int(part) for part in parts]
    except ValueError:  # 08 and 09 are not octal numbers
        return None
    *first, last = numbers
    if any(number > 255 for number in first) or last >= 256 ** (4 - len(first)):
        return None
    return ipaddress.IPv4Address(last + sum(number << (8 * (3 - place)) for place, number in enumerate(first)))


def private_address(url: str) -> bool:
    """The address is this computer or its own network, not the public web."""
    parts = urlsplit(url)
    literal = _numeric_ipv4(parts.hostname or "")
    if literal is not None and (not literal.is_global or literal.is_multicast):
        return True
    try:
        found = socket.getaddrinfo(parts.hostname, parts.port or 80, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError):
        return False  # it has no address, so the request fails by itself
    for item in found:
        ip = ipaddress.ip_address(item[4][0].split("%")[0])
        ip = getattr(ip, "ipv4_mapped", None) or ip
        if not ip.is_global or ip.is_multicast:
            return True
    return False
