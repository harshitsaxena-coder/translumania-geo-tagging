import { createContext, useContext } from "react";

import type { TourDefinition, TourId } from "./tours";

export interface Guide {
  tours: TourDefinition[]; // the tours this user can take
  start: (id: TourId) => void;
}

export const GuideContext = createContext<Guide | null>(null);

export function useGuide(): Guide {
  const guide = useContext(GuideContext);
  if (!guide) throw new Error("useGuide must be used inside <GuideProvider>");
  return guide;
}
