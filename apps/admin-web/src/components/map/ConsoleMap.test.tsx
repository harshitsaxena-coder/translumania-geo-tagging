import { render, waitFor } from "@testing-library/react";
import L from "leaflet";
import { describe, expect, it, vi } from "vitest";

// The tile renderer draws on a canvas (absent in jsdom); everything else is real Leaflet.
const basemapOptions: unknown[] = [];
vi.mock("protomaps-leaflet", () => ({
  leafletLayer: (options: { attribution?: string }) => {
    basemapOptions.push(options);
    return L.gridLayer({ attribution: options.attribution });
  },
}));

const { ConsoleMap, TILES_URL } = await import("./ConsoleMap");

const markers = [
  { id: "a", lat: 18.52, lng: 73.85, tone: "success" as const, title: "53941", detail: "Verified" },
  { id: "b", lat: 18.53, lng: 73.86, tone: "danger" as const, title: "47074", detail: "Exception" },
];

describe("ConsoleMap", () => {
  it("uses our own tiles with the OpenStreetMap credit", () => {
    const { container } = render(<ConsoleMap label="Consoles" markers={markers} />);
    expect(basemapOptions.at(-1)).toMatchObject({ url: TILES_URL, maxDataZoom: 14 });
    expect(TILES_URL).toBe("/tiles/basemap.pmtiles"); // same origin: no third-party requests
    const credit = container.querySelector(".leaflet-control-attribution");
    expect(credit).toHaveTextContent("OpenStreetMap contributors");
    expect(credit?.textContent.match(/OpenStreetMap/g)).toHaveLength(1); // shown once
  });

  it("draws one dot per console and one circle per allowed distance", () => {
    const { container } = render(
      <ConsoleMap
        label="Console"
        markers={markers}
        circles={[{ lat: 18.52, lng: 73.85, radiusM: 100, label: "Allowed distance 100 m" }]}
      />,
    );
    // Leaflet renders circle markers and circles as interactive SVG paths.
    expect(container.querySelectorAll("path.leaflet-interactive")).toHaveLength(3);
    const fills = [...container.querySelectorAll("path.leaflet-interactive")].map((p) =>
      p.getAttribute("fill"),
    );
    expect(fills).toContain("#17B26A"); // verified = green
    expect(fills).toContain("#D92D20"); // exception = red
  });

  it("opens a console from its popup, and names can't inject HTML", async () => {
    const onSelect = vi.fn();
    const evil = { ...markers[0]!, id: "x", title: '<img src=x onerror="alert(1)">' };
    const { container } = render(
      <ConsoleMap label="Consoles" markers={[evil]} onSelect={onSelect} />,
    );
    const dot = container.querySelector("path.leaflet-interactive")!;
    dot.dispatchEvent(new MouseEvent("click", { bubbles: true }));
    const link = await waitFor(() => {
      const a = container.querySelector(".map-popup a");
      expect(a).not.toBeNull();
      return a as HTMLAnchorElement;
    });
    expect(link.textContent).toBe('<img src=x onerror="alert(1)">');
    expect(container.querySelector(".map-popup img")).toBeNull();
    link.click();
    expect(onSelect).toHaveBeenCalledWith("x");
  });

  it("is a labelled region for screen readers", () => {
    const { getByRole } = render(<ConsoleMap label="Map of consoles" markers={[]} />);
    expect(getByRole("region", { name: "Map of consoles" })).toBeInTheDocument();
  });
});
