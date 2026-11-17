import { ArrowLeftOutlined, EditOutlined, StopOutlined } from "@ant-design/icons";
import { errorMessage } from "@geo/api-client";
import { assetStatusMeta, formatDateTime, formatRelative } from "@geo/ui";
import {
  Alert as Banner,
  Button,
  Card,
  Descriptions,
  Drawer,
  Empty,
  Form,
  Image,
  Input,
  InputNumber,
  Modal,
  Select,
  Skeleton,
  Space,
  Table,
  Tabs,
  Tag,
} from "antd";
import { useState } from "react";
import { Link, useParams } from "react-router";

import { useSession } from "@geo/react-session";
import { LoadError } from "../../components/states";
import { LazyConsoleMap } from "../../components/map/LazyMap";
import type { MapMarker } from "../../components/map/ConsoleMap";
import { ToneTag } from "../../components/ToneTag";
import { useDebouncedValue } from "../../lib/useDebouncedValue";
import { FitTagModal } from "../tags/TagActionModals";
import {
  distanceText,
  entryMethodShort,
  useConsole,
  useConsoleAudit,
  useConsoleChange,
  useConsoleVisits,
  useHospitalSearch,
  visitStatusMeta,
  type AuditEntry,
  type ConsoleDetail,
  type ConsoleUpdate,
  type VisitRow,
} from "./queries";

const PAGE_SIZE = 10;

const conditionText = (c: string | null | undefined) =>
  c ? c.replace("_", " ").toLowerCase() : "—";

/** Console detail (E12-8): record, history, audit trail; admins correct or retire it. */
export default function ConsoleDetailPage() {
  const { id = "" } = useParams();
  const session = useSession();
  const isAdmin = session.status === "signed-in" && session.user.role === "ADMIN";
  const { data: c, isLoading, error, refetch } = useConsole(id);
  const [editing, setEditing] = useState(false);
  const [retiring, setRetiring] = useState(false);
  const [fitting, setFitting] = useState(false);

  if (isLoading) {
    return (
      <div className="page">
        <Skeleton active />
      </div>
    );
  }
  if (error || !c) {
    return (
      <div className="page">
        {error ? (
          <LoadError error={error} onRetry={refetch} style={{ marginBottom: 12 }} />
        ) : (
          <Banner type="error" showIcon title="Console not found" style={{ marginBottom: 12 }} />
        )}
        <Link to="/consoles">Back to consoles</Link>
      </div>
    );
  }
  const retired = c.status === "RETIRED";

  return (
    <div className="page">
      <Link to="/consoles" className="back-link">
        <ArrowLeftOutlined /> Consoles
      </Link>
      <header className="page-header">
        <div>
          <h1 className="mono-title">{c.serial_number}</h1>
          <Space wrap size={8} style={{ marginTop: 6 }}>
            <ToneTag tone={assetStatusMeta[c.status].tone}>
              {assetStatusMeta[c.status].label}
            </ToneTag>
            {c.overdue && <Tag color="orange">Overdue</Tag>}
            {c.tag_code && <span className="muted-small">Tag {c.tag_code}</span>}
            {c.open_alerts > 0 && (
              <Link to={`/alerts?q=${encodeURIComponent(c.serial_number)}`}>
                {c.open_alerts} open alert{c.open_alerts === 1 ? "" : "s"}
              </Link>
            )}
          </Space>
        </div>
        {isAdmin && !retired && (
          <div className="page-actions">
            <Button icon={<EditOutlined />} onClick={() => setEditing(true)}>
              Edit details
            </Button>
            <Button danger icon={<StopOutlined />} onClick={() => setRetiring(true)}>
              Retire
            </Button>
          </div>
        )}
      </header>

      {!retired && !c.tag_code && (
        <Banner
          type="warning"
          showIcon
          style={{ marginBottom: 16 }}
          title="This console has no tag"
          description="It was registered without a working tag (or its tag was revoked). Fit a new tag so the next visit can start with a tap. Field staff can also fit one by tapping a new tag."
          action={
            isAdmin && (
              <Button size="small" type="primary" onClick={() => setFitting(true)}>
                Fit a tag
              </Button>
            )
          }
        />
      )}

      <div className="detail-grid">
        <Card title="Console" size="small">
          <Descriptions column={1} size="small">
            <Descriptions.Item label="Model (REF)">
              {c.ref_number ?? c.model ?? "—"}
            </Descriptions.Item>
            <Descriptions.Item label="Manufactured">{c.mfg_date ?? "—"}</Descriptions.Item>
            <Descriptions.Item label="Registered">
              {c.registered_at ? formatDateTime(c.registered_at) : "—"}
              {c.registered_by && ` by ${c.registered_by.full_name}`}
            </Descriptions.Item>
            <Descriptions.Item label="Condition">{conditionText(c.condition)}</Descriptions.Item>
            <Descriptions.Item label="Visits">{c.visits_total}</Descriptions.Item>
            {c.extra.map((a) => (
              <Descriptions.Item key={a.key} label={a.label}>
                {answerText(a.value)}
              </Descriptions.Item>
            ))}
          </Descriptions>
        </Card>
        <Card title="Where it is" size="small">
          <Descriptions column={1} size="small">
            <Descriptions.Item label="Hospital">
              {c.hospital ? `${c.hospital.name}, ${c.hospital.city}` : "—"}
            </Descriptions.Item>
            <Descriptions.Item label="Floor / room">
              {[c.floor && `Floor ${c.floor}`, c.room].filter(Boolean).join(" · ") || "—"}
            </Descriptions.Item>
            <Descriptions.Item label="Exact location">{c.exact_location ?? "—"}</Descriptions.Item>
            <Descriptions.Item label="Recorded position">
              {c.baseline_lat != null && c.baseline_lng != null
                ? `${c.baseline_lat.toFixed(5)}, ${c.baseline_lng.toFixed(5)}`
                : "—"}
            </Descriptions.Item>
            <Descriptions.Item label="Allowed distance">
              {Math.round(c.effective_radius_m)} m{c.geofence_radius_m == null && " (default)"}
            </Descriptions.Item>
          </Descriptions>
        </Card>
        <Card title="Verification" size="small">
          <Descriptions column={1} size="small">
            <Descriptions.Item label="Last verified">
              {c.last_verified_at ? formatRelative(c.last_verified_at) : "Never"}
            </Descriptions.Item>
            <Descriptions.Item label="Last visit">
              {c.last_visit_at ? formatRelative(c.last_visit_at) : "Never"}
            </Descriptions.Item>
            <Descriptions.Item label="Tags">
              {c.tags.length === 0
                ? "—"
                : c.tags
                    .map(
                      (t) =>
                        `${t.code}${t.status === "ACTIVE" ? "" : ` (${t.status.toLowerCase()})`}`,
                    )
                    .join(", ")}
            </Descriptions.Item>
          </Descriptions>
        </Card>
      </div>

      <LocationMap console={c} />

      <Card styles={{ body: { paddingTop: 4 } }}>
        <Tabs
          items={[
            { key: "history", label: "History", children: <History id={c.id} /> },
            { key: "audit", label: "Audit trail", children: <Audit id={c.id} /> },
          ]}
        />
      </Card>

      {isAdmin && (
        <>
          <EditDrawer console={c} open={editing} onClose={() => setEditing(false)} />
          <RetireModal console={c} open={retiring} onClose={() => setRetiring(false)} />
          <FitTagModal console={fitting ? c : null} onClose={() => setFitting(false)} />
        </>
      )}
    </div>
  );
}

