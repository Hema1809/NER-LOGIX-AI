"""Road graph model built from `road_segments` documents (OSM-derived).

A segment doc: {_id, osm_way_id, name, road_class, length_m, surface, maxspeed_kmh,
                geometry:{type:LineString,coordinates:[[lon,lat],...]}, u, v, status, ...}
`u`/`v` are node ids (OSM node ids when available). Graph is treated as undirected unless oneway.

IMPORTANT: a segment's presence in the graph means it is *mapped*, not that it is passable or safe."""
from __future__ import annotations

from dataclasses import dataclass, field

from app.gis.geo import haversine_km


@dataclass
class Edge:
    seg_id: str
    u: str
    v: str
    length_m: float
    road_class: str = "unclassified"
    name: str | None = None
    surface: str | None = None
    maxspeed_kmh: float | None = None
    status: str = "unknown"  # open | restricted | closed | unknown
    restrictions: dict = field(default_factory=dict)  # e.g. {"max_weight_t": 7.5, "no_vehicle_types": [...]}
    gradient_pct: float | None = None
    terrain_vulnerability: float | None = None  # 0..1 rule-based
    predicted_risk: float | None = None  # 0..1 ML (only if a valid model produced it)
    weather_risk: float | None = None  # 0..1 from weather rule engine
    weather_stale: bool = False
    verified_incident_ids: list = field(default_factory=list)
    unverified_report_count: int = 0
    mid: tuple = (0.0, 0.0)
    oneway: bool = False
    verification_age_h: float | None = None


class RoadGraph:
    def __init__(self):
        self.nodes: dict[str, tuple[float, float]] = {}
        self.adj: dict[str, list[tuple[str, Edge]]] = {}
        self.edges: dict[str, Edge] = {}

    def add_edge(self, e: Edge, u_xy: tuple, v_xy: tuple) -> None:
        self.nodes.setdefault(e.u, u_xy)
        self.nodes.setdefault(e.v, v_xy)
        self.edges[e.seg_id] = e
        self.adj.setdefault(e.u, []).append((e.v, e))
        if not e.oneway:
            self.adj.setdefault(e.v, []).append((e.u, e))
        else:
            self.adj.setdefault(e.v, [])

    @classmethod
    def from_segments(cls, segments: list[dict]) -> "RoadGraph":
        g = cls()
        for s in segments:
            coords = (s.get("geometry") or {}).get("coordinates") or []
            if len(coords) < 2:
                continue
            (lon1, lat1), (lon2, lat2) = coords[0][:2], coords[-1][:2]
            u = str(s.get("u") or f"{lat1:.5f},{lon1:.5f}")
            v = str(s.get("v") or f"{lat2:.5f},{lon2:.5f}")
            if u == v:
                continue
            mid = coords[len(coords) // 2]
            e = Edge(
                seg_id=s["_id"], u=u, v=v, length_m=float(s.get("length_m") or 0.0) or haversine_km(lat1, lon1, lat2, lon2) * 1000,
                road_class=s.get("road_class", "unclassified"), name=s.get("name"), surface=s.get("surface"),
                maxspeed_kmh=s.get("maxspeed_kmh"), status=s.get("status", "unknown"),
                restrictions=s.get("restrictions") or {}, gradient_pct=s.get("gradient_pct"),
                terrain_vulnerability=s.get("terrain_vulnerability"), predicted_risk=s.get("predicted_risk"),
                weather_risk=s.get("weather_risk"), weather_stale=bool(s.get("weather_stale", False)),
                verified_incident_ids=list(s.get("verified_incident_ids") or []),
                unverified_report_count=int(s.get("unverified_report_count") or 0),
                mid=(mid[1], mid[0]), oneway=bool(s.get("oneway", False)),
            )
            g.add_edge(e, (lat1, lon1), (lat2, lon2))
        return g

    CELL = 0.05  # degrees (~5.5 km) spatial hash cell for nearest-node lookup

    def _build_grid(self) -> dict:
        grid: dict = {}
        for nid, (la, lo) in self.nodes.items():
            grid.setdefault((int(la // self.CELL), int(lo // self.CELL)), []).append(nid)
        self._grid = grid
        self._grid_n = len(self.nodes)
        return grid

    def nearest_node(self, lat: float, lon: float, max_km: float = 25.0) -> tuple[str | None, float]:
        """Nearest graph node via an expanding-ring spatial hash (not a full scan)."""
        grid = getattr(self, "_grid", None)
        if grid is None or getattr(self, "_grid_n", -1) != len(self.nodes):
            grid = self._build_grid()
        ci, cj = int(lat // self.CELL), int(lon // self.CELL)
        best, bd = None, float("inf")
        max_ring = int(max_km / 5.0) + 2
        for ring in range(0, max_ring + 1):
            for i in range(ci - ring, ci + ring + 1):
                for j in range(cj - ring, cj + ring + 1):
                    if max(abs(i - ci), abs(j - cj)) != ring:
                        continue
                    for nid in grid.get((i, j), ()):
                        la, lo = self.nodes[nid]
                        d = haversine_km(lat, lon, la, lo)
                        if d < bd:
                            best, bd = nid, d
            # a node in the next ring is at least `ring * CELL * 111km*cos` away; stop once best is closer than that
            if best is not None and bd <= ring * self.CELL * 100.0:
                break
        return (best, bd) if best is not None and bd <= max_km else (None, bd)

    def components(self) -> list[set]:
        """Connected components (treating all edges as undirected, ignoring closure)."""
        seen, comps = set(), []
        und: dict[str, set] = {}
        for u, lst in self.adj.items():
            for v, _ in lst:
                und.setdefault(u, set()).add(v)
                und.setdefault(v, set()).add(u)
        for n in und:
            if n in seen:
                continue
            stack, comp = [n], set()
            while stack:
                x = stack.pop()
                if x in comp:
                    continue
                comp.add(x)
                stack.extend(und.get(x, ()) - comp)
            seen |= comp
            comps.append(comp)
        return sorted(comps, key=len, reverse=True)

    def open_components(self) -> list[set]:
        """Components when closed edges are removed - shows network fragmentation caused by closures."""
        g2 = RoadGraph()
        for e in self.edges.values():
            if e.status != "closed":
                g2.add_edge(e, self.nodes[e.u], self.nodes[e.v])
        comps = g2.components()
        covered = set().union(*comps) if comps else set()
        # nodes whose every road is closed are cut off: report each as its own component
        comps += [{n} for n in self.nodes if n not in covered]
        return sorted(comps, key=len, reverse=True)
