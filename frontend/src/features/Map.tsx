import "leaflet/dist/leaflet.css";
import type { Map as LeafletMap, LayerGroup } from "leaflet";
import { useEffect, useRef, useState } from "react";

export type Pin = { id: string; latitude: number; longitude: number; label: string };
const TILES = import.meta.env.VITE_TILE_URL ?? "https://tile.openstreetmap.org/{z}/{x}/{y}.png";

/** OpenStreetMap. The map library is only loaded when a map is shown. */
export function SalonMap({ pins, here, onPick, selected }: { pins: Pin[]; here?: { latitude: number; longitude: number; km: number } | null; onPick?: (id: string) => void; selected?: string }) {
  const box = useRef<HTMLDivElement>(null);
  const [tools, setTools] = useState<{ map: LeafletMap; layer: LayerGroup; L: typeof import("leaflet") } | null>(null);
  const pick = useRef(onPick);
  pick.current = onPick;
  useEffect(() => {
    let map: LeafletMap | null = null, gone = false;
    void import("leaflet").then((loaded) => {
      if (gone || !box.current) return;
      const L = (loaded as unknown as { default?: typeof loaded }).default ?? loaded;
      map = L.map(box.current, { scrollWheelZoom: false }).setView([25, 45], 2);
      L.tileLayer(TILES, { maxZoom: 19, attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>' }).addTo(map);
      setTools({ map, layer: L.layerGroup().addTo(map), L });
    });
    return () => { gone = true; map?.remove(); };
  }, []);
  const shape = JSON.stringify([pins, here]);
  useEffect(() => {
    if (!tools) return;
    const { map, layer, L } = tools;
    layer.clearLayers();
    for (const pin of pins) {
      const text = document.createElement("span"); // plain text: names come from salons
      text.textContent = pin.label;
      L.circleMarker([pin.latitude, pin.longitude], { radius: 10, weight: 3, color: "#fff", fillColor: pin.id === selected ? "#b45309" : "#245b78", fillOpacity: 1 })
        .bindTooltip(text).on("click", () => pick.current?.(pin.id)).addTo(layer);
    }
    if (here) {
      L.circle([here.latitude, here.longitude], { radius: here.km * 1000, weight: 1, color: "#245b78", fillOpacity: 0.05, interactive: false }).addTo(layer);
      L.circleMarker([here.latitude, here.longitude], { radius: 6, weight: 2, color: "#fff", fillColor: "#b42318", fillOpacity: 1, interactive: false }).addTo(layer);
    }
  }, [tools, shape, selected]);
  useEffect(() => {
    if (!tools) return;
    const { map, L } = tools;
    const points = pins.map((pin) => [pin.latitude, pin.longitude] as [number, number]);
    if (here) map.fitBounds(L.latLng(here.latitude, here.longitude).toBounds(here.km * 2000));
    else if (points.length === 1) map.setView(points[0], 15);
    else if (points.length) map.fitBounds(points, { padding: [40, 40], maxZoom: 15 });
  }, [tools, shape]);
  return <div className="map" ref={box} role="region" aria-label="Map" />;
}
