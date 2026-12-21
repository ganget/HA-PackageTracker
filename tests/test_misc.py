"""Blueprint rendering and translation consistency."""
import json
from pathlib import Path

import pytest
from homeassistant.helpers.template import Template
from homeassistant.util.yaml import load_yaml

ROOT = Path(__file__).parent.parent
TRANSLATIONS = ROOT / "custom_components" / "package_tracker" / "translations"


def _keys(d, prefix=""):
    out = set()
    for k, v in d.items():
        out |= _keys(v, f"{prefix}{k}.") if isinstance(v, dict) else {f"{prefix}{k}"}
    return out


def test_dutch_translation_matches_english():
    en = json.loads((TRANSLATIONS / "en.json").read_text())
    nl = json.loads((TRANSLATIONS / "nl.json").read_text())
    assert _keys(en) == _keys(nl)


@pytest.mark.parametrize(
    ("kind", "data", "expected"),
    [
        ("package_tracker_delivered", {"new_status": "delivered", "eta": None, "description": "Bezorgd"}, "Delivered - Bezorgd"),
        ("package_tracker_status_changed", {"new_status": "in_transit", "eta": None, "description": None}, "In transit"),
        ("package_tracker_out_for_delivery", {"new_status": "out_for_delivery", "eta": "2026-12-21T14:30:00+00:00", "description": None}, "Out for delivery today (expected"),
    ],
)
def test_blueprint_message_renders(hass, kind, data, expected):
    bp = load_yaml(str(ROOT / "blueprints/automation/package_tracker/notify.yaml"))
    message = next(a["message"] for a in bp["actions"] if "message" in a)
    event = type("E", (), {"event_type": kind, "data": {"name": "Shoes", "carrier": "postnl", "tracking_number": "X", **data}})()
    d = event.data
    rendered = Template(message, hass).async_render({"d": d, "kind": kind}).strip()
    assert expected in " ".join(rendered.split())
