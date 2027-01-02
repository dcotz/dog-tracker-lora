"""Ordered real-hardware workflow phases shared by the iOS and Android test classes."""
from __future__ import annotations

from collections.abc import Callable
from typing import ClassVar

from test.utilities.shared.mobile_device import MobileDevice
from test.utilities.shared.receiver import (
    DEFAULT_CONFIG,
    cleanup,
    load_parameters,
    log,
    phase_build_install,
    phase_close,
    phase_disconnect,
    phase_launch,
    phase_map,
    phase_select_receiver,
    resolve,
)


class ConnectedReceiverSteps:
    """Expose the same ordered physical workflow phases for either platform."""

    platform: ClassVar[str]
    device_factory: ClassVar[Callable[[str], MobileDevice]]
    device: ClassVar[MobileDevice]
    receiver: ClassVar[str]
    receiver_id: ClassVar[str]
    completed_phases: ClassVar[set[str]]
    started: ClassVar[bool]
    timeout: ClassVar[int] = 60
    phase_methods: ClassVar[tuple[str, ...]] = (
        "test_01_build_install",
        "test_02_launch_app",
        "test_03_connect_configured_receiver",
    )

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        parameters = load_parameters(DEFAULT_CONFIG)
        identifier, cls.receiver = resolve(cls.platform, parameters, None, None)
        cls.device = cls.device_factory(identifier)
        cls.completed_phases: set[str] = set()
        cls.started = False

    @classmethod
    def tearDownClass(cls) -> None:
        if cls.started and cls.phase_methods[-1] not in cls.completed_phases:
            cleanup(cls.device)
        super().tearDownClass()

    def setUp(self) -> None:
        current_index = self.phase_methods.index(self._testMethodName)
        missing = [name for name in self.phase_methods[:current_index]
                   if name not in type(self).completed_phases]
        if missing:
            self.skipTest(
                f"Earlier phase(s) {', '.join(missing)} did not pass; run the platform test class from the beginning."
            )

        log(f"[{current_index + 1}/{len(self.phase_methods)}] {self._testMethodName}")

    def complete_phase(self) -> None:
        type(self).completed_phases.add(self._testMethodName)
        log(f"PASS: {self._testMethodName.replace('_', ' ')}.")

    def test_01_build_install(self) -> None:
        phase_build_install(self.device)
        self.complete_phase()

    def test_02_launch_app(self) -> None:
        type(self).started = True
        phase_launch(self.device)
        self.complete_phase()

    def test_03_connect_configured_receiver(self) -> None:
        type(self).receiver_id = phase_select_receiver(self.device, self.receiver, self.timeout)
        self.complete_phase()

    def disconnect_receiver(self) -> None:
        phase_disconnect(self.device, self.timeout)
        self.complete_phase()

    def close_app(self) -> None:
        phase_close(self.device)
        self.complete_phase()


class SharedReceiverSteps(ConnectedReceiverSteps):
    phase_methods = (*ConnectedReceiverSteps.phase_methods, "test_04_open_map")

    def test_04_open_map(self) -> None:
        phase_map(self.device, self.receiver_id)
        self.complete_phase()


class ReceiverWorkflowSteps(SharedReceiverSteps):
    phase_methods = (
        *SharedReceiverSteps.phase_methods,
        "test_05_disconnect_receiver",
        "test_06_close_app",
    )

    def test_05_disconnect_receiver(self):
        self.disconnect_receiver()

    def test_06_close_app(self):
        self.close_app()
