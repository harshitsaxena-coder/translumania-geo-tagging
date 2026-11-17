import { unwrap, type components, type GeoApi } from "@geo/api-client";
import { useGeo } from "@geo/react-session";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

export type Hospital = components["schemas"]["HospitalOut"];
export type HospitalUpdate = components["schemas"]["HospitalUpdate"];
export type HospitalStatus = components["schemas"]["HospitalStatus"];
export type CheckResult = components["schemas"]["CheckResult"];
export type CheckedRow = components["schemas"]["CheckedRow"];
export type ImportRow = components["schemas"]["ImportRow"];
export type ApplyResult = components["schemas"]["ApplyResult"];
export type GeocodeOut = components["schemas"]["GeocodeOut"];

export interface HospitalFilters {
  q?: string;
  status?: HospitalStatus;
  limit: number;
  offset: number;
}

const key = ["hospitals"] as const;

export function useHospitals(filters: HospitalFilters) {
  const { api } = useGeo();
  return useQuery({
    queryKey: [...key, filters],
    queryFn: async ({ signal }) =>
      unwrap(await api.GET("/api/v1/hospitals", { params: { query: filters }, signal })),
    placeholderData: keepPreviousData,
  });
}

export function useUpdateHospital() {
  const { api } = useGeo();
  const client = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, body }: { id: string; body: HospitalUpdate }) =>
      unwrap(
        await api.PATCH("/api/v1/hospitals/{hospital_id}", {
          params: { path: { hospital_id: id } },
          body,
        }),
      ),
    onSuccess: () => client.invalidateQueries({ queryKey: key }),
  });
}

export function useCheckImport() {
  const { api } = useGeo();
  return useMutation({
    mutationFn: async (csv: string) =>
      unwrap(await api.POST("/api/v1/hospitals/import/check", { body: { csv } })),
  });
}

export function useApplyImport() {
  const { api } = useGeo();
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (rows: ImportRow[]) =>
      unwrap(await api.POST("/api/v1/hospitals/import", { body: { rows } })),
    onSuccess: () => client.invalidateQueries({ queryKey: key }),
  });
}

/** One address lookup (the server spaces requests ≥ 1 s apart and remembers answers). */
export async function geocode(api: GeoApi["api"], query: string, signal?: AbortSignal) {
  return unwrap(await api.POST("/api/v1/hospitals/geocode", { body: { query }, signal }));
}
