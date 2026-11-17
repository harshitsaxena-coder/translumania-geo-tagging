import { unwrap, type components } from "@geo/api-client";
import { keepPreviousData, useQuery } from "@tanstack/react-query";

import { useGeo } from "@geo/react-session";

export type VisitRow = components["schemas"]["VisitRow"];
export type EngineerActivity = components["schemas"]["EngineerActivity"];
export type OverviewStats = components["schemas"]["OverviewStats"];

export interface VisitFilters {
  status?: VisitRow["status"];
  type?: VisitRow["type"];
  entry_method?: VisitRow["entry_method"];
  user_id?: string;
  date_from?: string;
  date_to?: string;
  sort?: string;
  limit: number;
  offset: number;
}

export function useVisits(filters: VisitFilters) {
  const { api } = useGeo();
  return useQuery({
    queryKey: ["visits", "list", filters],
    queryFn: async ({ signal }) =>
      unwrap(await api.GET("/api/v1/visits", { params: { query: filters }, signal })),
    placeholderData: keepPreviousData,
  });
}

export function useEngineerActivity(days: number) {
  const { api } = useGeo();
  return useQuery({
    queryKey: ["stats", "engineers", days],
    queryFn: async ({ signal }) =>
      unwrap(await api.GET("/api/v1/stats/engineers", { params: { query: { days } }, signal })),
  });
}

export function useOverviewStats() {
  const { api } = useGeo();
  return useQuery({
    queryKey: ["stats", "overview"],
    queryFn: async ({ signal }) => unwrap(await api.GET("/api/v1/stats/overview", { signal })),
    refetchInterval: 60_000,
  });
}
