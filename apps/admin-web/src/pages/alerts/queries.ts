import { unwrap, type components } from "@geo/api-client";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import type { Tone } from "@geo/ui";

import { useGeo } from "@geo/react-session";

export type Alert = components["schemas"]["AlertOut"];
export type AlertDetail = components["schemas"]["AlertDetail"];
export type AlertType = components["schemas"]["AlertType"];
export type AlertSeverity = components["schemas"]["AlertSeverity"];
export type AlertStatus = components["schemas"]["AlertStatus"];
export type AlertAction = AlertDetail["actions"][number];
export type ResolveAction = "none" | "accept_change" | "approve_relocation";

export interface AlertFilters {
  status?: AlertStatus;
  open_only: boolean;
  type?: AlertType;
  severity?: AlertSeverity;
  q?: string;
  limit: number;
  offset: number;
}

const alertsKey = ["alerts"] as const;

export function useAlerts(filters: AlertFilters) {
  const { api } = useGeo();
  return useQuery({
    queryKey: [...alertsKey, "list", filters],
    queryFn: async ({ signal }) =>
      unwrap(await api.GET("/api/v1/alerts", { params: { query: filters }, signal })),
    placeholderData: keepPreviousData,
  });
}

export function useAlert(id: string | null) {
  const { api } = useGeo();
  return useQuery({
    queryKey: [...alertsKey, "detail", id],
    queryFn: async ({ signal }) =>
      unwrap(
        await api.GET("/api/v1/alerts/{alert_id}", {
          params: { path: { alert_id: id ?? "" } },
          signal,
        }),
      ),
    enabled: id !== null,
  });
}

/** Open-alert counts for the sidebar badge and the Overview tile (refreshed every minute). */
export function useAlertSummary() {
  const { api } = useGeo();
  return useQuery({
    queryKey: [...alertsKey, "summary"],
    queryFn: async ({ signal }) => unwrap(await api.GET("/api/v1/alerts/summary", { signal })),
    refetchInterval: 60_000,
  });
}

/** Every alert action returns the updated alert; lists, counts and consoles refresh. */
export function useAlertAction() {
  const { api } = useGeo();
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (
      input:
        | { id: string; kind: "acknowledge" }
        | { id: string; kind: "assign"; assigneeId: string | null }
        | { id: string; kind: "resolve"; note: string; action: ResolveAction }
        | { id: string; kind: "dismiss"; note: string },
    ) => {
      const path = { params: { path: { alert_id: input.id } } };
      switch (input.kind) {
        case "acknowledge":
          return unwrap(await api.POST("/api/v1/alerts/{alert_id}/acknowledge", path));
        case "assign":
          return unwrap(
            await api.POST("/api/v1/alerts/{alert_id}/assign", {
              ...path,
              body: { assignee_id: input.assigneeId },
            }),
          );
        case "resolve":
          return unwrap(
            await api.POST("/api/v1/alerts/{alert_id}/resolve", {
              ...path,
              body: { note: input.note, action: input.action },
            }),
          );
        case "dismiss":
          return unwrap(
            await api.POST("/api/v1/alerts/{alert_id}/dismiss", {
              ...path,
              body: { note: input.note },
            }),
          );
      }
    },
    onSuccess: (detail) => {
      client.setQueryData([...alertsKey, "detail", detail.id], detail);
      void client.invalidateQueries({ queryKey: alertsKey });
      void client.invalidateQueries({ queryKey: ["tags"] });
    },
  });
}

export const alertTypeLabel: Record<AlertType, string> = {
  LOCATION_MISMATCH: "Location",
  DATA_MISMATCH: "Details",
  IMAGE_ISSUE: "Photo",
  MULTIPLE_ANOMALIES: "Repeated problems",
  OVERDUE_VISIT: "Overdue",
  TAG_REPLACEMENT: "Tag",
  CONDITION_REPORTED: "Condition",
};

export const severityMeta: Record<AlertSeverity, { label: string; tone: Tone }> = {
  EXCEPTION: { label: "Exception", tone: "danger" },
  REVIEW: { label: "Needs review", tone: "warning" },
};

export const statusMeta: Record<AlertStatus, { label: string; tone: Tone }> = {
  OPEN: { label: "Open", tone: "info" },
  ACKNOWLEDGED: { label: "Acknowledged", tone: "neutral" },
  RESOLVED: { label: "Resolved", tone: "success" },
  DISMISSED: { label: "Dismissed", tone: "neutral" },
};

export const entryMethodLabel: Record<string, string> = {
  NFC: "Tag tap",
  LABEL_SCAN: "Label scan (tag not used)",
  MANUAL: "Chosen from the nearby list",
};
