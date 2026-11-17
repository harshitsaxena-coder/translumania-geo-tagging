import "@testing-library/jest-dom/vitest";

import { cleanup, configure } from "@testing-library/react";
import { afterEach, beforeEach } from "vitest";

configure({ asyncUtilTimeout: 5000 });
// Screens are tested without the home tour (the user's own "show tours automatically" switch);
// guide.test.tsx covers the tour and the tips.
beforeEach(() => {
  if (typeof localStorage === "undefined") return; // node-environment tests
  localStorage.clear();
  localStorage.setItem("geo.tours.auto", "off");
});
afterEach(() => {
  cleanup();
});
