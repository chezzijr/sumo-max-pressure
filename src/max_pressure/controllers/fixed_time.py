"""Fixed-time (baseline) traffic signal controller."""

from typing import Any, Dict, List, Optional

from .base import BaseController


class FixedTimeController(BaseController):
    """Fixed-time controller that cycles phases at fixed intervals.

    This controller switches between green phases after min_green_time,
    providing a consistent cycle length for fair comparison with
    adaptive controllers.
    """

    YELLOW_DURATION = 3.0  # Standard yellow phase duration

    def __init__(
        self,
        tls_ids: List[str],
        min_green_time: float = 25.0,
        num_phases: int = 4,  # Total phases including yellows
    ):
        """Initialize fixed-time controller.

        Args:
            tls_ids: List of traffic light IDs to control.
            min_green_time: Duration for each green phase.
            num_phases: Total number of phases (green + yellow).
        """
        super().__init__(tls_ids, min_green_time)
        self.num_phases = num_phases
        self._pending_switch: Dict[str, int] = {}

    def get_action(self, tls_id: str, state: Dict[str, Any]) -> Optional[int]:
        """Switch phases at fixed intervals.

        Args:
            tls_id: Traffic light ID.
            state: Current state containing:
                - current_phase: int, current phase index
                - time_in_phase: float, seconds in current phase

        Returns:
            New phase index to switch to, or None to keep current.
        """
        current_phase = state["current_phase"]
        time_in_phase = state["time_in_phase"]

        # Handle pending switch after yellow
        if tls_id in self._pending_switch:
            target_green = self._pending_switch[tls_id]
            # Yellow phases are odd (1, 3)
            if current_phase % 2 == 1:  # In yellow phase
                if time_in_phase >= self.YELLOW_DURATION - 0.5:
                    del self._pending_switch[tls_id]
                    return target_green
            return None

        # If in yellow phase, wait for completion
        if current_phase % 2 == 1:
            return None

        # Check if green phase has been active long enough
        if not self.can_switch_phase(tls_id, time_in_phase):
            return None

        # Time to switch - go to yellow, then next green
        yellow_phase = current_phase + 1
        next_green = (current_phase + 2) % self.num_phases

        self._pending_switch[tls_id] = next_green
        return yellow_phase

    def reset(self) -> None:
        """Reset controller state."""
        super().reset()
        self._pending_switch.clear()
