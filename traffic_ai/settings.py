"""Which camera, phone or video belongs to each road."""
import json
import os
import re
from typing import Dict, List, Union

SIMULATED, CAMERA, PHONE, VIDEO = "Simulated traffic", "Camera", "Phone (DroidCam)", "Video file"
KINDS = [SIMULATED, CAMERA, PHONE, VIDEO]
DROIDCAM_PORT = 4747

Choice = Dict[str, str]  # {"kind": ..., "value": ...}


def phone_address(text: str) -> str:
    """Turn what DroidCam shows on the phone, such as 192.168.1.3, into a video address."""
    match = re.fullmatch(r"(?:(https?)://)?([\w.-]+?)(?::(\d+))?(/.*)?",
                         re.sub(r"\s*:\s*", ":", text.strip()), re.IGNORECASE)
    if not match:
        raise ValueError(f"this does not look like a phone address: {text}")
    scheme, host, port, path = match.groups()
    if path in (None, "/"):
        path = "/video"
    return f"{(scheme or 'http').lower()}://{host}:{port or DROIDCAM_PORT}{path}"


def to_source(choice: Choice) -> Union[int, str, None]:
    """What the video reader needs, or None for simulated traffic. Raises ValueError."""
    kind, value = choice["kind"], choice.get("value", "").strip()
    if kind == SIMULATED:
        return None
    if kind == CAMERA:
        if not value.isdigit():
            raise ValueError("a camera needs a number, and 0 is usually the built-in webcam")
        return int(value)
    if not value:
        raise ValueError("type the IP address that DroidCam shows on the phone"
                         if kind == PHONE else "choose a video file")
    if kind == PHONE:
        return phone_address(value)
    if not os.path.isfile(value):
        raise ValueError(f"the video file was not found: {value}")
    return value


def to_sources(choices: Dict[str, Choice]) -> Dict[str, Union[int, str, None]]:
    """Check every road. A camera or phone can send its picture to one road only."""
    sources = {}
    for road, choice in choices.items():
        try:
            source = to_source(choice)
        except ValueError as error:
            raise ValueError(f"{road}: {error}") from None
        if choice["kind"] in (CAMERA, PHONE) and source in sources.values():
            raise ValueError(f"{road}: this camera is already used for another road")
        sources[road] = source
    return sources


def load(path: str, roads: List[str]) -> Dict[str, Choice]:
    """Saved choices. Anything missing or damaged becomes simulated traffic."""
    try:
        with open(path, encoding="utf-8") as file:
            saved = json.load(file)
    except (OSError, ValueError):
        saved = {}
    choices = {}
    for road in roads:
        choice = saved.get(road) if isinstance(saved, dict) else None
        if not isinstance(choice, dict) or choice.get("kind") not in KINDS:
            choice = {"kind": SIMULATED}
        choices[road] = {"kind": choice["kind"], "value": str(choice.get("value", ""))}
    return choices


def save(path: str, choices: Dict[str, Choice]) -> None:
    with open(path, "w", encoding="utf-8") as file:
        json.dump(choices, file, indent=2)
