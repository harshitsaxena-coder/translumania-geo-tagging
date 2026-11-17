/** Map marker helpers shared by the Overview, Consoles, console detail and alert maps. */
import { assetStatusMeta } from "@geo/ui";

import type { MapMarker } from "./ConsoleMap";

export interface PositionedConsole {
  id: string;
  serial_number: string;
  status: keyof typeof assetStatusMeta;
  lat: number;
  lng: number;
  hospital_name?: string | null;
  overdue?: boolean;
  open_alerts?: number;
}

export function consoleMarkers(points: PositionedConsole[]): MapMarker[] {
  return points.map((p) => ({
    id: p.id,
    lat: p.lat,
    lng: p.lng,
    tone: assetStatusMeta[p.status].tone,
    title: p.serial_number,
    detail: [
      assetStatusMeta[p.status].label,
      p.hospital_name,
      p.overdue ? "overdue" : null,
      p.open_alerts ? `${p.open_alerts} open alert${p.open_alerts === 1 ? "" : "s"}` : null,
    ]
      .filter(Boolean)
      .join(" · "),
  }));
}
