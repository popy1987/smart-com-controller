"""Serial port discovery and connection helpers."""

from __future__ import annotations

import os
from typing import Any, Dict, List, Optional

import serial
from serial.tools import list_ports


def device_exists(device: str) -> bool:
    if not device:
        return False
    if os.name == "nt":
        wanted = device.upper()
        return any(item.device.upper() == wanted for item in list_ports.comports())
    return os.path.exists(device)


def list_serial_ports() -> List[Dict[str, Any]]:
    ports = []
    for item in list_ports.comports():
        ports.append(
            {
                "device": item.device,
                "name": item.name,
                "description": item.description or "",
                "manufacturer": item.manufacturer or "",
                "product": item.product or "",
                "vid": ("%04X" % item.vid) if item.vid is not None else "",
                "pid": ("%04X" % item.pid) if item.pid is not None else "",
                "serial_number": item.serial_number or "",
                "location": item.location or "",
                "hwid": item.hwid or "",
            }
        )
    ports.sort(key=lambda row: row["device"])
    return ports


def open_serial(port_cfg: Dict[str, Any], timeout: float) -> serial.Serial:
    parity_map = {
        "N": serial.PARITY_NONE,
        "E": serial.PARITY_EVEN,
        "O": serial.PARITY_ODD,
    }
    stop_map = {1: serial.STOPBITS_ONE, 2: serial.STOPBITS_TWO}
    return serial.Serial(
        port=port_cfg["device"],
        baudrate=int(port_cfg["baudrate"]),
        bytesize=int(port_cfg["bytesize"]),
        parity=parity_map[str(port_cfg["parity"]).upper()],
        stopbits=stop_map[int(port_cfg["stopbits"])],
        timeout=timeout,
        write_timeout=timeout,
    )


def close_quietly(handle: Optional[serial.Serial]) -> None:
    if handle is None:
        return
    try:
        handle.close()
    except Exception:
        pass
