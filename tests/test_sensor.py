"""Regression tests for load availability and cumulative energy."""

from datetime import UTC, datetime, timedelta
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock, patch

from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import State
from homeassistant.helpers.restore_state import RestoredExtraData

from custom_components.pwrstat.coordinator import PwrStatCoordinator
from custom_components.pwrstat.sensor import PwrStatEnergySensor, PwrStatSensor, SENSORS


class TestLoadSensors(IsolatedAsyncioTestCase):
    """Exercise production sensor classes without a live UPS."""

    def setUp(self) -> None:
        self.coordinator = Mock(spec=PwrStatCoordinator)
        self.coordinator.data = {}
        self.coordinator.last_update_success = True
        self.now = datetime(2026, 1, 1, tzinfo=UTC)
        self.energy = self.make_energy()

    def make_energy(self) -> PwrStatEnergySensor:
        energy = PwrStatEnergySensor(self.coordinator, "UPS", "pwrstat_ups")
        energy.async_write_ha_state = Mock()
        return energy

    def poll(self, seconds: int, load: str | None) -> None:
        self.coordinator.data = {} if load is None else {"Load": load}
        with patch(
            "custom_components.pwrstat.sensor.dt_util.utcnow",
            return_value=self.now + timedelta(seconds=seconds),
        ):
            self.energy._handle_coordinator_update()

    def test_percentage_only_and_measured_zero(self) -> None:
        descriptions = {description.key: description for description in SENSORS}
        watts = PwrStatSensor(
            self.coordinator, "UPS", "pwrstat_ups", descriptions["Load"]
        )
        percent = PwrStatSensor(
            self.coordinator, "UPS", "pwrstat_ups", descriptions["Load Percent"]
        )
        for load, expected_watts, expected_percent in (
            ("86 Watt(23 %)", 86, 23),
            ("(23 %)", None, 23),
            ("(0 %)", None, 0),
            ("0 Watt", 0, None),
            ("NaN Watt", None, None),
            ("inf Watt", None, None),
            ("-1 Watt", None, None),
            ("23 %", None, None),
        ):
            with self.subTest(load=load):
                self.coordinator.data = {"Load": load}
                self.assertEqual(watts.native_value, expected_watts)
                self.assertEqual(watts.available, expected_watts is not None)
                self.assertEqual(self.energy.available, expected_watts is not None)
                self.assertEqual(percent.native_value, expected_percent)
                self.assertEqual(percent.available, expected_percent is not None)

    def test_failed_poll_retains_data_but_breaks_interval(self) -> None:
        self.poll(0, "120 Watt")
        self.poll(30, "120 Watt")
        self.assertEqual(self.energy.native_value, 0.001)

        self.coordinator.last_update_success = False
        self.poll(60, "120 Watt")
        self.assertFalse(self.energy.available)
        self.assertEqual(self.energy.native_value, 0.001)

        self.coordinator.last_update_success = True
        self.poll(90, "120 Watt")
        self.assertEqual(self.energy.native_value, 0.001)
        self.poll(120, "120 Watt")
        self.assertEqual(self.energy.native_value, 0.002)

    def test_invalid_or_missing_watts_break_the_interval(self) -> None:
        for load in (None, "(32 %)", "NaN Watt"):
            with self.subTest(load=load):
                self.energy = self.make_energy()
                self.poll(0, "120 Watt")
                self.poll(30, load)
                self.assertFalse(self.energy.available)
                self.poll(60, "120 Watt")
                self.assertEqual(self.energy.native_value, 0)
                self.poll(90, "120 Watt")
                self.assertEqual(self.energy.native_value, 0.001)

    async def test_restore_total_while_unavailable(self) -> None:
        self.poll(0, "120 Watt")
        self.poll(30, "120 Watt")
        self.poll(60, "(32 %)")
        self.assertFalse(self.energy.available)
        saved = self.energy.extra_restore_state_data.as_dict()

        self.energy = self.make_energy()
        with (
            patch.object(
                self.energy, "async_get_last_extra_data",
                AsyncMock(return_value=RestoredExtraData(saved)),
            ),
            patch.object(
                self.energy, "async_get_last_state",
                AsyncMock(return_value=State(self.energy.entity_id, STATE_UNAVAILABLE)),
            ),
        ):
            await self.energy.async_added_to_hass()
        self.assertEqual(self.energy.native_value, 0.001)
        self.assertFalse(self.energy.available)

        self.poll(90, "120 Watt")
        self.assertTrue(self.energy.available)
        self.assertEqual(self.energy.native_value, 0.001)
        self.poll(120, "120 Watt")
        self.assertEqual(self.energy.native_value, 0.002)

    async def test_restore_legacy_total_if_extra_data_is_invalid(self) -> None:
        with (
            patch.object(
                self.energy, "async_get_last_extra_data",
                AsyncMock(return_value=RestoredExtraData({"energy_accumulator": "inf"})),
            ),
            patch.object(
                self.energy, "async_get_last_state",
                AsyncMock(return_value=State(self.energy.entity_id, "1.25")),
            ),
        ):
            await self.energy.async_added_to_hass()
        self.assertEqual(self.energy.native_value, 1.25)

    def test_skip_backwards_clock_and_long_gaps(self) -> None:
        self.poll(30, "120 Watt")
        self.poll(0, "120 Watt")
        self.poll(3601, "120 Watt")
        self.assertEqual(self.energy.native_value, 0)
        self.poll(3631, "0 Watt")
        self.poll(3661, "120 Watt")
        self.assertEqual(self.energy.native_value, 0.001)
