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
    """Share one device session across the numbered methods of a test class.

    unittest creates a new instance for every method. Store cross-step state on
    the concrete class so Android and iOS never share a connection or results.
    Put the mixin before TestCase so super() reaches the unittest lifecycle.
    """

    platform: ClassVar[str]
    device_factory: ClassVar[Callable[[str], MobileDevice]]
    device: ClassVar[MobileDevice]
    receiver: ClassVar[str]
    receiver_id: ClassVar[str]
    completed_phases: ClassVar[set[str]]
    started: ClassVar[bool]
    timeout: ClassVar[int] = 60
    # unittest sorts method names. This tuple records the prerequisites in that
    # same order and lets subclasses insert their own steps before disconnect.
    phase_methods: ClassVar[tuple[str, ...]] = (
        "test_01_build_install",
        "test_02_launch_app",
        "test_03_connect_configured_receiver",
    )

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        log(f"Starting {cls.__name__} with {len(cls.phase_methods)} steps.")
        log(f"Checking access to the configured {cls.platform} device.")
        parameters = load_parameters(DEFAULT_CONFIG)
        identifier, cls.receiver = resolve(cls.platform, parameters, None, None)
        cls.device = cls.device_factory(identifier)
        cls.completed_phases: set[str] = set()
        cls.started = False

    @classmethod
    def tearDownClass(cls) -> None:
        # A failed step skips the remaining methods, including normal shutdown.
        # Avoid touching an app that the workflow never attempted to launch.
        if cls.started and cls.phase_methods[-1] not in cls.completed_phases:
            cleanup(cls.device)
        log(f"{cls.__name__} finished with {len(cls.completed_phases)}/{len(cls.phase_methods)} steps passed.")
        super().tearDownClass()

    def setUp(self) -> None:
        current_index = self.phase_methods.index(self._testMethodName)
        missing = [name for name in self.phase_methods[:current_index]
                   if name not in type(self).completed_phases]
        if missing:
            # unittest reports each skip. Explain the root cause once in the log.
            if self.phase_methods[current_index - 1] == missing[0]:
                log(f"Skipping dependent steps because {missing[0]} did not pass.")
            self.skipTest(
                f"Earlier phase(s) {', '.join(missing)} did not pass; run the platform test class from the beginning."
            )

        self.step_label = self._testMethodName.split("_", 2)[-1].replace("_", " ")
        self.step_number = f"[{current_index + 1}/{len(self.phase_methods)}]"
        log(f"{self.step_number} {self.step_label.capitalize()}")

    def complete_phase(self) -> None:
        """Unlock the next step only after every assertion in this one has passed."""
        type(self).completed_phases.add(self._testMethodName)
        log(f"{self.step_number} PASS {self.step_label}")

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
    """Only the receiver and visibility workflows go to Map after connecting."""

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
