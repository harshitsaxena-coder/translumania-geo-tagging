import { unwrap, type components } from "@geo/api-client";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import type { Tone } from "@geo/ui";

import { useGeo } from "@geo/react-session";

export type Tag = components["schemas"]["TagOut"];
export type TagStatus = components["schemas"]["TagStatus"];
export type TagBatch = components["schemas"]["TagBatchOut"];

export interface TagFilters {
  q?: string;
  status?: TagStatus;
  limit: number;
  offset: number;
}

const tagsKey = ["tags"] as const;

export function useTags(filters: TagFilters, enabled = true) {
  const { api } = useGeo();
  return useQuery({
    queryKey: [...tagsKey, filters],
    queryFn: async ({ signal }) =>
      unwrap(await api.GET("/api/v1/tags", { params: { query: filters }, signal })),
    placeholderData: keepPreviousData,
    enabled,
  });
}

/** Creates tags. The response holds the only copy of the tag URLs: never cache or refetch it. */
export function useCreateTagBatch() {
  const { api } = useGeo();
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (count: number) =>
      unwrap(await api.POST("/api/v1/tags/batches", { body: { count } })),
    onSuccess: () => client.invalidateQueries({ queryKey: tagsKey }),
  });
}

export function useRevokeTag() {
  const { api } = useGeo();
  const client = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, reason }: { id: string; reason: string }) =>
      unwrap(
        await api.POST("/api/v1/tags/{tag_id}/revoke", {
          params: { path: { tag_id: id } },
          body: { reason },
        }),
      ),
    onSuccess: () => client.invalidateQueries({ queryKey: tagsKey }),
  });
}

/** Fit an unassigned tag to a console that has none (e.g. registered without a tag, E10-6). */
export function useAssignTag() {
  const { api } = useGeo();
  const client = useQueryClient();
  return useMutation({
    mutationFn: async ({ tagId, assetId }: { tagId: string; assetId: string }) =>
      unwrap(
        await api.POST("/api/v1/tags/{tag_id}/assign", {
          params: { path: { tag_id: tagId } },
          body: { asset_id: assetId },
        }),
      ),
    onSuccess: async () => {
      await Promise.all([
        client.invalidateQueries({ queryKey: tagsKey }),
        client.invalidateQueries({ queryKey: ["consoles"] }),
      ]);
    },
  });
}

export function useReplaceTag() {
  const { api } = useGeo();
  const client = useQueryClient();
  return useMutation({
    mutationFn: async ({
      id,
      newTagId,
      reason,
    }: {
      id: string;
      newTagId: string;
      reason: string;
    }) =>
      unwrap(
        await api.POST("/api/v1/tags/{tag_id}/replace", {
          params: { path: { tag_id: id } },
          body: { new_tag_id: newTagId, reason },
        }),
      ),
    onSuccess: () => client.invalidateQueries({ queryKey: tagsKey }),
  });
}

/** code,url rows for NXP TagWriter / the tag-writing guide. */
export function batchCsv(batch: TagBatch): string {
  return ["code,url", ...batch.tags.map((t) => `${t.code},${t.url}`)].join("\n") + "\n";
}

export function batchFileName(batch: TagBatch): string {
  return `geo-tags-${batch.first_code}-${batch.last_code}${batch.test_tags ? "-TEST" : ""}.csv`;
}

export const tagStatusMeta: Record<TagStatus, { label: string; tone: Tone }> = {
  UNASSIGNED: { label: "Unassigned", tone: "neutral" },
  ACTIVE: { label: "Active", tone: "success" },
  REVOKED: { label: "Revoked", tone: "danger" },
};
