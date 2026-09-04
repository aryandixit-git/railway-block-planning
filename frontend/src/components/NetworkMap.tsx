import "leaflet/dist/leaflet.css";
import { useEffect } from "react";
import { MapContainer, Polyline, TileLayer, Tooltip, useMap } from "react-leaflet";
import { LatLngBounds } from "leaflet";

import type { Section } from "../lib/types";

/*
 Geographic map. Sections now carry real WGS84 LINESTRING geometry (PostGIS
 `geometry` column, served as GeoJSON via ST_AsGeoJSON). Each section with
 geometry is drawn as a polyline over OpenStreetMap tiles; the map frames the
 drawn corridors. If no section has geometry (e.g. an un-seeded DB), we fall
 back to the placeholder overlay so the page still renders gracefully.
*/

// Distinct colors per corridor so overlapping sections stay legible.
const LINE_COLORS = ["#2563eb", "#dc2626", "#059669", "#d97706", "#7c3aed"];

// GeoJSON is [lon, lat]; Leaflet wants [lat, lon].
function toLatLng(coords: [number, number][]): [number, number][] {
  return coords.map(([lon, lat]) => [lat, lon]);
}

function FitBounds({ sections }: { sections: Section[] }) {
  const map = useMap();
  useEffect(() => {
    const pts: [number, number][] = [];
    for (const s of sections) {
      if (s.geometry?.coordinates?.length) pts.push(...toLatLng(s.geometry.coordinates));
    }
    if (pts.length) {
      map.fitBounds(new LatLngBounds(pts), { padding: [32, 32] });
    }
  }, [map, sections]);
  return null;
}

export function NetworkMap({ sections = [] }: { sections?: Section[] }) {
  const withGeo = sections.filter((s) => s.geometry?.coordinates?.length);
  // Centered on the Indian rail heartland (roughly Delhi–Kanpur corridor).
  const center: [number, number] = [27.5, 79.0];
  return (
    /*
      `isolate` is load-bearing: Leaflet stamps z-index 400 on its panes, 800 on
      controls and 1000 on the corner containers. Without a stacking context here
      those values compete in the root context and paint the map straight over any
      overlay above it — dialogs sit at z-50 and toasts at z-60. Isolating keeps
      Leaflet's internal layering intact but contained.
    */
    <div className="relative isolate h-full w-full overflow-hidden">
      <MapContainer center={center} zoom={7} className="h-full w-full" scrollWheelZoom={false}>
        <TileLayer
          attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'
          url="https://tile.openstreetmap.org/{z}/{x}/{y}.png"
        />
        {withGeo.map((s, i) => (
          <Polyline
            key={s.section_id}
            positions={toLatLng(s.geometry!.coordinates)}
            pathOptions={{ color: LINE_COLORS[i % LINE_COLORS.length], weight: 5, opacity: 0.85 }}
          >
            <Tooltip sticky>{s.name}</Tooltip>
          </Polyline>
        ))}
        {withGeo.length > 0 && <FitBounds sections={withGeo} />}
      </MapContainer>
      {withGeo.length === 0 && (
        <div className="pointer-events-none absolute inset-x-0 bottom-0 z-[500] bg-slate-200 dark:bg-slate-800 px-4 py-2 text-xs text-slate-800 dark:text-slate-200">
          No section geometry in the current dataset. Seed the database to render
          section corridors here as PostGIS overlays.
        </div>
      )}
    </div>
  );
}