// ---------------------------------------------------------------- map

/** Recorded position, allowed-distance circle and where the latest visits happened. */
function LocationMap({ console: c }: { console: ConsoleDetail }) {
  const { data } = useConsoleVisits(c.id, 1, PAGE_SIZE); // shares the History tab's first page
  if (c.baseline_lat == null || c.baseline_lng == null) {
    return (
      <Card title="Map" size="small" className="section-card">
        <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="No recorded position yet" />
      </Card>
    );
  }
  const visits: MapMarker[] = (data?.items ?? [])
    .filter((v) => v.lat != null && v.lng != null && v.type === "VERIFICATION")
    .map((v) => ({
      id: v.id,
      lat: v.lat as number,
      lng: v.lng as number,
      tone: visitStatusMeta[v.status].tone,
      title: `Visit ${formatDateTime(v.created_at)}`,
      detail: [visitStatusMeta[v.status].label, v.engineer?.full_name, distanceText(v.distance_m)]
        .filter(Boolean)
        .join(" · "),
    }));
  const markers: MapMarker[] = [
    ...visits,
    {
      id: c.id,
      lat: c.baseline_lat,
      lng: c.baseline_lng,
      tone: "navy",
      title: "Recorded position",
      detail: `Allowed distance ${Math.round(c.effective_radius_m)} m`,
      emphasis: true,
    },
  ];
  return (
    <Card
      title="Map"
      size="small"
      className="section-card"
      extra={
        <span className="muted-small">
          Navy: recorded position · circle: allowed distance · dots: latest visits
        </span>
      }
    >
      <LazyConsoleMap
        label={`Map of console ${c.serial_number}: recorded position, allowed distance and latest visits`}
        markers={markers}
        circles={[
          {
            lat: c.baseline_lat,
            lng: c.baseline_lng,
            radiusM: c.effective_radius_m,
            label: `Allowed distance ${Math.round(c.effective_radius_m)} m`,
          },
        ]}
        height={340}
      />
    </Card>
  );
}

