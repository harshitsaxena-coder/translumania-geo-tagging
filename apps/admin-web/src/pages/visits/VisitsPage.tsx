import { formatDateTime, formatRelative } from "@geo/ui";
import { Button, Card, DatePicker, Select, Space, Table, Tabs } from "antd";
import type { TableProps } from "antd";
import dayjs, { type Dayjs } from "dayjs";
import { useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router";

import { ExportButton } from "../../components/ExportButton";
import { EmptyText, LoadError } from "../../components/states";
import { ToneTag } from "../../components/ToneTag";
import { distanceText, entryMethodShort, visitStatusMeta } from "../consoles/queries";
import {
  useEngineerActivity,
  useVisits,
  type EngineerActivity,
  type VisitFilters,
  type VisitRow,
} from "./queries";

const PAGE_SIZE = 25;

const OUTCOME_OPTIONS = [
  { value: "", label: "Any outcome" },
  { value: "VERIFIED", label: "Verified" },
  { value: "NEEDS_REVIEW", label: "Needs review" },
  { value: "EXCEPTION", label: "Exception" },
  { value: "PENDING", label: "Registrations" },
];
const METHOD_OPTIONS = [
  { value: "", label: "Any method" },
  { value: "NFC", label: "Tag" },
  { value: "LABEL_SCAN", label: "Label scan" },
  { value: "MANUAL", label: "Nearby pick" },
];

/** Visits (E12-10): every registration and verification, plus activity per engineer. */
export default function VisitsPage() {
  const [params, setParams] = useSearchParams();
  const tab = params.get("tab") === "engineers" ? "engineers" : "visits";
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

  return (
    <div className="page">
      <header className="page-header">
        <div>
          <h1>Visits</h1>
          <p>Every registration and verification, newest first, and who did them.</p>
        </div>
      </header>
      <Card styles={{ body: { paddingTop: 4 } }}>
        <Tabs
          activeKey={tab}
          onChange={(key) => set({ tab: key === "engineers" ? "engineers" : null })}
          items={[
            {
              key: "visits",
              label: "All visits",
              children: <VisitList params={params} set={set} />,
            },
            {
              key: "engineers",
              label: "Engineers",
              children: <Engineers onPick={(id) => set({ tab: null, engineer: id, page: null })} />,
            },
          ]}
        />
      </Card>
    </div>
  );
}

function VisitList({
  params,
  set,
}: {
  params: URLSearchParams;
  set: (changes: Record<string, string | null>) => void;
}) {
  const outcome = params.get("status") ?? "";
  const method = params.get("method") ?? "";
  const engineer = params.get("engineer");
  const from = params.get("from");
  const to = params.get("to");
  const page = Number(params.get("page") ?? "1") || 1;
  const [range, setRange] = useState<[Dayjs, Dayjs] | null>(
    from && to ? [dayjs(from), dayjs(to)] : null,
  );

  const filters = useMemo<VisitFilters>(
    () => ({
      status: outcome && outcome !== "PENDING" ? (outcome as VisitRow["status"]) : undefined,
      type: outcome === "PENDING" ? "REGISTRATION" : undefined,
      entry_method: (method || undefined) as VisitRow["entry_method"] | undefined,
      user_id: engineer ?? undefined,
      date_from: from ?? undefined,
      date_to: to ?? undefined,
      limit: PAGE_SIZE,
      offset: (page - 1) * PAGE_SIZE,
    }),
    [outcome, method, engineer, from, to, page],
  );
  const { data, isLoading, isFetching, error, refetch } = useVisits(filters);

  const columns: TableProps<VisitRow>["columns"] = [
    {
      title: "When",
      dataIndex: "created_at",
      width: 170,
      render: (v: string) => <span title={formatDateTime(v)}>{formatRelative(v)}</span>,
    },
    {
      title: "Console",
      key: "console",
      render: (_, v) =>
        v.console ? (
          <div>
            <Link to={`/consoles/${v.console.id}`} className="mono strong-link">
              {v.console.serial_number}
            </Link>
            {v.console.hospital && (
              <div className="muted-small">
                {v.console.hospital.name}, {v.console.hospital.city}
              </div>
            )}
          </div>
        ) : (
          "—"
        ),
    },
    {
      title: "Outcome",
      key: "status",
      width: 140,
      render: (_, v) => (
        <ToneTag tone={visitStatusMeta[v.status].tone}>{visitStatusMeta[v.status].label}</ToneTag>
      ),
    },
    {
      title: "Engineer",
      key: "engineer",
      responsive: ["md"],
      render: (_, v) => v.engineer?.full_name ?? "—",
    },
    {
      title: "How",
      key: "method",
      width: 120,
      responsive: ["lg"],
      render: (_, v) => (
        <span title={v.manual_reason ?? undefined}>{entryMethodShort[v.entry_method]}</span>
      ),
    },
    {
      title: "Distance",
      key: "distance",
      width: 110,
      responsive: ["lg"],
      render: (_, v) => distanceText(v.distance_m),
    },
    {
      title: "Problems",
      key: "problems",
      responsive: ["xl"],
      render: (_, v) =>
        v.problems.length ? <span className="muted-small">{v.problems.join(" ")}</span> : "—",
    },
  ];

  return (
    <>
      <Space wrap style={{ marginBottom: 12 }}>
        <Select
          aria-label="Filter by outcome"
          value={outcome}
          options={OUTCOME_OPTIONS}
          onChange={(v: string) => set({ status: v || null, page: null })}
          style={{ width: 170 }}
        />
        <Select
          aria-label="Filter by method"
          value={method}
          options={METHOD_OPTIONS}
          onChange={(v: string) => set({ method: v || null, page: null })}
          style={{ width: 150 }}
        />
        <DatePicker.RangePicker
          aria-label="Date range"
          value={range}
          onChange={(value) => {
            const [start, end] = value ?? [];
            setRange(start && end ? [start, end] : null);
            set({
              from: start ? start.format("YYYY-MM-DD") : null,
              to: end ? end.format("YYYY-MM-DD") : null,
              page: null,
            });
          }}
        />
        {engineer && (
          <Button onClick={() => set({ engineer: null, page: null })}>Clear engineer filter</Button>
        )}
        <ExportButton request={{ kind: "visits", query: filters }} />
      </Space>
      {error && <LoadError error={error} onRetry={refetch} style={{ marginBottom: 12 }} />}
      <Table<VisitRow>
        rowKey="id"
        columns={columns}
        dataSource={data?.items ?? []}
        loading={isLoading || isFetching}
        pagination={{
          current: page,
          pageSize: PAGE_SIZE,
          total: data?.total ?? 0,
          showSizeChanger: false,
          onChange: (p) => set({ page: String(p) }),
        }}
        locale={{
          emptyText: (
            <EmptyText
              filtered={Boolean(outcome || method || engineer || from || to)}
              onClear={() => {
                setRange(null);
                set({
                  status: null,
                  method: null,
                  engineer: null,
                  from: null,
                  to: null,
                  page: null,
                });
              }}
              filteredText="No visits match these filters"
              emptyText="No visits yet"
            />
          ),
        }}
      />
    </>
  );
}

function Engineers({ onPick }: { onPick: (id: string) => void }) {
  const [days, setDays] = useState(30);
  const { data, isLoading, error, refetch } = useEngineerActivity(days);
  return (
    <>
      <Space style={{ marginBottom: 12 }}>
        <Select
          aria-label="Period"
          value={days}
          onChange={setDays}
          options={[
            { value: 7, label: "Last 7 days" },
            { value: 30, label: "Last 30 days" },
            { value: 90, label: "Last 90 days" },
          ]}
          style={{ width: 150 }}
        />
      </Space>
      {error && <LoadError error={error} onRetry={refetch} style={{ marginBottom: 12 }} />}
      <Table<EngineerActivity>
        rowKey={(r) => r.engineer.id}
        loading={isLoading}
        dataSource={data ?? []}
        pagination={false}
        columns={[
          {
            title: "Engineer",
            key: "engineer",
            render: (_, r) => (
              <Button type="link" className="link-cell" onClick={() => onPick(r.engineer.id)}>
                {r.engineer.full_name}
              </Button>
            ),
          },
          {
            title: "Region",
            dataIndex: "region",
            responsive: ["md"],
            render: (v: string | null) => v ?? "—",
          },
          { title: "Visits", dataIndex: "visits", width: 90, align: "right" },
          { title: "Verified", dataIndex: "verified", width: 100, align: "right" },
          { title: "Needs review", dataIndex: "needs_review", width: 120, align: "right" },
          { title: "Exceptions", dataIndex: "exceptions", width: 110, align: "right" },
          {
            title: "Without tag",
            dataIndex: "without_tag",
            width: 120,
            align: "right",
            responsive: ["lg"],
          },
          {
            title: "Last visit",
            dataIndex: "last_visit_at",
            width: 140,
            render: (v: string | null) => (v ? formatRelative(v) : "Never"),
          },
        ]}
        locale={{ emptyText: "No active engineers" }}
      />
    </>
  );
}
