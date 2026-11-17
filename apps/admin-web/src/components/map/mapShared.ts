/**
 * What every dashboard map shares (E13-3, E13-4): marker and circle shapes, status colours and the
 * popup builder. No map library here, so the Google and OpenStreetMap versions load only their own.
 */
import { tones, type Tone } from "@geo/ui";

export const INDIA_CENTRE = { lat: 21.0, lng: 78.5 };

export interface MapMarker {
  id: string;
  lat: number;
  lng: number;
  tone: Tone | "navy";
  /** Bold first line of the popup (e.g. the serial). */
  title: string;
  /** Second line (e.g. hospital, outcome, time). */
  detail?: string;
  /** Larger dot, drawn above the others (e.g. the console's recorded position). */
  emphasis?: boolean;
}

export interface MapCircle {
  lat: number;
  lng: number;
  radiusM: number;
  label: string;
}

export const colour = (tone: MapMarker["tone"]) => (tone === "navy" ? "#0A1628" : tones[tone].dot);

export function popupContent(marker: MapMarker, onSelect?: (id: string) => void): HTMLElement {
  // Built from text nodes, never HTML strings: serials and names can't inject markup.
  const box = document.createElement("div");
  box.className = "map-popup";
  const title = document.createElement(onSelect ? "a" : "strong");
  title.textContent = marker.title;
  if (onSelect && title instanceof HTMLAnchorElement) {
    title.href = "#";
    title.addEventListener("click", (event) => {
      event.preventDefault();
      onSelect(marker.id);
    });
  }
  box.append(title);
  if (marker.detail) {
    const detail = document.createElement("div");
    detail.textContent = marker.detail;
    box.append(detail);
  }
  return box;
}

/** Worst first: a group of consoles takes the colour of its most serious status. */
const SEVERITY: MapMarker["tone"][] = ["danger", "warning", "info", "navy", "success", "neutral"];

export function worstTone(list: MapMarker["tone"][]): MapMarker["tone"] {
  return SEVERITY.find((tone) => list.includes(tone)) ?? "neutral";
}
