# Companion (ADB): the overview's "vehicle has no internet connection" banner
# is surfaced as the "Internet connection" binary sensor.
from __future__ import annotations

import types
from pathlib import Path

import pytest

pytest.importorskip("homeassistant")

from custom_components.vag_connect.binary_sensor import (  # noqa: E402
    BINARY_DESCRIPTIONS,
    _DATA_PRESENT_REQUIRED,
    VagConnectBinarySensor,
)
from custom_components.vag_connect.companion.presets import PRESETS  # noqa: E402
from custom_components.vag_connect.companion.screen import (
    find_offline_banner,
    parse_ui_dump,
)

FIXTURES = Path(__file__).parent / "fixtures" / "companion_overview"
VW = PRESETS["volkswagen"]


def _nodes(xml: str):
    return parse_ui_dump(xml)


def _banner_dump() -> str:
    # A tester's dump of the VW overview with the banner up, reduced to the
    # banner's own nodes (ids, text and bounds only).
    return (FIXTURES / "internet_banner_de.xml").read_text(encoding="utf-8")


def test_banner_on_screen_is_detected():
    assert find_offline_banner(_nodes(_banner_dump()), VW) is True


def test_banner_absent_is_false_not_none():
    xml = _banner_dump().replace("message_banner_text", "something_else")
    assert find_offline_banner(_nodes(xml), VW) is False


def test_the_same_words_elsewhere_do_not_count():
    # The id is part of the match: a text node of another id is not the banner.
    xml = _banner_dump().replace("message_banner_text", "subtitle")
    assert find_offline_banner(_nodes(xml), VW) is False


def test_other_banner_text_is_not_the_offline_banner():
    xml = _banner_dump().replace(
        "Ihr Fahrzeug hat gerade keine Internetverbindung.", "Software-Update verfügbar"
    )
    assert find_offline_banner(_nodes(xml), VW) is False


def test_brand_without_the_banner_wired_reports_none():
    assert find_offline_banner(_nodes(_banner_dump()), PRESETS["skoda"]) is None


def _sensor(value):
    desc = next(d for d in BINARY_DESCRIPTIONS if d.key == "app_internet_connected")
    s = VagConnectBinarySensor.__new__(VagConnectBinarySensor)
    s.entity_description = desc
    s.coordinator = types.SimpleNamespace(
        data={"VIN": {"app_internet_connected": value}}
    )
    s._vin = "VIN"
    return s


@pytest.mark.parametrize(("value", "expected"), [(True, True), (False, False), (None, None)])
def test_entity_state_follows_the_flag(value, expected):
    assert _sensor(value).is_on is expected


def test_entity_only_spawns_when_the_companion_supplied_a_value():
    assert "app_internet_connected" in _DATA_PRESENT_REQUIRED


# ── end to end: a poll of the real overview fixture, with and without the banner ──

import json  # noqa: E402
import time  # noqa: E402

from custom_components.vag_connect.companion.channel import CompanionChannel  # noqa: E402
from custom_components.vag_connect.companion.client import CompanionClient  # noqa: E402

BATTERY = Path(__file__).parent / "fixtures" / "companion_battery"
STRINGS = {
    k: set(v)
    for k, v in json.loads((BATTERY / "vw_432_resources.json").read_text(encoding="utf-8")).items()
}


class _Phone:
    connected = True

    def __init__(self, screen: str) -> None:
        self.screen = screen

    async def foreground_app(self, package):
        pass

    async def current_app_version(self, package):
        return "4.3.2"

    async def battery_strings(self, package):
        return STRINGS

    async def dump_ui(self):
        return self.screen

    async def tap(self, x, y):
        raise AssertionError("reading the overview must not tap")

    async def key_back(self):
        pass


def _overview(with_banner: bool) -> str:
    xml = (BATTERY / "gte_overview.xml").read_text(encoding="utf-8")
    if not with_banner:
        return xml
    banner = _banner_dump()
    inner = banner[banner.index("<node"): banner.rindex("</hierarchy>")]
    return xml.replace("</hierarchy>", inner + "</hierarchy>", 1)


async def _poll(with_banner: bool):
    client = CompanionClient(brand="volkswagen", vin="VIN", host="unused", port=5555,
                             adbkey_path="unused", time_fn=time.monotonic)
    client._channel = CompanionChannel(_Phone(_overview(with_banner)), VW, time_fn=time.monotonic)
    return await client.get_status("VIN")


@pytest.mark.asyncio
async def test_poll_with_the_banner_reports_no_internet():
    data = await _poll(True)
    assert data.battery_soc is not None or data.electric_range_km is not None  # a real read
    assert data.app_internet_connected is False


@pytest.mark.asyncio
async def test_poll_without_the_banner_reports_internet():
    data = await _poll(False)
    assert data.app_internet_connected is True