// ---------------------------------------------------------------- history

function History({ id }: { id: string }) {
  const [page, setPage] = useState(1);
  const { data, isLoading, error, refetch } = useConsoleVisits(id, page, PAGE_SIZE);
  if (isLoading) return <Skeleton active />;
  if (error) return <LoadError error={error} onRetry={refetch} />;
  if (!data || data.total === 0) return <Empty description="No visits yet" />;
  return (
    <>
      <ol className="timeline" aria-label="Visits">
        {data.items.map((v) => (
          <VisitEntry key={v.id} visit={v} />
        ))}
      </ol>
      {data.total > PAGE_SIZE && (
        <Space style={{ marginTop: 12 }}>
          <Button disabled={page === 1} onClick={() => setPage((p) => p - 1)}>
            Newer
          </Button>
          <Button disabled={page * PAGE_SIZE >= data.total} onClick={() => setPage((p) => p + 1)}>
            Older
          </Button>
        </Space>
      )}
    </>
  );
}

/** An extra-question answer in words (E12-15). */
function answerText(value: string | number | boolean): string {
  if (typeof value === "boolean") return value ? "Yes" : "No";
  return String(value);
}

function VisitEntry({ visit: v }: { visit: VisitRow }) {
  const meta = visitStatusMeta[v.status];
  const photos = v.photos ?? [];
  return (
    <li className="timeline-item">
      <div className="timeline-head">
        <strong>{v.type === "REGISTRATION" ? "Registration" : "Verification"}</strong>
        <ToneTag tone={meta.tone}>{meta.label}</ToneTag>
        <span className="muted-small">
          {formatDateTime(v.created_at)}
          {v.engineer && ` · ${v.engineer.full_name}`} · {entryMethodShort[v.entry_method]}
          {v.manual_reason && ` (${v.manual_reason})`}
          {v.distance_m != null && ` · ${distanceText(v.distance_m)} from the recorded position`}
        </span>
      </div>
      {v.problems.length > 0 && (
        <ul className="timeline-problems">
          {v.problems.map((p) => (
            <li key={p}>{p}</li>
          ))}
        </ul>
      )}
      {(v.extra ?? []).length > 0 && (
        <p className="muted-small timeline-answers">
          {(v.extra ?? []).map((a) => `${a.label}: ${answerText(a.value)}`).join(" · ")}
        </p>
      )}
      {photos.length > 0 && (
        <Image.PreviewGroup>
          <div className="thumbs">
            {photos.map((p) => (
              <Image
                key={p.url}
                src={p.url}
                width={88}
                height={110}
                alt={p.kind === "LABEL_PHOTO" ? "Label photo" : "Console photo"}
              />
            ))}
          </div>
        </Image.PreviewGroup>
      )}
    </li>
  );
}

// ---------------------------------------------------------------- audit

const ACTION_TEXT: Record<string, string> = {
  "asset.updated": "Record changed",
  "asset.status_changed": "Status changed",
  "asset.retired": "Retired",
  "asset.registered": "Registered",
};

function show(value: unknown): string {
  if (value === null || value === undefined || value === "") return "—";
  if (typeof value === "string") return value;
  if (typeof value === "number" || typeof value === "boolean") return String(value);
  return JSON.stringify(value);
}

function changesText(e: AuditEntry): string {
  const after = e.after ?? {};
  const before = e.before ?? {};
  return Object.keys(after)
    .filter((k) => !["via", "alert_id", "visit_id"].includes(k))
    .map((k) => `${k.replace(/_/g, " ")}: ${show(before[k])} → ${show(after[k])}`)
    .join("; ");
}

function Audit({ id }: { id: string }) {
  const [page, setPage] = useState(1);
  const { data, isLoading, error, refetch } = useConsoleAudit(id, page, PAGE_SIZE);
  if (error) return <LoadError error={error} onRetry={refetch} />;
  return (
    <Table<AuditEntry>
      rowKey="id"
      size="small"
      loading={isLoading}
      dataSource={data?.items ?? []}
      pagination={{
        current: page,
        pageSize: PAGE_SIZE,
        total: data?.total ?? 0,
        showSizeChanger: false,
        onChange: setPage,
      }}
      columns={[
        {
          title: "When",
          dataIndex: "created_at",
          width: 180,
          render: (v: string) => formatDateTime(v),
        },
        {
          title: "What",
          dataIndex: "action",
          width: 160,
          render: (a: string) => ACTION_TEXT[a] ?? a,
        },
        {
          title: "Who",
          key: "actor",
          width: 160,
          render: (_, e) => e.actor?.full_name ?? "System",
        },
        { title: "Details", key: "changes", render: (_, e) => changesText(e) || "—" },
      ]}
      locale={{ emptyText: "No changes recorded" }}
    />
  );
}

