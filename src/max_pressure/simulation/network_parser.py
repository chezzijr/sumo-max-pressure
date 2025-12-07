"""Parse SUMO network files to extract phase-lane mappings."""

import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Set


@dataclass
class Connection:
    """A connection from an incoming lane to an outgoing lane at a TLS."""

    from_edge: str
    from_lane: int
    to_edge: str
    to_lane: int
    tls_id: str
    link_index: int
    direction: str  # 'r' (right), 's' (straight), 'l' (left), 't' (turn)


@dataclass
class PhaseMovement:
    """Represents lanes served by a phase."""

    incoming_edge: str
    incoming_lanes: List[str] = field(default_factory=list)
    outgoing_edge: str = ""
    outgoing_lanes: List[str] = field(default_factory=list)


@dataclass
class PhaseInfo:
    """Phase definition with associated movements."""

    index: int
    state: str
    duration: int
    movements: List[PhaseMovement] = field(default_factory=list)
    is_yellow: bool = False


class NetworkParser:
    """Parse SUMO network files to extract phase-lane mappings."""

    def __init__(self, net_file: str | Path):
        self.net_file = Path(net_file)
        self.tree = ET.parse(self.net_file)
        self.root = self.tree.getroot()

    def get_traffic_lights(self) -> Dict[str, List[tuple[int, str]]]:
        """Extract traffic light definitions (phases).

        Returns:
            Dict mapping TLS ID to list of (duration, state) tuples.
        """
        tls_dict: Dict[str, List[tuple[int, str]]] = {}
        for tl in self.root.findall("tlLogic"):
            tls_id = tl.get("id")
            if tls_id is None:
                continue
            phases = []
            for phase in tl.findall("phase"):
                duration = int(phase.get("duration", "0"))
                state = phase.get("state", "")
                phases.append((duration, state))
            tls_dict[tls_id] = phases
        return tls_dict

    def get_connections(self) -> List[Connection]:
        """Extract all TLS-controlled connections.

        Returns:
            List of Connection objects for TLS-controlled movements.
        """
        connections = []
        for conn in self.root.findall("connection"):
            tls_id = conn.get("tl")
            if tls_id is None:
                continue
            link_index = conn.get("linkIndex")
            if link_index is None:
                continue

            connections.append(
                Connection(
                    from_edge=conn.get("from", ""),
                    from_lane=int(conn.get("fromLane", "0")),
                    to_edge=conn.get("to", ""),
                    to_lane=int(conn.get("toLane", "0")),
                    tls_id=tls_id,
                    link_index=int(link_index),
                    direction=conn.get("dir", "s"),
                )
            )
        return connections

    def get_tls_ids(self) -> List[str]:
        """Get list of all traffic light IDs in the network."""
        return list(self.get_traffic_lights().keys())

    def get_controlled_lanes(self, tls_id: str) -> Set[str]:
        """Get all lanes controlled by a traffic light.

        Args:
            tls_id: Traffic light ID.

        Returns:
            Set of lane IDs (format: edge_id_lane_index).
        """
        connections = self.get_connections()
        lanes = set()
        for conn in connections:
            if conn.tls_id == tls_id:
                lane_id = f"{conn.from_edge}_{conn.from_lane}"
                lanes.add(lane_id)
        return lanes

    def get_incoming_edges(self, tls_id: str) -> List[str]:
        """Get incoming edges for a traffic light.

        Args:
            tls_id: Traffic light ID.

        Returns:
            List of incoming edge IDs.
        """
        connections = self.get_connections()
        edges = set()
        for conn in connections:
            if conn.tls_id == tls_id:
                edges.add(conn.from_edge)
        return list(edges)

    def get_outgoing_edges(self, tls_id: str) -> List[str]:
        """Get outgoing edges for a traffic light.

        Args:
            tls_id: Traffic light ID.

        Returns:
            List of outgoing edge IDs.
        """
        connections = self.get_connections()
        edges = set()
        for conn in connections:
            if conn.tls_id == tls_id:
                edges.add(conn.to_edge)
        return list(edges)

    def build_phase_mappings(self) -> Dict[str, List[PhaseInfo]]:
        """Build phase-to-movement mappings for all TLS.

        For each phase, determines which incoming edges are served (green)
        and which outgoing edges they connect to.

        Returns:
            Dict mapping TLS ID to list of PhaseInfo objects.
        """
        tls_phases = self.get_traffic_lights()
        connections = self.get_connections()

        # Group connections by TLS
        tls_connections: Dict[str, List[Connection]] = {}
        for conn in connections:
            tls_connections.setdefault(conn.tls_id, []).append(conn)

        phase_mappings: Dict[str, List[PhaseInfo]] = {}

        for tls_id, phases in tls_phases.items():
            phase_infos = []

            for idx, (duration, state) in enumerate(phases):
                is_yellow = "y" in state.lower() and "G" not in state

                movements: List[PhaseMovement] = []

                if not is_yellow:
                    # Group connections by incoming edge
                    edge_movements: Dict[str, PhaseMovement] = {}

                    for conn in tls_connections.get(tls_id, []):
                        link_idx = conn.link_index
                        if link_idx < len(state) and state[link_idx] in "Gg":
                            # This movement is green in this phase
                            from_lane = f"{conn.from_edge}_{conn.from_lane}"
                            to_lane = f"{conn.to_edge}_{conn.to_lane}"

                            if conn.from_edge not in edge_movements:
                                edge_movements[conn.from_edge] = PhaseMovement(
                                    incoming_edge=conn.from_edge,
                                    incoming_lanes=[],
                                    outgoing_edge=conn.to_edge,
                                    outgoing_lanes=[],
                                )

                            movement = edge_movements[conn.from_edge]
                            if from_lane not in movement.incoming_lanes:
                                movement.incoming_lanes.append(from_lane)
                            if to_lane not in movement.outgoing_lanes:
                                movement.outgoing_lanes.append(to_lane)

                    movements = list(edge_movements.values())

                phase_infos.append(
                    PhaseInfo(
                        index=idx,
                        state=state,
                        duration=duration,
                        movements=movements,
                        is_yellow=is_yellow,
                    )
                )

            phase_mappings[tls_id] = phase_infos

        return phase_mappings
