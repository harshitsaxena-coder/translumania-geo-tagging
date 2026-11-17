import { SearchOutlined } from "@ant-design/icons";
import { assetStatusMeta, formatRelative } from "@geo/ui";
import { Badge, Card, Input, Segmented, Select, Space, Table, Tag } from "antd";
import type { TableProps } from "antd";
import type { SortOrder } from "antd/es/table/interface";
import { useEffect, useEffectEvent, useMemo, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";

import { ExportButton } from "../../components/ExportButton";
import { EmptyText, LoadError } from "../../components/states";
import { ToneTag } from "../../components/ToneTag";
import { LazyConsoleMap } from "../../components/map/LazyMap";
import { consoleMarkers } from "../../components/map/markers";
import { useDebouncedValue } from "../../lib/useDebouncedValue";
import {
  useConsoleMap,
  useConsoles,
  type AssetStatus,
  type ConsoleFilters,
  type ConsoleRow,
} from "./queries";

const PAGE_SIZE = 25;

const STATUS_OPTIONS = [
  { value: "", label: "In service (any status)" },
  ...(["PENDING_VERIFICATION", "VERIFIED", "NEEDS_REVIEW", "EXCEPTION", "RETIRED"] as const).map(
    (value) => ({ value, label: assetStatusMeta[value].label }),
  ),
];
const TAG_OPTIONS = [
  { value: "", label: "Any tag" },
  { value: "false", label: "Waiting for a tag" },
  { value: "true", label: "Has a tag" },
];
const OVERDUE_OPTIONS = [
  { value: "", label: "Any last visit" },
  { value: "true", label: "Overdue only" },
  { value: "false", label: "Visited recently" },
];
// Table column key → API sort field.
const SORT_FIELDS: Record<string, string> = {
  serial: "serial",
  hospital: "hospital",
  status: "status",
  last_verified: "last_verified",
  alerts: "alerts",
};

/** Consoles (E12-7): every console with its status, filters kept in the URL (shareable). */
export default function ConsolesPage() {
  const [params, setParams] = useSearchParams();
  const [search, setSearch] = useState(params.get("q") ?? "");
  const q = useDebouncedValue(search.trim(), 300);
  const status = params.get("status") ?? "";
  const overdue = params.get("overdue") ?? "";
  const tagged = params.get("tagged") ?? "";
  const sort = params.get("sort") ?? "serial";
  const page = Number(params.get("page") ?? "1") || 1;
  const view = params.get("view") === "map" ? "map" : "list";
  const navigate = useNavigate();

  const update = (changes: Record<string, string | null>, resetPage = true) => {
    setParams(
      (prev) => {
        const next = new URLSearchParams(prev);
        for (const [k, v] of Object.entries(changes)) {
          if (v) next.set(k, v);
          else next.delete(k);
        }
        if (resetPage) next.delete("page");
        return next;
      },
      { replace: true },
    );
  };

  // The debounced search goes into the URL too (shareable views).
  const syncSearch = useEffectEvent((value: string) => {
    if ((params.get("q") ?? "") !== value) update({ q: value || null });
  });
  useEffect(() => {
    syncSearch(q);
  }, [q]);

  const filters = useMemo<ConsoleFilters>(
    () => ({
      q: q || undefined,
      status: (status || undefined) as AssetStatus | undefined,
      overdue: overdue === "" ? undefined : overdue === "true",
      tagged: tagged === "" ? undefined : tagged === "true",
      sort,
      limit: PAGE_SIZE,
      offset: (page - 1) * PAGE_SIZE,
    }),
    [q, status, overdue, tagged, sort, page],
  );
  const { data, isLoading, isFetching, error, refetch } = useConsoles(filters);
  const mapFilters = useMemo(
    () => ({
      q: filters.q,
      status: filters.status,
      overdue: filters.overdue,
      tagged: filters.tagged,
    }),
    [filters.q, filters.status, filters.overdue, filters.tagged],
  );
  const map = useConsoleMap(mapFilters, view === "map");

  const sortOrder = (column: string): SortOrder | undefined =>
    sort.replace("-", "") === SORT_FIELDS[column]
      ? sort.startsWith("-")
        ? "descend"
        : "ascend"
      : undefined;

  const columns: TableProps<ConsoleRow>["columns"] = [
    {
      title: "Serial",
      key: "serial",
      sorter: true,
      sortOrder: sortOrder("serial"),
      render: (_, c) => (
        <div>
          <Link to={`/consoles/${c.id}`} className="mono strong-link">
            {c.serial_number}
          </Link>
          <div className="muted-small">{c.ref_number ?? c.model ?? "—"}</div>
        </div>
      ),
    },
    {
      title: "Hospital",
      key: "hospital",
      sorter: true,
      sortOrder: sortOrder("hospital"),
      render: (_, c) =>
        c.hospital ? (
          <div>
            <div>{c.hospital.name}</div>
            <div className="muted-small">
              {[c.hospital.city, c.floor && `Floor ${c.floor}`, c.room].filter(Boolean).join(" · ")}
            </div>
          </div>
        ) : (
          "—"
        ),
    },
    {
      title: "Status",
      key: "status",
      sorter: true,
      sortOrder: sortOrder("status"),
      width: 150,
      render: (_, c) => (
        <ToneTag tone={assetStatusMeta[c.status].tone}>{assetStatusMeta[c.status].label}</ToneTag>
      ),
    },
    {
      title: "Last verified",
      key: "last_verified",
      sorter: true,
      sortOrder: sortOrder("last_verified"),
      width: 170,
      responsive: ["md"],
      render: (_, c) => (
        <Space size={6} wrap>
          <span>{c.last_verified_at ? formatRelative(c.last_verified_at) : "Never"}</span>
          {c.overdue && <Tag color="orange">Overdue</Tag>}
        </Space>
      ),
    },
    {
      title: "Alerts",
      key: "alerts",
      sorter: true,
      sortOrder: sortOrder("alerts"),
      width: 100,
      align: "center",
      render: (_, c) =>
        c.open_alerts > 0 ? (
          <Link to={`/alerts?q=${encodeURIComponent(c.serial_number)}`} title="Open alerts">
            <Badge count={c.open_alerts} color="#DC6803" />
          </Link>
        ) : (
          <span className="muted-small">—</span>
        ),
    },
    {
      title: "Tag",
      dataIndex: "tag_code",
      width: 110,
      responsive: ["lg"],
      render: (v: string | null, c) =>
        v ? (
          <span className="mono">{v}</span>
        ) : c.status === "RETIRED" ? (
          "—"
        ) : (
          <Tag color="orange">To fit</Tag>
        ),
    },
  ];

  return (
    <div className="page">
      <header className="page-header">
        <div>
          <h1>Consoles</h1>
          <p>Every registered console, where it is, and when it was last verified.</p>
        </div>
        <ExportButton request={{ kind: "consoles", query: filters }} />
      </header>

      <Card styles={{ body: { padding: 0 } }}>
        <Space wrap style={{ padding: 16 }}>
          <Input
            aria-label="Search consoles"
            allowClear
            prefix={<SearchOutlined style={{ color: "#667085" }} />}
            placeholder="Serial, hospital or city"
            value={search}
            maxLength={100}
            onChange={(e) => setSearch(e.target.value)}
            style={{ width: 260 }}
          />
          <Select
            aria-label="Filter by status"
            value={status}
            options={STATUS_OPTIONS}
            onChange={(v: string) => update({ status: v || null })}
            style={{ width: 200 }}
          />
          <Segmented
            aria-label="View"
            value={view}
            options={[
              { value: "list", label: "List" },
              { value: "map", label: "Map" },
            ]}
            onChange={(v) => update({ view: v === "map" ? "map" : null }, false)}
          />
          <Select
            aria-label="Filter by last visit"
            value={overdue}
            options={OVERDUE_OPTIONS}
            onChange={(v: string) => update({ overdue: v || null })}
            style={{ width: 170 }}
          />
          <Select
            aria-label="Filter by tag"
            value={tagged}
            options={TAG_OPTIONS}
            onChange={(v: string) => update({ tagged: v || null })}
            style={{ width: 170 }}
          />
        </Space>
        {error && <LoadError error={error} onRetry={refetch} style={{ margin: "0 16px 16px" }} />}
        {view === "map" ? (
          <div style={{ padding: "0 16px 16px" }}>
            <p className="muted-small" aria-live="polite">
              {map.data
                ? `${map.data.items.length} console${map.data.items.length === 1 ? "" : "s"} with a recorded position${map.data.truncated ? ` (first ${map.data.items.length} of ${map.data.total}: narrow the filters)` : ""}.`
                : "Loading map…"}
            </p>
            <LazyConsoleMap
              label="Map of the consoles matching the filters"
              markers={consoleMarkers(map.data?.items ?? [])}
              cluster
              height={560}
              onSelect={(id) => void navigate(`/consoles/${id}`)}
            />
          </div>
        ) : (
          <Table<ConsoleRow>
            rowKey="id"
            columns={columns}
            dataSource={data?.items ?? []}
            loading={isLoading || isFetching}
            onChange={(pagination, _f, sorter) => {
              const s = Array.isArray(sorter) ? sorter[0] : sorter;
              const field = s?.columnKey ? SORT_FIELDS[String(s.columnKey)] : undefined;
              const nextSort =
                field && s?.order ? `${s.order === "descend" ? "-" : ""}${field}` : null;
              if ((nextSort ?? "serial") !== sort) update({ sort: nextSort });
              else update({ page: String(pagination.current ?? 1) }, false);
            }}
            pagination={{
              current: page,
              pageSize: PAGE_SIZE,
              total: data?.total ?? 0,
              showSizeChanger: false,
            }}
            locale={{
              emptyText: (
                <EmptyText
                  filtered={Boolean(q || status || overdue || tagged)}
                  onClear={() => {
                    setSearch("");
                    update({ q: null, status: null, overdue: null, tagged: null });
                  }}
                  filteredText="No consoles match these filters"
                  emptyText="No consoles yet"
                />
              ),
            }}
          />
        )}
      </Card>
    </div>
  );
}
