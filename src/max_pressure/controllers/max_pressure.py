"""Max Pressure traffic signal controller."""

from typing import Any, Dict, List, Optional

from ..simulation.network_parser import PhaseInfo
from .base import BaseController


class MaxPressureController(BaseController):
    """Max Pressure controller implementation.

    The max pressure algorithm selects the phase that maximizes the
    difference between incoming queue and outgoing queue for the
    movements served by that phase.

    Pressure for a phase = sum of (incoming_queue - outgoing_queue)
    for all movements served by that phase.

    Reference:
        Varaiya, P. (2013). Max pressure control of a network of
        signalized intersections. Transportation Research Part C.
    """

    def __init__(
        self,
        tls_ids: List[str],
        phase_mappings: Dict[str, List[PhaseInfo]],
        min_green_time: float = 10.0,
        decision_interval: float = 5.0,
    ):
        """Initialize max pressure controller.

        Args:
            tls_ids: List of traffic light IDs to control.
            phase_mappings: Dict mapping TLS ID to list of PhaseInfo objects.
            min_green_time: Minimum seconds a green phase must be active.
            decision_interval: Seconds between phase change decisions.
        """
        super().__init__(tls_ids, min_green_time)
        self.phase_mappings = phase_mappings
        self.decision_interval = decision_interval
        self._last_decision_time: Dict[str, float] = {}
        self._pending_switch: Dict[str, int] = {}  # TLS ID -> target green phase

    def calculate_pressure(
        self,
        tls_id: str,
        phase_idx: int,
        queue_lengths: Dict[str, int],
    ) -> float:
        """Calculate pressure for a given phase.

        For grid networks, we use incoming queue length as pressure.
        The original max pressure uses (incoming - outgoing) but outgoing
        queues are on different intersections, making it less meaningful.

        Args:
            tls_id: Traffic light ID.
            phase_idx: Phase index to calculate pressure for.
            queue_lengths: Dict mapping lane_id to queue count.

        Returns:
            Pressure value (queue length for this phase's movements).
        """
        if tls_id not in self.phase_mappings:
            return 0.0

        phases = self.phase_mappings[tls_id]
        if phase_idx >= len(phases):
            return 0.0

        phase = phases[phase_idx]
        if phase.is_yellow:
            return float("-inf")  # Never select yellow phases directly

        total_pressure = 0.0
        for movement in phase.movements:
            incoming_queue = sum(
                queue_lengths.get(lane, 0) for lane in movement.incoming_lanes
            )
            total_pressure += incoming_queue

        return total_pressure

    def _get_green_phases(self, tls_id: str) -> List[int]:
        """Get indices of green (non-yellow) phases.

        Args:
            tls_id: Traffic light ID.

        Returns:
            List of phase indices that are green phases.
        """
        if tls_id not in self.phase_mappings:
            return []

        return [
            p.index for p in self.phase_mappings[tls_id] if not p.is_yellow
        ]

    def _get_current_green_phase(self, tls_id: str, current_phase: int) -> int:
        """Get the green phase for current state.

        If currently in yellow, return the preceding green phase.

        Args:
            tls_id: Traffic light ID.
            current_phase: Current phase index.

        Returns:
            Green phase index.
        """
        if tls_id not in self.phase_mappings:
            return current_phase

        phases = self.phase_mappings[tls_id]
        if current_phase >= len(phases):
            return current_phase

        if phases[current_phase].is_yellow:
            # Yellow phase follows green, so preceding phase is green
            return current_phase - 1 if current_phase > 0 else 0

        return current_phase

    def _get_yellow_phase_for(self, tls_id: str, green_phase: int) -> Optional[int]:
        """Get the yellow phase that follows a green phase.

        Args:
            tls_id: Traffic light ID.
            green_phase: Green phase index.

        Returns:
            Yellow phase index, or None if not found.
        """
        if tls_id not in self.phase_mappings:
            return None

        phases = self.phase_mappings[tls_id]
        yellow_phase = green_phase + 1

        if yellow_phase < len(phases) and phases[yellow_phase].is_yellow:
            return yellow_phase

        return None

    def get_action(self, tls_id: str, state: Dict[str, Any]) -> Optional[int]:
        """Select phase with maximum pressure.

        Args:
            tls_id: Traffic light ID.
            state: Current state dict containing:
                - current_phase: int, current phase index
                - time_in_phase: float, seconds in current phase
                - simulation_time: float, current simulation time
                - queue_lengths: Dict[str, int], lane_id -> queue count

        Returns:
            New phase index to switch to, or None to keep current phase.
        """
        current_phase = state["current_phase"]
        current_time = state["simulation_time"]
        time_in_phase = state["time_in_phase"]
        queue_lengths = state["queue_lengths"]

        if tls_id not in self.phase_mappings:
            return None

        phases = self.phase_mappings[tls_id]

        # Handle pending phase switch (after yellow completes)
        if tls_id in self._pending_switch:
            target_green = self._pending_switch[tls_id]
            # Check if yellow phase is complete
            if phases[current_phase].is_yellow:
                yellow_duration = phases[current_phase].duration
                if time_in_phase >= yellow_duration - 0.5:
                    # Yellow complete, switch to target green
                    del self._pending_switch[tls_id]
                    return target_green
            return None

        # If in yellow phase, wait for it to complete
        if phases[current_phase].is_yellow:
            return None

        # Check if we can make a decision
        if not self.can_switch_phase(tls_id, time_in_phase):
            return None

        # Only make decisions at decision intervals
        last_decision = self._last_decision_time.get(tls_id, 0)
        if current_time - last_decision < self.decision_interval:
            return None

        # Calculate pressure for each green phase
        green_phases = self._get_green_phases(tls_id)
        if not green_phases:
            return None

        pressures = {
            phase_idx: self.calculate_pressure(tls_id, phase_idx, queue_lengths)
            for phase_idx in green_phases
        }

        # Select phase with maximum pressure
        best_phase = max(pressures, key=lambda p: pressures[p])

        # Only switch if selecting a different phase
        current_green = self._get_current_green_phase(tls_id, current_phase)

        if best_phase != current_green:
            # Check if the pressure difference is significant enough
            current_pressure = pressures.get(current_green, 0)
            best_pressure = pressures[best_phase]

            # Only switch if best phase has meaningfully higher pressure
            if best_pressure > current_pressure:
                self._last_decision_time[tls_id] = current_time

                # Need to go through yellow phase first
                yellow_phase = self._get_yellow_phase_for(tls_id, current_green)
                if yellow_phase is not None:
                    self._pending_switch[tls_id] = best_phase
                    return yellow_phase
                else:
                    # No yellow phase, switch directly
                    return best_phase

        return None

    def reset(self) -> None:
        """Reset controller state."""
        super().reset()
        self._last_decision_time.clear()
        self._pending_switch.clear()
