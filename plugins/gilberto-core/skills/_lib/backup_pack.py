"""Deterministic, content-addressed packs for version 2 backup manifests."""
import hashlib
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from itertools import groupby
from threading import Lock

from .result import MechanicError

VERSION = 2
PACK_LIMIT = 8 * 1024 * 1024
HEADER_SIZE = hashlib.sha256().digest_size



def _header(members):
    layout = hashlib.sha256(b"gilberto-backup-pack-v2\0")
    for digest, size in members:
        layout.update(bytes.fromhex(digest))
        layout.update(str(size).encode("ascii") + b"\0")
    return layout.digest()


def stored_size(members):
    return HEADER_SIZE + sum(size for _, size in members)


def payloads(entries, read_file, digest_of):
    # Five hash bits give small, stable groups even as the vault grows.
    unique = {entry["sha256"]: entry for entry in entries if entry["size"] <= PACK_LIMIT}
    for _, group in groupby(sorted(unique), key=lambda digest: int(digest[:2], 16) >> 3):
        payload = bytearray()
        members = []
        for digest in group:
            entry = unique[digest]
            size = entry["size"]
            if members and len(payload) + size > PACK_LIMIT:
                yield _header(members) + payload, members
                payload, members = bytearray(), []
            data = read_file(entry["path"])
            if len(data) != size or digest_of(data) != digest:
                raise MechanicError("BACKUP_SOURCE_CHANGED", reason="file changed during packing")
            payload.extend(data)
            members.append([digest, size])
        if members:
            yield _header(members) + payload, members


def validate(packs, chunks, expected, name, is_digest):
    def invalid():
        raise MechanicError("INVALID_SNAPSHOT", snapshot=name, reason="invalid pack inventory")

    if not isinstance(packs, dict) or not isinstance(chunks, dict):
        invalid()
    remaining = expected.copy()
    for digest, members in packs.items():
        if not is_digest(digest) or not isinstance(members, list) or not members:
            invalid()
        total = 0
        for member in members:
            if not isinstance(member, list) or len(member) != 2:
                invalid()
            logical, size = member
            if not isinstance(logical, str) or type(size) is not int or remaining.pop(logical, None) != size:
                invalid()
            total += size
        if len(members) > 1 and total > PACK_LIMIT:
            invalid()
    chunk_sizes = {}
    for digest, segments in chunks.items():
        size = remaining.pop(digest, None)
        if size is None or size <= PACK_LIMIT or not isinstance(segments, list) or not segments:
            invalid()
        if len(segments) != (size + PACK_LIMIT - 1) // PACK_LIMIT:
            invalid()
        for index, segment in enumerate(segments):
            if not isinstance(segment, list) or len(segment) != 2:
                invalid()
            address, length = segment
            if not isinstance(address, str) or not is_digest(address) or address in packs:
                invalid()
            if type(length) is not int or length != min(PACK_LIMIT, size - index * PACK_LIMIT):
                invalid()
            if chunk_sizes.setdefault(address, length) != length:
                invalid()
    if remaining:
        invalid()


def members_of(data, members, digest_of):
    data = memoryview(data)
    if len(data) != stored_size(members) or data[:HEADER_SIZE] != _header(members):
        raise MechanicError("HASH_MISMATCH", reason="pack layout differs from manifest")
    offset = HEADER_SIZE
    for digest, size in members:
        member = data[offset:offset + size]
        if digest_of(member) != digest:
            raise MechanicError("HASH_MISMATCH", sha256=digest, reason="pack member differs from manifest")
        yield digest, member
        offset += size



def segments(entries, open_file, digest_of, chunks):
    unique = {entry["sha256"]: entry for entry in entries if entry["size"] > PACK_LIMIT}
    for digest, entry in unique.items():
        parts = chunks.setdefault(digest, [])
        whole = hashlib.sha256()
        remaining = entry["size"]
        with open_file(entry["path"]) as file:
            while remaining:
                data = file.read(min(remaining, PACK_LIMIT))
                if not data:
                    raise MechanicError("BACKUP_SOURCE_CHANGED", reason="file shortened during packing")
                address = digest_of(data)
                parts.append([address, len(data)])
                whole.update(data)
                remaining -= len(data)
                yield address, data
            if file.read(1) or whole.hexdigest() != digest:
                raise MechanicError("BACKUP_SOURCE_CHANGED", reason="file changed during packing")


def transfer(function, jobs, workers):
    """Process an ordered stream of jobs, bounding buffered payloads and active requests."""
    if workers == 1:
        yield from map(function, jobs)
        return
    pending = deque()
    guard = Lock()
    failure = []

    def perform(job):
        with guard:
            if failure:
                raise failure[0]
        try:
            return function(job)
        except BaseException as error:
            with guard:
                if not failure:
                    failure.append(error)
            raise

    def take():
        value = pending.popleft().result()
        with guard:
            if failure:
                raise failure[0]
        return value

    with ThreadPoolExecutor(max_workers=workers) as pool:
        try:
            for job in jobs:
                with guard:
                    if failure:
                        raise failure[0]
                    pending.append(pool.submit(perform, job))
                if len(pending) == workers:
                    yield take()
            while pending:
                yield take()
        finally:
            for future in pending:
                future.cancel()
