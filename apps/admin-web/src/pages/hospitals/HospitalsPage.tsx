import { SearchOutlined, UploadOutlined } from "@ant-design/icons";
import { errorMessage } from "@geo/api-client";
import {
  Alert as Banner,
  App,
  Button,
  Card,
  Input,
  Segmented,
  Select,
  Space,
  Table,
  type TableProps,
} from "antd";
import { useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router";

import { ToneTag } from "../../components/ToneTag";
import { LazyConsoleMap } from "../../components/map/LazyMap";
import type { MapMarker } from "../../components/map/ConsoleMap";
import { useDebouncedValue } from "../../lib/useDebouncedValue";
import { HospitalDrawer } from "./HospitalDrawer";
import { useHospitals, useUpdateHospital, type Hospital, type HospitalStatus } from "./queries";

const PAGE_SIZE = 25;
const MAP_SIZE = 100; // the API's largest page

const STATUS_OPTIONS = [
  { value: "", label: "All hospitals" },
  { value: "PENDING_REVIEW", label: "Pending review" },
  { value: "ACTIVE", label: "Active" },
];

function hospitalMarkers(items: Hospital[]): MapMarker[] {
  return items.flatMap((h): MapMarker[] =>
    h.lat != null && h.lng != null
      ? [
          {
            id: h.id,
            lat: h.lat,
            lng: h.lng,
            tone: h.status === "ACTIVE" ? "info" : "warning",
            title: h.name,
            detail: [h.city, h.status === "ACTIVE" ? null : "pending review"]
              .filter(Boolean)
              .join(" · "),
          },
        ]
      : [],
  );
}

/** Hospitals (E12-12): the client's master list; approve hospitals field staff added. */
export default function HospitalsPage() {
  const [params, setParams] = useSearchParams();
  const status = params.get("status") ?? "";
  const view = params.get("view") === "map" ? "map" : "list";
  const page = Number(params.get("page") ?? "1") || 1;
  const [search, setSearch] = useState(params.get("q") ?? "");
  const q = useDebouncedValue(search.trim(), 300);
  const [editing, setEditing] = useState<Hospital | null>(null);
  const { message } = App.useApp();
  const approve = useUpdateHospital();

  const set = (changes: Record<string, string | null>) => {
    setParams(
      (prev) => {
        const next = new URLSearchParams(prev);
        for (const [k, v] of Object.entries(changes)) {
          if (v) next.set(k, v);
          else next.delete(k);
        }
        return next;
      },
      { replace: true },
    );
  };

  const filters = useMemo(
    () => ({
      q: q || undefined,
      status: (status || undefined) as HospitalStatus | undefined,
      limit: view === "map" ? MAP_SIZE : PAGE_SIZE,
      offset: view === "map" ? 0 : (page - 1) * PAGE_SIZE,
    }),
    [q, status, view, page],
  );
  const { data, isLoading, isFetching, error, refetch } = useHospitals(filters);

  const columns: TableProps<Hospital>["columns"] = [
    {
      title: "Hospital",
      key: "name",
      render: (_, h) => (
        <div>
          <div className="strong">{h.name}</div>
          {h.address && <div className="muted-small">{h.address}</div>}
        </div>
      ),
    },
    { title: "City", dataIndex: "city", width: 140 },
    { title: "Region", dataIndex: "region", width: 110, render: (v: string | null) => v ?? "—" },
    {
      title: "Status",
      dataIndex: "status",
      width: 150,
      render: (v: HospitalStatus) =>
        v === "ACTIVE" ? (
          <ToneTag tone="success">Active</ToneTag>
        ) : (
          <ToneTag tone="warning">Pending review</ToneTag>
        ),
    },
    {
      title: "Position",
      key: "position",
      width: 120,
      render: (_, h) => (h.lat != null ? "On the map" : <span className="muted">Missing</span>),
    },
    {
      title: "",
      key: "actions",
      width: 190,
      align: "right",
      render: (_, h) => (
        <Space>
          {h.status === "PENDING_REVIEW" && (
            <Button
              size="small"
              type="primary"
              loading={approve.isPending && approve.variables.id === h.id}
              onClick={() =>
                approve.mutate(
                  { id: h.id, body: { status: "ACTIVE" } },
                  {
                    onSuccess: () => void message.success(`${h.name} approved`),
                    onError: (e) => void message.error(errorMessage(e)),
                  },
                )
              }
            >
              Approve
            </Button>
          )}
          <Button size="small" onClick={() => setEditing(h)} aria-label={`Edit ${h.name}`}>
            Edit
          </Button>
        </Space>
      ),
    },
  ];

  const markers = hospitalMarkers(data?.items ?? []);

  return (
    <div className="page">
      <header className="page-header">
        <div>
          <h1>Hospitals</h1>
          <p>The client&apos;s hospital list. Field staff pick from it when registering.</p>
        </div>
        <Link to="/hospitals/import">
          <Button type="primary" data-tour="import-hospitals" icon={<UploadOutlined />}>
            Import hospitals
          </Button>
        </Link>
      </header>

      <Card styles={{ body: { padding: 0 } }}>
        <Space wrap style={{ padding: 16 }}>
          <Input
            aria-label="Search hospitals"
            allowClear
            prefix={<SearchOutlined style={{ color: "#667085" }} />}
            placeholder="Name or city"
            value={search}
            maxLength={100}
            onChange={(e) => {
              setSearch(e.target.value);
              set({ q: e.target.value.trim() || null, page: null });
            }}
            style={{ width: 260 }}
          />
          <Select
            aria-label="Filter by status"
            value={status}
            options={STATUS_OPTIONS}
            onChange={(v: string) => set({ status: v || null, page: null })}
            style={{ width: 180 }}
          />
          <Segmented
            aria-label="View"
            value={view}
            options={[
              { value: "list", label: "List" },
              { value: "map", label: "Map" },
            ]}
            onChange={(v) => set({ view: v === "map" ? "map" : null, page: null })}
          />
        </Space>
        {error && (
          <Banner
            type="error"
            showIcon
            title={errorMessage(error)}
            action={<Button onClick={() => void refetch()}>Try again</Button>}
            style={{ margin: "0 16px 16px" }}
          />
        )}
        {view === "map" ? (
          <div style={{ padding: "0 16px 16px" }}>
            <p className="muted-small" aria-live="polite">
              {data
                ? `${markers.length} hospital${markers.length === 1 ? "" : "s"} with a position${data.total > MAP_SIZE ? ` (from the first ${MAP_SIZE} of ${data.total}: search to narrow)` : ""}.`
                : "Loading map…"}
            </p>
            <LazyConsoleMap
              label="Map of hospitals"
              markers={markers}
              cluster
              height={520}
              onSelect={(id) => {
                const hospital = data?.items.find((h) => h.id === id);
                if (hospital) setEditing(hospital);
              }}
            />
          </div>
        ) : (
          <Table<Hospital>
            rowKey="id"
            columns={columns}
            dataSource={data?.items ?? []}
            loading={isLoading || isFetching}
            onChange={(pagination) => set({ page: String(pagination.current ?? 1) })}
            pagination={{
              current: page,
              pageSize: PAGE_SIZE,
              total: data?.total ?? 0,
              showSizeChanger: false,
            }}
            locale={{
              emptyText:
                q || status ? (
                  <Space orientation="vertical">
                    <span>No hospitals match these filters</span>
                    <Button
                      size="small"
                      onClick={() => {
                        setSearch("");
                        set({ q: null, status: null, page: null });
                      }}
                    >
                      Clear filters
                    </Button>
                  </Space>
                ) : (
                  "No hospitals yet. Import the client's list to start."
                ),
            }}
          />
        )}
      </Card>
      {editing && <HospitalDrawer hospital={editing} onClose={() => setEditing(null)} />}
    </div>
  );
}
