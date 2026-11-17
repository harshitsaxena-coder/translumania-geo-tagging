import { render, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

// A small stand-in for the Maps JavaScript API: records what the component draws.
const drawn = {
  maps: [] as Record<string, unknown>[],
  pins: [] as FakeMarker[],
  circles: [] as Record<string, unknown>[],
  clusters: [] as { markers: FakeMarker[]; bubble: HTMLElement }[],
  infoContent: null as HTMLElement | null,
};
let loadFails = false;

class FakeMarker extends EventTarget {
  map: unknown;
  constructor(public options: Record<string, unknown>) {
    super();
    this.map = options.map;
    drawn.pins.push(this);
  }
}

class FakeBounds {
  empty = true;
  extend() {
    this.empty = false;
  }
  union() {
    this.empty = false;
  }
  isEmpty() {
    return this.empty;
  }
}

const maps = {
  Map: class {
    constructor(_: HTMLElement, options: Record<string, unknown>) {
      drawn.maps.push(options);
    }
    fitBounds() {}
    addListener() {
      return { remove() {} };
    }
    getZoom() {
      return 12;
    }
    setZoom() {}
  },
  Circle: class {
    constructor(options: Record<string, unknown>) {
      drawn.circles.push(options);
    }
    addListener() {}
    getBounds() {
      return new FakeBounds();
    }
    setMap() {}
  },
  InfoWindow: class {
    setContent(content: HTMLElement) {
      drawn.infoContent = content;
    }
    setPosition() {}
    open() {}
    close() {}
  },
};

vi.stubGlobal("google", { maps: { LatLngBounds: FakeBounds } });
vi.mock("@googlemaps/js-api-loader", () => ({
  setOptions: vi.fn(),
  importLibrary: vi.fn(async (name: string) => {
    if (loadFails) throw new Error("network");
    return name === "maps" ? maps : { AdvancedMarkerElement: FakeMarker };
  }),
}));
vi.mock("@googlemaps/markerclusterer", () => ({
  MarkerClusterer: class {
    constructor({
      markers,
      renderer,
    }: {
      markers: FakeMarker[];
      renderer: { render: (c: unknown) => FakeMarker };
    }) {
      const bubble = renderer.render({ count: markers.length, position: {}, markers });
      drawn.clusters.push({ markers, bubble: bubble.options.content as HTMLElement });
    }
    clearMarkers() {}
  },
}));
vi.mock("./mapProvider", () => ({
  googleMapsKey: () => "test-key",
  googleMapId: () => "DEMO_MAP_ID",
  onGoogleAuthFailure: (listener: () => void) => {
    authFailure = listener;
    return () => undefined;
  },
}));
let authFailure: (() => void) | null = null;

const { GoogleConsoleMap } = await import("./GoogleConsoleMap");

const markers = [
  { id: "a", lat: 18.52, lng: 73.85, tone: "success" as const, title: "53941", detail: "Verified" },
  { id: "b", lat: 18.53, lng: 73.86, tone: "danger" as const, title: "47074", detail: "Exception" },
];

beforeEach(() => {
  drawn.maps = [];
  drawn.pins = [];
  drawn.circles = [];
  drawn.clusters = [];
  drawn.infoContent = null;
  loadFails = false;
  authFailure = null;
});

describe("GoogleConsoleMap", () => {
  it("draws status dots and allowed-distance circles on a Google map", async () => {
    render(
      <GoogleConsoleMap
        label="Console"
        markers={markers}
        circles={[{ lat: 18.52, lng: 73.85, radiusM: 100, label: "Allowed distance 100 m" }]}
        onFailure={vi.fn()}
      />,
    );
    await waitFor(() => {
      expect(drawn.pins).toHaveLength(2);
    });
    expect(drawn.maps[0]).toMatchObject({ mapId: "DEMO_MAP_ID", mapTypeControl: true });
    const colours = drawn.pins.map((p) => (p.options.content as HTMLElement).style.background);
    expect(colours).toEqual(["rgb(23, 178, 106)", "rgb(217, 45, 32)"]); // green, red
    expect(drawn.circles[0]).toMatchObject({ radius: 100 });
  });

  it("colours a group of consoles by its most serious status", async () => {
    render(<GoogleConsoleMap label="Consoles" markers={markers} cluster onFailure={vi.fn()} />);
    await waitFor(() => {
      expect(drawn.clusters).toHaveLength(1);
    });
    const { bubble } = drawn.clusters[0]!;
    expect(bubble.textContent).toBe("2");
    expect(bubble.style.background).toBe("rgb(217, 45, 32)"); // an exception inside: red
  });

  it("opens a console from its popup; names can't inject HTML", async () => {
    const onSelect = vi.fn();
    const evil = { ...markers[0]!, id: "x", title: '<img src=x onerror="alert(1)">' };
    render(
      <GoogleConsoleMap
        label="Consoles"
        markers={[evil]}
        onSelect={onSelect}
        onFailure={vi.fn()}
      />,
    );
    await waitFor(() => {
      expect(drawn.pins).toHaveLength(1);
    });
    drawn.pins[0]!.dispatchEvent(new Event("gmp-click"));
    const link = drawn.infoContent!.querySelector("a")!;
    expect(link.textContent).toBe('<img src=x onerror="alert(1)">');
    expect(drawn.infoContent!.querySelector("img")).toBeNull();
    link.click();
    expect(onSelect).toHaveBeenCalledWith("x");
  });

  it("reports failure when Google can't load or refuses the key", async () => {
    // A fresh page: the API is loaded once per page, and earlier tests already loaded it.
    vi.resetModules();
    const { GoogleConsoleMap: FreshMap } = await import("./GoogleConsoleMap");
    loadFails = true;
    const failed = vi.fn();
    render(<FreshMap label="Consoles" markers={markers} onFailure={failed} />);
    await waitFor(() => {
      expect(failed).toHaveBeenCalled();
    });

    loadFails = false;
    const refused = vi.fn();
    render(<FreshMap label="Consoles" markers={markers} onFailure={refused} />);
    await waitFor(() => {
      expect(authFailure).not.toBeNull();
    });
    authFailure!();
    expect(refused).toHaveBeenCalled();
  });
});
