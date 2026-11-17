import type { GeoApi } from "@geo/api-client";
import type { ReactNode } from "react";

import { ApiContext } from "./context";

export function ApiProvider({ value, children }: { value: GeoApi; children: ReactNode }) {
  return <ApiContext value={value}>{children}</ApiContext>;
}
