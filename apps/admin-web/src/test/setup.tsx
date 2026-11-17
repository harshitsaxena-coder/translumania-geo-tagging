import "@testing-library/jest-dom/vitest";

import { cleanup, configure } from "@testing-library/react";
import { afterEach, beforeEach, vi } from "vitest";

// Ant Design + jsdom renders are slow on a cold start; allow realistic async waits.
configure({ asyncUtilTimeout: 5000 });

// Page tests run without the welcome tour (a user's own "Show tours automatically" switch);
// guide.test.tsx turns it back on.
beforeEach(() => {
  localStorage.clear();
  localStorage.setItem("geo.tours.auto", "off");
});

afterEach(() => {
  cleanup();
});

// jsdom lacks these browser APIs that Ant Design relies on.
Object.defineProperty(window, "matchMedia", {
  writable: true,
  value: vi.fn().mockImplementation((query: string) => ({
    matches: false,
    media: query,
    onchange: null,
    addListener: vi.fn(),
    removeListener: vi.fn(),
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
    dispatchEvent: vi.fn(),
  })),
});

class ResizeObserverStub {
  observe() {}
  unobserve() {}
  disconnect() {}
}
globalThis.ResizeObserver = ResizeObserverStub;
window.getComputedStyle = (
  (original) => (el: Element) =>
    original(el)
)(window.getComputedStyle.bind(window));

// Maps draw on a canvas, which jsdom lacks: page tests get a light stand-in that lists what the
// map would show. The real component is tested in components/map/ConsoleMap.test.tsx.
vi.mock("../components/map/LazyMap", () => ({
  LazyConsoleMap: ({
    label,
    markers,
    circles = [],
    onSelect,
  }: {
    label: string;
    markers: { id: string; title: string; tone: string }[];
    circles?: { radiusM: number }[];
    onSelect?: (id: string) => void;
  }) => (
    <section aria-label={label} data-testid="map">
      <ul>
        {markers.map((m) => (
          <li key={m.id} data-tone={m.tone}>
            <button type="button" onClick={() => onSelect?.(m.id)}>
              {m.title}
            </button>
          </li>
        ))}
      </ul>
      {circles.map((c) => (
        <span key={c.radiusM}>circle {c.radiusM} m</span>
      ))}
    </section>
  ),
}));
