import "leaflet/dist/leaflet.css";
import { MapContainer, TileLayer } from "react-leaflet";

/*
  Geographic map. The synthetic dataset carries no section/track coordinates,
  so there are no markers to plot — the schematic berth-board on this page is
  the authoritative view. This map is included per the target stack and to show
  where live geometry (PostGIS `geometry` columns on sections/blocks) would
  render once Member 1 exposes it. Tiles load from OpenStreetMap in the browser.
*/
export function NetworkMap() {
  // Centered on the Indian rail heartland (roughly Delhi–Kanpur corridor).
  const center: [number, number] = [27.5, 79.0];
  return (
    <div className="relative h-[360px] overflow-hidden rounded-xl border border-line">
      <MapContainer center={center} zoom={7} className="h-full w-full" scrollWheelZoom={false}>
        <TileLayer
          attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'
          url="https://tile.openstreetmap.org/{z}/{x}/{y}.png"
        />
      </MapContainer>
      <div className="pointer-events-none absolute inset-x-0 bottom-0 z-[500] bg-ink/75 px-4 py-2 text-xs text-white/90 backdrop-blur-sm">
        No section geometry in the synthetic dataset. When PostGIS coordinates are
        available, sections and active blocks render here as overlays.
      </div>
    </div>
  );
}
