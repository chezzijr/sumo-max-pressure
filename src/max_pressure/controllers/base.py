"""Abstract base class for traffic signal controllers."""

from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional


class BaseController(ABC):
    """Abstract base class for traffic signal controllers.

    Controllers receive state information about traffic lights and
    return actions (phase changes) to be applied.
    """

    def __init__(self, tls_ids: List[str], min_green_time: float = 10.0):
        """Initialize controller.

        Args:
            tls_ids: List of traffic light IDs to control.
            min_green_time: Minimum time (seconds) a green phase must be active
                before switching. Prevents rapid phase changes.
        """
        self.tls_ids = tls_ids
        self.min_green_time = min_green_time
        self._phase_start_times: Dict[str, float] = {}

    @abstractmethod
    def get_action(self, tls_id: str, state: Dict[str, Any]) -> Optional[int]:
        """Determine action for a traffic light.

        Args:
            tls_id: Traffic light ID.
            state: Current state dict containing:
                - current_phase: int, current phase index
                - time_in_phase: float, seconds in current phase
                - simulation_time: float, current simulation time
                - queue_lengths: Dict[str, int], lane_id -> queue count
                - phase_durations: List[int], duration of each phase

        Returns:
            New phase index to switch to, or None to keep current phase.
        """
        pass

    def can_switch_phase(self, tls_id: str, time_in_phase: float) -> bool:
        """Check if minimum green time has elapsed.

        Args:
            tls_id: Traffic light ID.
            time_in_phase: Time spent in current phase.

        Returns:
            True if phase can be switched.
        """
        return time_in_phase >= self.min_green_time

    def reset(self) -> None:
        """Reset controller state."""
        self._phase_start_times.clear()
