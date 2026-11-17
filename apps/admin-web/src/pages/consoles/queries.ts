import { unwrap, type components } from "@geo/api-client";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { useGeo } from "@geo/react-session";

export type ConsoleRow = components["schemas"]["AssetRow"];
export type ConsoleDetail = components["schemas"]["AssetDetail"];
export type ConsoleUpdate = components["schemas"]["AssetUpdate"];
export type AuditEntry = components["schemas"]["AuditEntry"];
export type VisitRow = components["schemas"]["VisitRow"];
export type AssetStatus = components["schemas"]["AssetStatus"];
export type MapPoints = components["schemas"]["MapPoints"];

export interface ConsoleFilters {
  q?: string;
  status?: AssetStatus;
  overdue?: boolean;
  tagged?: boolean; // false: waiting for a tag to be fitted (E10-6)
  region?: string;
  hospital_id?: string;
  sort?: string;
  limit: number;
  offset: number;
}

const key = ["consoles"] as const;

export function useConsoles(filters: ConsoleFilters) {
  const { api } = useGeo();
  return useQuery({
    queryKey: [...key, "list", filters],
    queryFn: async ({ signal }) =>
      unwrap(await api.GET("/api/v1/assets", { params: { query: filters }, signal })),
    placeholderData: keepPreviousData,
  });
}

/** Console positions for the map (same filters as the list, no paging). */
export function useConsoleMap(
  filters: Omit<ConsoleFilters, "limit" | "offset" | "sort">,
  enabled = true,
) {
  const { api } = useGeo();
  return useQuery({
    queryKey: [...key, "map", filters],
    queryFn: async ({ signal }) =>
      unwrap(await api.GET("/api/v1/assets/map", { params: { query: filters }, signal })),
    placeholderData: keepPreviousData,
    enabled,
  });
}

export function useConsole(id: string) {
  const { api } = useGeo();
  return useQuery({
    queryKey: [...key, "detail", id],
    queryFn: async ({ signal }) =>
      unwrap(
        await api.GET("/api/v1/assets/{asset_id}", { params: { path: { asset_id: id } }, signal }),
      ),
  });
}

export function useConsoleVisits(id: string, page: number, pageSize: number) {
  const { api } = useGeo();
  return useQuery({
    queryKey: [...key, "visits", id, page],
    queryFn: async ({ signal }) =>
      unwrap(
        await api.GET("/api/v1/assets/{asset_id}/visits", {
          params: {
            path: { asset_id: id },
            query: { limit: pageSize, offset: (page - 1) * pageSize },
          },
          signal,
        }),
      ),
    placeholderData: keepPreviousData,
  });
}

export function useConsoleAudit(id: string, page: number, pageSize: number) {
  const { api } = useGeo();
  return useQuery({
    queryKey: [...key, "audit", id, page],
    queryFn: async ({ signal }) =>
      unwrap(
        await api.GET("/api/v1/assets/{asset_id}/audit", {
          params: {
            path: { asset_id: id },
            query: { limit: pageSize, offset: (page - 1) * pageSize },
          },
          signal,
        }),
      ),
    placeholderData: keepPreviousData,
  });
}

/** Edit or retire: the console, lists, alerts and Overview numbers refresh. */
export function useConsoleChange(id: string) {
  const { api } = useGeo();
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (
      input: { kind: "update"; body: ConsoleUpdate } | { kind: "retire"; reason: string },
    ) =>
      input.kind === "update"
        ? unwrap(
            await api.PATCH("/api/v1/assets/{asset_id}", {
              params: { path: { asset_id: id } },
              body: input.body,
            }),
          )
        : unwrap(
            await api.POST("/api/v1/assets/{asset_id}/retire", {
              params: { path: { asset_id: id } },
              body: { reason: input.reason },
            }),
          ),
    onSuccess: (detail) => {
      client.setQueryData([...key, "detail", id], detail);
      void client.invalidateQueries({ queryKey: key });
      void client.invalidateQueries({ queryKey: ["alerts"] });
      void client.invalidateQueries({ queryKey: ["stats"] });
    },
  });
}

export function useHospitalSearch(q: string) {
  const { api } = useGeo();
  return useQuery({
    queryKey: ["hospitals", "search", q],
    queryFn: async ({ signal }) =>
      unwrap(
        await api.GET("/api/v1/hospitals", {
          params: { query: { q: q || undefined, limit: 20 } },
          signal,
        }),
      ).items,
    placeholderData: keepPreviousData,
  });
}

export const entryMethodShort: Record<VisitRow["entry_method"], string> = {
  NFC: "Tag",
  LABEL_SCAN: "Label scan",
  MANUAL: "Nearby pick / no tag",
  TAG_CODE: "Tag code typed",
};

export const visitStatusMeta: Record<
  VisitRow["status"],
  { label: string; tone: "success" | "warning" | "danger" | "info" }
> = {
  VERIFIED: { label: "Verified", tone: "success" },
  NEEDS_REVIEW: { label: "Needs review", tone: "warning" },
  EXCEPTION: { label: "Exception", tone: "danger" },
  PENDING: { label: "Registered", tone: "info" },
};

export function distanceText(metres: number | null | undefined): string {
  if (metres == null) return "—";
  return metres >= 1000 ? `${(metres / 1000).toFixed(1)} km` : `${Math.round(metres)} m`;
}
