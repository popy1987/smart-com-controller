"""Relay serial frame helpers."""

from __future__ import annotations

from typing import Optional, Tuple


HEADER = 0xA0

OP_CLOSE = 0x00
OP_OPEN = 0x01
OP_CLOSE_FEEDBACK = 0x02
OP_OPEN_FEEDBACK = 0x03
OP_TOGGLE_FEEDBACK = 0x04
OP_QUERY = 0x05


def checksum(header: int, channel: int, operation: int) -> int:
    return (header + channel + operation) & 0xFF


def build_frame(channel: int, operation: int) -> bytes:
    if not 1 <= channel <= 254:
        raise ValueError("通道号必须在 1 到 254 之间")
    return bytes([HEADER, channel, operation, checksum(HEADER, channel, operation)])


def parse_feedback(frame: bytes) -> Tuple[int, int]:
    if len(frame) != 4:
        raise ValueError("反馈帧长度必须是 4 字节")
    header, channel, state, check = frame
    if header != HEADER:
        raise ValueError("反馈帧头不是 0xA0")
    if check != checksum(header, channel, state):
        raise ValueError("反馈帧校验失败")
    if state not in (0x00, 0x01):
        raise ValueError("反馈状态只能是 0x00 或 0x01")
    return channel, state


def protocol_state_name(state: int) -> str:
    return "open" if state == 0x01 else "close"


def discussion_state(channel_map: dict, protocol_state: str) -> Optional[str]:
    if channel_map.get("no_means") == protocol_state:
        return "NO"
    if channel_map.get("nc_means") == protocol_state:
        return "NC"
    return None
