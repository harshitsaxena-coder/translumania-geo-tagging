import type { GeoApi } from "@geo/api-client";
import { createContext } from "react";

export const ApiContext = createContext<GeoApi | null>(null);
