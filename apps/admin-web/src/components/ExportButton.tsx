import { DownloadOutlined } from "@ant-design/icons";
import { errorMessage, unwrap, type paths } from "@geo/api-client";
import { useGeo } from "@geo/react-session";
import { useMutation } from "@tanstack/react-query";
import { App, Button } from "antd";

type ExportPath =
  "/api/v1/exports/consoles.csv" | "/api/v1/exports/visits.csv" | "/api/v1/exports/alerts.csv";
type Query<P extends ExportPath> = NonNullable<paths[P]["get"]["parameters"]["query"]>;

/** Which list to export, with that list's current filters (the file has the same rows). */
export type ExportRequest =
  | { kind: "consoles"; query: Query<"/api/v1/exports/consoles.csv"> }
  | { kind: "visits"; query: Query<"/api/v1/exports/visits.csv"> }
  | { kind: "alerts"; query: Query<"/api/v1/exports/alerts.csv"> };

const PAGING = new Set(["limit", "offset"]);

/**
 * The list's filters without its page (the file has every matching row) and without empty
 * values, so the audit trail records only what was really applied.
 */
function used<T extends object>(query: T): T {
  return Object.fromEntries(
    Object.entries(query).filter(
      ([k, v]) => !PAGING.has(k) && v !== undefined && v !== null && v !== "",
    ),
  ) as T;
}

function fileName(response: Response, kind: string): string {
  const match = /filename="([\w.-]+)"/.exec(response.headers.get("Content-Disposition") ?? "");
  return match?.[1] ?? `${kind}.csv`;
}

/** Hands the file to the browser's download (the sign-in token never appears in a link). */
function save(blob: Blob, name: string) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  document.body.append(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}

/** "Download CSV" (E12-4 / E12-13): exports exactly the rows the list's filters show. */
export function ExportButton({ request }: { request: ExportRequest }) {
  const { api } = useGeo();
  const { message } = App.useApp();
  const download = useMutation({
    mutationFn: async () => {
      const result =
        request.kind === "consoles"
          ? await api.GET("/api/v1/exports/consoles.csv", {
              params: { query: used(request.query) },
              parseAs: "blob",
            })
          : request.kind === "visits"
            ? await api.GET("/api/v1/exports/visits.csv", {
                params: { query: used(request.query) },
                parseAs: "blob",
              })
            : await api.GET("/api/v1/exports/alerts.csv", {
                params: { query: used(request.query) },
                parseAs: "blob",
              });
      const blob = unwrap(result);
      save(blob, fileName(result.response, request.kind));
      return Number(result.response.headers.get("X-Export-Rows") ?? 0);
    },
    onSuccess: (rows) => {
      void message.success(
        `Downloaded ${rows.toLocaleString("en-IN")} row${rows === 1 ? "" : "s"}`,
      );
    },
    onError: (error) => {
      void message.error(errorMessage(error));
    },
  });
  return (
    <Button
      data-tour="export"
      icon={<DownloadOutlined />}
      loading={download.isPending}
      onClick={() => {
        download.mutate();
      }}
    >
      Download CSV
    </Button>
  );
}
