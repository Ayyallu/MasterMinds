"""Reading uploaded files (Word, Excel, PDF) without stopping the server.

A small file can unpack to very much. Each reader limits what it unpacks; here
at most two files are read at once in a process, in threads of their own, so
that several uploads neither add up nor hold up other work in threads.
"""
from __future__ import annotations

import asyncio
import zipfile
from concurrent.futures import ThreadPoolExecutor
from typing import Callable, TypeVar

T = TypeVar("T")
_readers = ThreadPoolExecutor(max_workers=2, thread_name_prefix="file-reader")

# An XML tree takes about 17 times its size in memory.
MAX_XML = 10 * 1024 * 1024


async def read_upload(fn: Callable[..., T], *args) -> T:
    return await asyncio.get_running_loop().run_in_executor(_readers, fn, *args)


def xml_size(z: zipfile.ZipFile) -> int:
    """Unpacked size of everything in an Office file but its pictures. zipfile
    never unpacks more of an entry than the size stated here."""
    return sum(i.file_size for i in z.infolist() if i.filename.lower().endswith((".xml", ".rels", ".vml")))
