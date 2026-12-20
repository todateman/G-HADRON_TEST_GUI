"""G-HADRON が配信する MAVLink Camera Definition XML の読み込み"""
from __future__ import annotations

import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field


@dataclass
class ParamDef:
    name: str
    label: str
    type: str
    options: list[tuple[str, int]] = field(default_factory=list)
    min: int | None = None
    max: int | None = None
    step: int = 1

    @property
    def ptype(self) -> int:
        return 6 if self.type == "int32" else 5

    @property
    def group(self) -> str:
        n = self.name
        if n.startswith("C_T_RG") or n.startswith("C_T_ISO"):
            return "IR isotherm"
        if n.startswith("C_T_"):
            return "IR camera"
        if n.startswith(("C_G_", "C_V_FLIP", "C_V_ZOOM")):
            return "EO camera"
        if n.startswith("GB_") or n == "RC_MODE":
            return "Gimbal"
        if n.startswith("ADV_"):
            return "Image processing"
        return "General"


def parse(xml: bytes) -> dict[str, ParamDef]:
    out = {}
    for p in ET.fromstring(xml).iter("parameter"):
        def num(key):
            return int(float(p.get(key))) if p.get(key) is not None else None
        out[p.get("name")] = ParamDef(
            p.get("name"), (p.findtext("description") or p.get("name")).strip(), p.get("type", "uint32"),
            [(o.get("name"), int(o.get("value"))) for o in p.iter("option")
             if o.get("name") and (o.get("value") or "").lstrip("-").isdigit()],
            num("min"), num("max"), num("step") or 1)
    return out


def fetch(url: str, timeout: float = 5) -> dict[str, ParamDef]:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(url, timeout=timeout) as r:
        return parse(r.read())
