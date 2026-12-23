"""Subprocess output decoding, ANSI/control sanitization, and noisy-log filtering.

Solves two concrete Windows CLI logging issues:
1. Suppresses benign `"unknown command"` messages emitted by fastboot `getvar` probes
   on devices that do not implement optional variables, while preserving all real errors.
2. Safely decodes raw subprocess byte streams with line-buffered UTF-8 decoding
   (preventing split multibyte characters and Windows code-page mojibake such as `欽`),
   strips ANSI escape sequences and spinner control artifacts, and drops empty or
   garbage-only lines.
"""

from __future__ import annotations

import locale
import os
import re
from typing import List, Optional


# Matches CSI, OSC, and 2-byte ANSI escape sequences
ANSI_ESCAPE_RE = re.compile(
    r"\x1b(?:"
    r"\[[0-?]*[ -/]*[@-~]"       # CSI sequences (colors, cursor movement, erase line)
    r"|\][^\x07\x1b]*(?:\x07|\x1b\\)"  # OSC sequences
    r"|[@-Z\\-_]"                # 2-byte ESC sequences
    r")"
)

# Non-printable control characters except horizontal tab (\x09)
CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]")

# Benign fastboot probe error pattern ("unknown command")
UNKNOWN_COMMAND_RE = re.compile(r"\bunknown\s+command\b", re.IGNORECASE)

# Spinner / box-drawing / replacement-only line detector
SPINNER_OR_GARBAGE_CHARS = frozenset(
    "\ufffd"
    " \t"
    "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"
    "─│┌┐└┘├┤┬┴┼═║╔╗╚╝╠╣╦╩╬"
    "▀▄█▌▐░▒▓■□▪▫"
    "•·…⋯⋮."
)


def _is_cjk_char(ch: str) -> bool:
    code = ord(ch)
    return (
        0x3400 <= code <= 0x4DBF
        or 0x4E00 <= code <= 0x9FFF
        or 0xF900 <= code <= 0xFAFF
        or 0x3000 <= code <= 0x303F
        or 0xFF00 <= code <= 0xFFEF
    )


def is_garbage_only_line(text: str) -> bool:
    """Return True if text consists exclusively of replacement/spinner/mojibake junk."""
    if not text:
        return True

    # Lines containing only replacement chars, box-drawing/spinner frames, or whitespace
    if all(ch in SPINNER_OR_GARBAGE_CHARS for ch in text):
        return True

    # Drop isolated stray mojibake fragments (e.g., lone CJK char like `欽` from broken
    # UTF-8/CP936 decoding of spinner or binary bytes) that contain no Latin/ASCII chars.
    non_space = [ch for ch in text if not ch.isspace()]
    if not non_space:
        return True
    if len(non_space) <= 3 and all(
        ch == "\ufffd" or _is_cjk_char(ch) or ch in SPINNER_OR_GARBAGE_CHARS
        for ch in non_space
    ):
        return True

    # If more than half of a short line is U+FFFD replacement chars, drop it as binary noise
    repl_count = sum(1 for ch in non_space if ch == "\ufffd")
    if repl_count > 0 and (repl_count == len(non_space) or repl_count / len(non_space) >= 0.5):
        return True

    return False


def should_suppress_log_line(line: str) -> bool:
    """Return True for benign `"unknown command"` lines that should be suppressed.

    Real errors (flashing failures, I/O errors, missing files, invalid sizes,
    permission errors, timeouts, missing partitions, etc.) are NEVER suppressed.
    """
    if not line:
        return True
    return bool(UNKNOWN_COMMAND_RE.search(line))


def sanitize_log_line(raw: str) -> Optional[str]:
    """Strip carriage-return overwrites, ANSI escapes, control bytes, and garbage-only lines."""
    if not raw:
        return None

    # Handle carriage-return progress overwrites (e.g. "10%\r20%\r30%") by taking the final segment
    if "\r" in raw:
        segments = [seg for seg in raw.split("\r") if seg.strip()]
        if not segments:
            return None
        text = segments[-1]
    else:
        text = raw

    text = ANSI_ESCAPE_RE.sub("", text)
    text = CONTROL_CHARS_RE.sub("", text)
    text = text.strip()

    if not text or is_garbage_only_line(text):
        return None
    return text


def process_log_line(raw: str) -> Optional[str]:
    """Sanitize a log line and drop it if empty, garbage-only, or benign `unknown command`."""
    cleaned = sanitize_log_line(raw)
    if cleaned is None:
        return None
    if should_suppress_log_line(cleaned):
        return None
    return cleaned


def decode_subprocess_bytes(data: bytes) -> str:
    """Decode raw subprocess bytes cleanly, preferring UTF-8 with graceful Windows fallback."""
    if not data:
        return ""
    if data.startswith(b"\xff\xfe"):
        return data[2:].decode("utf-16-le", errors="replace")
    if data.startswith(b"\xfe\xff"):
        return data[2:].decode("utf-16-be", errors="replace")

    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        pass

    # On Windows, native system tools (e.g. pnputil, cmd) may emit OEM/ANSI code page bytes.
    if os.name == "nt":
        for enc in (locale.getpreferredencoding(False), "cp1252"):
            if not enc or enc.lower().replace("-", "") == "utf8":
                continue
            try:
                decoded = data.decode(enc)
                if not any(ord(c) < 32 and c not in ("\t", "\r", "\n") for c in decoded):
                    return decoded
            except (UnicodeDecodeError, LookupError):
                continue

    return data.decode("utf-8", errors="replace")


class IncrementalLineDecoder:
    """Chunk-safe binary stream decoder yielding sanitized, filtered log lines.

    Buffers raw bytes until line boundaries (`\\n` or `\\r`) so multi-byte UTF-8 sequences
    split across arbitrary OS pipe / QProcess reads are never corrupted into mojibake.
    """

    def __init__(self, filter_unknown_command: bool = True) -> None:
        self._buf = bytearray()
        self._filter_unknown = filter_unknown_command
        self._last_was_cr = False

    def feed(self, chunk: bytes) -> List[str]:
        """Feed raw stdout/stderr bytes and return complete cleaned log lines."""
        if not chunk:
            return []

        lines: List[str] = []
        i = 0
        n = len(chunk)

        # Skip leading \n if the previous chunk ended with \r
        if self._last_was_cr and chunk[0] == 0x0A:
            i = 1
        self._last_was_cr = False

        while i < n:
            b = chunk[i]
            if b == 0x0A or b == 0x0D:  # \n or \r
                if self._buf:
                    raw_line = bytes(self._buf)
                    self._buf.clear()
                    self._append_decoded_line(raw_line, lines)
                if b == 0x0D:
                    if i + 1 < n and chunk[i + 1] == 0x0A:
                        i += 2
                        continue
                    if i + 1 == n:
                        self._last_was_cr = True
                i += 1
            else:
                self._buf.append(b)
                i += 1

        return lines

    def flush(self) -> List[str]:
        """Flush any trailing unterminated line at stream EOF."""
        self._last_was_cr = False
        if not self._buf:
            return []
        raw_line = bytes(self._buf)
        self._buf.clear()
        lines: List[str] = []
        self._append_decoded_line(raw_line, lines)
        return lines

    def _append_decoded_line(self, raw_line: bytes, out: List[str]) -> None:
        decoded = decode_subprocess_bytes(raw_line)
        cleaned = (
            process_log_line(decoded)
            if self._filter_unknown
            else sanitize_log_line(decoded)
        )
        if cleaned is not None:
            out.append(cleaned)
