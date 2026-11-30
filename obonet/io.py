from __future__ import annotations

import importlib
import io
import logging
import mimetypes
import os
import re
from collections.abc import Callable
from typing import TextIO
from urllib.request import Request, urlopen

PathType = str | os.PathLike[str] | TextIO

# The GO CDN rejects the default Python urllib user agent with a 403.
# Send a custom user agent to avoid being blocked.
# https://github.com/dhimmel/obonet/issues/34
USER_AGENT = "Mozilla/5.0 (compatible; obonet)"

logger = logging.getLogger(__name__)


def open_read_file(path: PathType, encoding: str | None = None) -> TextIO:
    """
    Return a file object from the path.
    Automatically detects and supports URLs and compression.
    If `path` is pathlike, it's converted to a string.
    If `path` is neither a string nor pathlike, it's passed through without modification.
    Use `encoding` to set the text character set encoding,
    or `encoding=None` to use the platform-dependent default locale encoding.
    """
    # Convert pathlike objects to string paths
    if isinstance(path, os.PathLike):
        path = os.fspath(path)

    if not isinstance(path, str):
        # Passthrough open file buffers without modification
        return path

    # Get opener based on file extension
    opener = get_opener(path)

    # Read from URL
    if re.match("^(http|ftp)s?://", path):
        request = Request(path, headers={"User-Agent": USER_AGENT})
        with urlopen(request) as response:
            content = response.read()
        if opener is open:
            if not encoding:
                encoding = response.headers.get_content_charset(failobj="utf-8")
            logger.info("Will decode content from %s using %s charset.", path, encoding)
            text = content.decode(encoding)
            return io.StringIO(text)
        compressed_bytes = io.BytesIO(content)
        return opener(compressed_bytes, "rt", encoding=encoding)

    # Read from file
    return opener(path, "rt", encoding=encoding)


compression_to_module = {
    "gzip": "gzip",
    "bzip2": "bz2",
    "xz": "lzma",
}


def get_opener(filename: str) -> Callable[..., TextIO]:
    """
    Automatically detect compression and return the file opening function.
    """
    _type, compression = mimetypes.guess_type(filename)
    if compression is None:
        opener = open
    else:
        module = compression_to_module[compression]
        opener = importlib.import_module(module).open
    return opener
