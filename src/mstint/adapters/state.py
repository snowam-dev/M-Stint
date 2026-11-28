"""Recursive state-patch merging and zlib stream decompression helpers."""

from __future__ import annotations

import base64
import json
import zlib
from collections.abc import Mapping
from copy import deepcopy
from typing import Any


def deep_merge_patch(target: Any, patch: Any) -> Any:
    """Recursively merge a partial patch into a JSON-like state object.

    Handles SignalR-style sparse numeric-key dict patches targeting existing lists
    (e.g., updating sector index `'1'` inside a `Sectors` array) without dropping
    untouched sibling entries.
    """
    if isinstance(target, dict) and isinstance(patch, Mapping):
        merged = dict(target)
        for key, value in patch.items():
            if key in merged:
                merged[key] = deep_merge_patch(merged[key], value)
            else:
                merged[key] = deepcopy(value)
        return merged

    if isinstance(target, list) and isinstance(patch, Mapping):
        # F1 SignalR frequently encodes list element updates as {"0": {...}, "2": {...}}.
        if patch and all(str(k).isdigit() for k in patch):
            merged_list = list(target)
            for raw_idx, value in patch.items():
                idx = int(raw_idx)
                while len(merged_list) <= idx:
                    merged_list.append({})
                merged_list[idx] = deep_merge_patch(merged_list[idx], value)
            return merged_list
        return deepcopy(dict(patch))

    if isinstance(patch, Mapping):
        return deepcopy(dict(patch))
    if isinstance(patch, list):
        return deepcopy(patch)
    return patch


def decompress_zlib_stream(encoded_b64: str) -> Any:
    """Decode base64 + raw-deflate (or zlib-wrapped) JSON streams such as F1 `.z` topics."""
    compressed = base64.b64decode(encoded_b64)
    try:
        raw_bytes = zlib.decompress(compressed, -zlib.MAX_WBITS)
    except zlib.error:
        raw_bytes = zlib.decompress(compressed)
    return json.loads(raw_bytes.decode("utf-8"))


def encode_zlib_stream(payload: Any) -> str:
    """Compress a JSON-serializable payload using F1-compatible raw deflate + base64."""
    raw_bytes = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    compressor = zlib.compressobj(level=zlib.Z_DEFAULT_COMPRESSION, wbits=-zlib.MAX_WBITS)
    compressed = compressor.compress(raw_bytes) + compressor.flush()
    return base64.b64encode(compressed).decode("ascii")