// ---------------------------------------------------------------- edit / retire

interface EditValues {
  hospital_id: string;
  floor: string;
  room: string;
  exact_location: string;
  geofence_radius_m: number | null;
}

function EditDrawer({
  console: c,
  open,
  onClose,
}: {
  console: ConsoleDetail;
  open: boolean;
  onClose: () => void;
}) {
  const change = useConsoleChange(c.id);
  const [form] = Form.useForm<EditValues>();
  const [hospitalSearch, setHospitalSearch] = useState("");
  const hospitals = useHospitalSearch(useDebouncedValue(hospitalSearch.trim(), 300));
  const [error, setError] = useState<string | null>(null);

  const options = [
    ...(c.hospital
      ? [{ value: c.hospital.id, label: `${c.hospital.name}, ${c.hospital.city}` }]
      : []),
    ...(hospitals.data ?? [])
      .filter((h) => h.id !== c.hospital?.id)
      .map((h) => ({ value: h.id, label: `${h.name}, ${h.city}` })),
  ];

  const save = async (values: EditValues) => {
    setError(null);
    const body: ConsoleUpdate = {
      floor: values.floor,
      room: values.room,
      exact_location: values.exact_location,
      geofence_radius_m: values.geofence_radius_m ?? null,
    };
    if (values.hospital_id && values.hospital_id !== c.hospital?.id)
      body.hospital_id = values.hospital_id;
    try {
      await change.mutateAsync({ kind: "update", body });
      onClose();
    } catch (err) {
      setError(errorMessage(err));
    }
  };

  return (
    <Drawer
      open={open}
      onClose={onClose}
      title="Edit console details"
      size={480}
      destroyOnHidden
      footer={
        <Space style={{ float: "right" }}>
          <Button onClick={onClose}>Cancel</Button>
          <Button type="primary" loading={change.isPending} onClick={() => form.submit()}>
            Save changes
          </Button>
        </Space>
      }
    >
      <p className="muted-small">Every change is recorded in the audit trail.</p>
      {error && <Banner type="error" showIcon title={error} style={{ marginBottom: 16 }} />}
      <Form<EditValues>
        form={form}
        layout="vertical"
        requiredMark={false}
        onFinish={(v) => void save(v)}
        initialValues={{
          hospital_id: c.hospital?.id,
          floor: c.floor ?? "",
          room: c.room ?? "",
          exact_location: c.exact_location ?? "",
          geofence_radius_m: c.geofence_radius_m,
        }}
      >
        <Form.Item label="Hospital" name="hospital_id">
          <Select
            showSearch={{ filterOption: false, onSearch: setHospitalSearch }}
            options={options}
            loading={hospitals.isFetching}
            placeholder="Search hospitals"
          />
        </Form.Item>
        <Form.Item label="Floor" name="floor" rules={[{ max: 40 }]}>
          <Input />
        </Form.Item>
        <Form.Item label="Room" name="room" rules={[{ max: 80 }]}>
          <Input />
        </Form.Item>
        <Form.Item label="Exact location" name="exact_location" rules={[{ max: 200 }]}>
          <Input />
        </Form.Item>
        <Form.Item
          label="Allowed distance (metres)"
          name="geofence_radius_m"
          extra="Empty uses the default. Verification visits further away than this are flagged."
        >
          <InputNumber min={10} max={5000} style={{ width: "100%" }} placeholder="Default" />
        </Form.Item>
      </Form>
    </Drawer>
  );
}

function RetireModal({
  console: c,
  open,
  onClose,
}: {
  console: ConsoleDetail;
  open: boolean;
  onClose: () => void;
}) {
  const change = useConsoleChange(c.id);
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  const confirm = async () => {
    setError(null);
    try {
      await change.mutateAsync({ kind: "retire", reason });
      onClose();
    } catch (err) {
      setError(errorMessage(err));
    }
  };
  return (
    <Modal
      open={open}
      title={`Retire console ${c.serial_number}?`}
      okText="Retire console"
      okButtonProps={{
        danger: true,
        disabled: reason.trim().length < 3,
        loading: change.isPending,
      }}
      onOk={() => void confirm()}
      onCancel={onClose}
      destroyOnHidden
    >
      <p>
        Retired consoles leave the active registry: their tag no longer starts a verification and
        their open alerts are closed with your reason. This can't be undone from the dashboard.
      </p>
      {error && <Banner type="error" showIcon title={error} style={{ marginBottom: 12 }} />}
      <Input.TextArea
        aria-label="Reason"
        placeholder="Reason (required), e.g. returned to the manufacturer"
        value={reason}
        onChange={(e) => setReason(e.target.value)}
        maxLength={300}
        rows={3}
        showCount
      />
    </Modal>
  );
}
