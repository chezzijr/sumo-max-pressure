"""SUMO simulation runner with TraCI integration."""

import os
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, Dict, List, Optional

import traci

if TYPE_CHECKING:
    from ..controllers.base import BaseController
    from ..metrics.collector import MetricsCollector


@dataclass
class SimulationConfig:
    """Configuration for SUMO simulation."""

    net_file: str
    route_file: str
    step_length: float = 0.5
    begin: float = 0
    end: float = 3600
    gui: bool = False
    sumo_seed: int = 42
    additional_files: List[str] = field(default_factory=list)
    lateral_resolution: float = 0.8  # For motorcycle sublane model
    time_to_teleport: int = 300


class SimulationRunner:
    """Manages SUMO simulation via TraCI."""

    def __init__(
        self,
        config: SimulationConfig,
        controller: "BaseController",
    ):
        """Initialize simulation runner.

        Args:
            config: Simulation configuration.
            controller: Traffic signal controller to use.
        """
        self.config = config
        self.controller = controller
        self._started = False

    def _get_sumo_cmd(self) -> List[str]:
        """Build SUMO command line arguments.

        Returns:
            List of command line arguments for SUMO.
        """
        # Check for SUMO_HOME environment variable
        if "SUMO_HOME" in os.environ:
            tools = os.path.join(os.environ["SUMO_HOME"], "tools")
            if tools not in sys.path:
                sys.path.append(tools)

        sumo_binary = "sumo-gui" if self.config.gui else "sumo"

        cmd = [
            sumo_binary,
            "-n",
            self.config.net_file,
            "-r",
            self.config.route_file,
            "--step-length",
            str(self.config.step_length),
            "--begin",
            str(self.config.begin),
            "--end",
            str(self.config.end),
            "--seed",
            str(self.config.sumo_seed),
            "--time-to-teleport",
            str(self.config.time_to_teleport),
            "--lateral-resolution",
            str(self.config.lateral_resolution),
            "--no-step-log",
            "true",
            "--no-warnings",
            "true",
        ]

        for add_file in self.config.additional_files:
            cmd.extend(["-a", add_file])

        return cmd

    def start(self) -> None:
        """Start SUMO simulation."""
        if self._started:
            return

        cmd = self._get_sumo_cmd()
        traci.start(cmd)
        self._started = True

    def _get_tls_state(self, tls_id: str, sim_time: float) -> Dict[str, Any]:
        """Collect state information for a traffic light.

        Args:
            tls_id: Traffic light ID.
            sim_time: Current simulation time.

        Returns:
            State dict for the controller.
        """
        # Get current phase
        current_phase = traci.trafficlight.getPhase(tls_id)

        # Get time spent in current phase
        next_switch = traci.trafficlight.getNextSwitch(tls_id)
        phase_duration = traci.trafficlight.getPhaseDuration(tls_id)
        time_in_phase = phase_duration - (next_switch - sim_time)

        # Get queue lengths for all controlled lanes
        controlled_lanes = traci.trafficlight.getControlledLanes(tls_id)
        queue_lengths: Dict[str, int] = {}
        for lane in set(controlled_lanes):  # Deduplicate
            try:
                queue_lengths[lane] = traci.lane.getLastStepHaltingNumber(lane)
            except traci.TraCIException:
                queue_lengths[lane] = 0

        # Get phase durations
        program = traci.trafficlight.getAllProgramLogics(tls_id)[0]
        phase_durations = [int(p.duration) for p in program.phases]

        return {
            "current_phase": current_phase,
            "time_in_phase": time_in_phase,
            "simulation_time": sim_time,
            "queue_lengths": queue_lengths,
            "phase_durations": phase_durations,
        }

    def step(self) -> bool:
        """Execute one simulation step.

        Returns:
            False when simulation ends, True otherwise.
        """
        traci.simulationStep()

        # Get current simulation time
        sim_time = traci.simulation.getTime()

        # Check if simulation should end
        if sim_time >= self.config.end:
            return False

        # Apply controller to each traffic light
        for tls_id in self.controller.tls_ids:
            try:
                state = self._get_tls_state(tls_id, sim_time)
                action = self.controller.get_action(tls_id, state)

                if action is not None:
                    traci.trafficlight.setPhase(tls_id, action)
            except traci.TraCIException:
                # TLS might not exist in simulation
                pass

        return True

    def run(
        self,
        metrics_collector: Optional["MetricsCollector"] = None,
    ) -> Dict[str, Any]:
        """Run complete simulation with optional metrics collection.

        Args:
            metrics_collector: Optional metrics collector.

        Returns:
            Metrics results if collector provided, empty dict otherwise.
        """
        self.start()

        try:
            while self.step():
                if metrics_collector is not None:
                    metrics_collector.collect_step()
        finally:
            self.stop()

        if metrics_collector is not None:
            return metrics_collector.get_results()

        return {}

    def stop(self) -> None:
        """Stop SUMO simulation."""
        if self._started:
            try:
                traci.close()
            except traci.TraCIException:
                pass
            self._started = False
