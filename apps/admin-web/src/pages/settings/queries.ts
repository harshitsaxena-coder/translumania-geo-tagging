import { unwrap, type components } from "@geo/api-client";
import { useGeo } from "@geo/react-session";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

export type Settings = components["schemas"]["SettingsOut"];
export type SettingsUpdate = components["schemas"]["SettingsUpdate"];
export type Section = keyof Omit<Settings, "changes">;

const key = ["settings"] as const;

export function useSettings() {
  const { api } = useGeo();
  return useQuery({
    queryKey: key,
    queryFn: async ({ signal }) => unwrap(await api.GET("/api/v1/settings", { signal })),
  });
}

export function useSaveSettings() {
  const { api } = useGeo();
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (body: SettingsUpdate) => unwrap(await api.PUT("/api/v1/settings", { body })),
    onSuccess: (saved) => {
      client.setQueryData(key, saved);
    },
  });
}
