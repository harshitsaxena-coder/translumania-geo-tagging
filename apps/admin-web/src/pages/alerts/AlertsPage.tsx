import { SearchOutlined } from "@ant-design/icons";
import { formatRelative } from "@geo/ui";
import { Button, Card, Input, Select, Space, Table } from "antd";
import type { TableProps } from "antd";
import { useMemo, useState } from "react";
import { useSearchParams } from "react-router";

import { ExportButton } from "../../components/ExportButton";
import { EmptyText, LoadError } from "../../components/states";
import { useDebouncedValue } from "../../lib/useDebouncedValue";
import { AlertDrawer } from "./AlertDrawer";
import {
  alertTypeLabel,
  severityMeta,
  statusMeta,
  useAlerts,
  type Alert,
  type AlertFilters,
  type AlertSeverity,
  type AlertStatus,
  type AlertType,
} from "./queries";
import { ToneTag } from "../../components/ToneTag";

const PAGE_SIZE = 25;

const STATUS_OPTIONS = [
  { value: "open", label: "Open" },
  { value: "RESOLVED", label: "Resolved" },
  { value: "DISMISSED", label: "Dismissed" },
  { value: "all", label: "All" },
];
const TYPE_OPTIONS = [
  { value: "", label: "Any type" },
  ...(Object.keys(alertTypeLabel) as AlertType[]).map((value) => ({
    value,
    label: alertTypeLabel[value],
  })),
];
const SEVERITY_OPTIONS = [
  { value: "", label: "Any severity" },
  { value: "EXCEPTION", label: "Exception" },
  { value: "REVIEW", label: "Needs review" },
];

/** Alerts inbox (E12-9): exceptions first; a row opens the alert with its evidence. */
export default function AlertsPage() {
  const [params, setParams] = useSearchParams();
  const openId = params.get("alert");
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState("open");
  const [type, setType] = useState("");
  const [severity, setSeverity] = useState("");
  const [page, setPage] = useState(1);
  const q = useDebouncedValue(search.trim(), 300);

  const filters = useMemo<AlertFilters>(
    () => ({
      status: status === "open" || status === "all" ? undefined : (status as AlertStatus),
      open_only: status === "open",
      type: (type || undefined) as AlertType | undefined,
      severity: (severity || undefined) as AlertSeverity | undefined,
      q: q || undefined,
      limit: PAGE_SIZE,
      offset: (page - 1) * PAGE_SIZE,
    }),
    [status, type, severity, q, page],
  );
  const { data, isLoading, isFetching, error, refetch } = useAlerts(filters);

  const open = (id: string | null) => {
    setParams(
      (prev) => {
        const next = new URLSearchParams(prev);
        if (id) next.set("alert", id);
        else next.delete("alert");
        return next;
      },
      { replace: false },
    );
  };
  const resetPage =
    <T,>(set: (v: T) => void) =>
    (v: T) => {
      set(v);
      setPage(1);
    };

  const columns: TableProps<Alert>["columns"] = [
    {
      title: "Severity",
      dataIndex: "severity",
      width: 140,
      render: (s: AlertSeverity) => (
        <ToneTag tone={severityMeta[s].tone}>{severityMeta[s].label}</ToneTag>
      ),
    },
    {
      title: "Alert",
      key: "alert",
      render: (_, a) => (
        <div className="alert-cell">
          <Button
            type="link"
            className="alert-title"
            onClick={(e) => {
              e.stopPropagation(); // the row opens it too
              open(a.id);
            }}
          >
            {a.title}
          </Button>
          <span className="alert-type">{alertTypeLabel[a.type]}</span>
          <div className="alert-message">{a.message}</div>
        </div>
      ),
    },
    {
      title: "Console",
      key: "console",
      responsive: ["md"],
      render: (_, a) =>
        a.asset ? (
          <div>
            <div className="mono">{a.asset.serial_number}</div>
            {a.asset.hospital && (
              <div className="muted-small">
                {a.asset.hospital.name}, {a.asset.hospital.city}
              </div>
            )}
          </div>
        ) : a.subject_user ? (
          <span className="muted-small">Engineer: {a.subject_user.full_name}</span>
        ) : (
          "—"
        ),
    },
    {
      title: "Status",
      dataIndex: "status",
      width: 140,
      render: (s: AlertStatus) => (
        <ToneTag tone={statusMeta[s].tone}>{statusMeta[s].label}</ToneTag>
      ),
    },
    {
      title: "Updated",
      dataIndex: "updated_at",
      width: 140,
      responsive: ["lg"],
      render: (v: string, a) => (
        <span>
          {formatRelative(v)}
          {a.occurrences > 1 && <span className="muted-small"> · {a.occurrences}×</span>}
        </span>
      ),
    },
    {
      title: "Assignee",
      key: "assignee",
      responsive: ["xl"],
      render: (_, a) => a.assignee?.full_name ?? "—",
    },
  ];

  return (
    <div className="page">
      <header className="page-header">
        <div>
          <h1>Alerts</h1>
          <p>Problems found in visits and registrations. Exceptions first.</p>
        </div>
        <ExportButton request={{ kind: "alerts", query: filters }} />
      </header>

      <Card styles={{ body: { padding: 0 } }}>
        <Space wrap style={{ padding: 16 }} data-tour="alert-filters">
          <Input
            aria-label="Search alerts"
            allowClear
            prefix={<SearchOutlined style={{ color: "#667085" }} />}
            placeholder="Search serial or text"
            value={search}
            maxLength={100}
            onChange={(e) => resetPage(setSearch)(e.target.value)}
            style={{ width: 240 }}
          />
          <Select
            aria-label="Filter by status"
            value={status}
            options={STATUS_OPTIONS}
            onChange={resetPage(setStatus)}
            style={{ width: 140 }}
          />
          <Select
            aria-label="Filter by type"
            value={type}
            options={TYPE_OPTIONS}
            onChange={resetPage(setType)}
            style={{ width: 170 }}
          />
          <Select
            aria-label="Filter by severity"
            value={severity}
            options={SEVERITY_OPTIONS}
            onChange={resetPage(setSeverity)}
            style={{ width: 150 }}
          />
        </Space>
        {error && <LoadError error={error} onRetry={refetch} style={{ margin: "0 16px 16px" }} />}
        <div data-tour="alert-list">
          <Table<Alert>
            rowKey="id"
            columns={columns}
            dataSource={data?.items ?? []}
            loading={isLoading || isFetching}
            onRow={(a) => ({ onClick: () => open(a.id), style: { cursor: "pointer" } })}
            pagination={{
              current: page,
              pageSize: PAGE_SIZE,
              total: data?.total ?? 0,
              showSizeChanger: false,
              onChange: setPage,
            }}
            locale={{
              emptyText: (
                <EmptyText
                  filtered={!(status === "open" && !type && !severity && !q)}
                  onClear={() => {
                    setSearch("");
                    setStatus("open");
                    setType("");
                    setSeverity("");
                    setPage(1);
                  }}
                  filteredText="No alerts match these filters"
                  emptyText="No open alerts. Everything checked out."
                />
              ),
            }}
          />
        </div>
      </Card>

      <AlertDrawer id={openId} onClose={() => open(null)} />
    </div>
  );
}
