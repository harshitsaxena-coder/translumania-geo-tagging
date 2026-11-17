import { CheckOutlined, CloseOutlined, ExclamationOutlined } from "@ant-design/icons";
import { errorMessage } from "@geo/api-client";
import { formatDateTime, formatRelative } from "@geo/ui";
import {
  Alert as Banner,
  Button,
  Descriptions,
  Drawer,
  Image,
  Input,
  Modal,
  Select,
  Skeleton,
  Space,
} from "antd";
import { useState, type ReactNode } from "react";

import { useSession } from "@geo/react-session";
import { useUsers } from "../users/queries";
import {
  alertTypeLabel,
  entryMethodLabel,
  severityMeta,
  statusMeta,
  useAlert,
  useAlertAction,
  type AlertDetail,
  type ResolveAction,
} from "./queries";
import { LoadError } from "../../components/states";
import { LazyConsoleMap } from "../../components/map/LazyMap";
import { ToneTag } from "../../components/ToneTag";

type Closing = { kind: "resolve"; action: ResolveAction } | { kind: "dismiss" };

const CLOSING_COPY: Record<string, { title: string; ok: string; help: string }> = {
  none: {
    title: "Resolve alert",
    ok: "Resolve",
    help: "Say what was checked or done.",
  },
  accept_change: {
    title: "Accept the change",
    ok: "Accept change",
    help: "The floor and room from this visit become the console's record.",
  },
  approve_relocation: {
    title: "Approve relocation",
    ok: "Approve relocation",
    help: "Where the engineer stood becomes the console's recorded position.",
  },
  dismiss: {
    title: "Dismiss alert",
    ok: "Dismiss",
    help: "Use this for false alarms. Say why.",
  },
};

const RESULT_ICON: Record<string, ReactNode> = {
  pass: <CheckOutlined />,
  warn: <ExclamationOutlined />,
  fail: <CloseOutlined />,
};

/** One alert with its evidence and the actions the signed-in user can take. */
export function AlertDrawer({ id, onClose }: { id: string | null; onClose: () => void }) {
  const { data, isLoading, error, refetch } = useAlert(id);
  return (
    <Drawer
      open={id !== null}
      onClose={onClose}
      size={680}
      title={data ? data.title : "Alert"}
      destroyOnHidden
    >
      {isLoading && <Skeleton active />}
      {error && <LoadError error={error} onRetry={refetch} />}
      {data && <AlertBody alert={data} />}
    </Drawer>
  );
}

function AlertBody({ alert }: { alert: AlertDetail }) {
  const session = useSession();
  const isAdmin = session.status === "signed-in" && session.user.role === "ADMIN";
  const admins = useUsers({ role: "ADMIN", active: true, limit: 100, offset: 0 }, isAdmin);
  const act = useAlertAction();
  const [closing, setClosing] = useState<Closing | null>(null);
  const [note, setNote] = useState("");
  const [actionError, setActionError] = useState<string | null>(null);
  const visit = alert.visit;
  const record = alert.record;
  const can = (action: AlertDetail["actions"][number]) => alert.actions.includes(action);

  const run = async (input: Parameters<typeof act.mutateAsync>[0]) => {
    setActionError(null);
    try {
      await act.mutateAsync(input);
      return true;
    } catch (err) {
      setActionError(errorMessage(err));
      return false;
    }
  };

  const confirmClose = async () => {
    if (!closing) return;
    const ok = await run(
      closing.kind === "dismiss"
        ? { id: alert.id, kind: "dismiss", note }
        : { id: alert.id, kind: "resolve", note, action: closing.action },
    );
    if (ok) {
      setClosing(null);
      setNote("");
    }
  };
  const copy = closing
    ? CLOSING_COPY[closing.kind === "dismiss" ? "dismiss" : closing.action]
    : null;
  const changed = (a: string | null | undefined, b: string | null | undefined) =>
    (a ?? "").trim().toLowerCase() !== (b ?? "").trim().toLowerCase();

  return (
    <div className="alert-detail">
      <Space wrap>
        <ToneTag tone={severityMeta[alert.severity].tone}>
          {severityMeta[alert.severity].label}
        </ToneTag>
        <ToneTag tone={statusMeta[alert.status].tone}>{statusMeta[alert.status].label}</ToneTag>
        <span className="muted-small">{alertTypeLabel[alert.type]}</span>
      </Space>
      <p className="alert-lead">{alert.message}</p>

      {actionError && <Banner type="error" showIcon title={actionError} />}

      {alert.actions.length > 0 && (
        <section className="alert-actions" aria-label="Actions">
          {can("accept_change") && (
            <Button
              type="primary"
              onClick={() => setClosing({ kind: "resolve", action: "accept_change" })}
            >
              Accept change
            </Button>
          )}
          {can("approve_relocation") && (
            <Button
              type="primary"
              onClick={() => setClosing({ kind: "resolve", action: "approve_relocation" })}
            >
              Approve relocation
            </Button>
          )}
          {can("resolve") && (
            <Button onClick={() => setClosing({ kind: "resolve", action: "none" })}>Resolve</Button>
          )}
          {can("dismiss") && (
            <Button onClick={() => setClosing({ kind: "dismiss" })}>Dismiss</Button>
          )}
          {can("acknowledge") && (
            <Button
              loading={act.isPending}
              onClick={() => void run({ id: alert.id, kind: "acknowledge" })}
            >
              Acknowledge
            </Button>
          )}
          {can("assign") && (
            <Select
              aria-label="Assign to"
              placeholder="Assign to…"
              allowClear
              value={alert.assignee?.id}
              style={{ minWidth: 200 }}
              loading={admins.isLoading}
              options={(admins.data?.items ?? []).map((u) => ({ value: u.id, label: u.full_name }))}
              onChange={(value?: string) =>
                void run({ id: alert.id, kind: "assign", assigneeId: value ?? null })
              }
            />
          )}
        </section>
      )}

      <Descriptions size="small" column={1} bordered className="alert-facts">
        {alert.asset && (
          <Descriptions.Item label="Console">
            <span className="mono">{alert.asset.serial_number}</span>
            {alert.asset.hospital &&
              ` · ${alert.asset.hospital.name}, ${alert.asset.hospital.city}`}
          </Descriptions.Item>
        )}
        {alert.subject_user && (
          <Descriptions.Item label="Engineer">{alert.subject_user.full_name}</Descriptions.Item>
        )}
        <Descriptions.Item label="Raised">
          {formatDateTime(alert.created_at)} ({formatRelative(alert.created_at)})
        </Descriptions.Item>
        {alert.occurrences > 1 && (
          <Descriptions.Item label="Seen">{alert.occurrences} times while open</Descriptions.Item>
        )}
        <Descriptions.Item label="Assignee">{alert.assignee?.full_name ?? "—"}</Descriptions.Item>
        {alert.resolved_at && (
          <Descriptions.Item label={statusMeta[alert.status].label}>
            {formatDateTime(alert.resolved_at)} by {alert.resolved_by?.full_name ?? "the system"}:{" "}
            {alert.resolution_note}
          </Descriptions.Item>
        )}
      </Descriptions>

      {visit && (
        <section aria-label="Visit">
          <h3>{visit.type === "REGISTRATION" ? "Registration" : "Visit"}</h3>
          <Descriptions size="small" column={1} bordered>
            <Descriptions.Item label="When">
              {formatDateTime(visit.created_at)}
              {visit.engineer && ` · ${visit.engineer.full_name}`}
            </Descriptions.Item>
            <Descriptions.Item label="Identified by">
              {entryMethodLabel[visit.entry_method] ?? visit.entry_method}
              {visit.manual_reason && ` (${visit.manual_reason})`}
            </Descriptions.Item>
            {visit.distance_m != null && (
              <Descriptions.Item label="Distance">
                {visit.distance_m >= 1000
                  ? `${(visit.distance_m / 1000).toFixed(1)} km`
                  : `${Math.round(visit.distance_m)} m`}{" "}
                from the recorded position
                {visit.gps_accuracy_m != null && ` (GPS ± ${Math.round(visit.gps_accuracy_m)} m)`}
              </Descriptions.Item>
            )}
            {visit.condition && (
              <Descriptions.Item label="Condition">
                {visit.condition.replace("_", " ").toLowerCase()}
              </Descriptions.Item>
            )}
            {visit.observations && (
              <Descriptions.Item label="Observations">{visit.observations}</Descriptions.Item>
            )}
          </Descriptions>

          {record?.baseline_lat != null &&
            record.baseline_lng != null &&
            visit.lat != null &&
            visit.lng != null && (
              <div className="alert-map">
                <LazyConsoleMap
                  label="Map: the console's recorded position and where the visit was made"
                  height={260}
                  circles={[
                    {
                      lat: record.baseline_lat,
                      lng: record.baseline_lng,
                      radiusM: record.effective_radius_m,
                      label: `Allowed distance ${Math.round(record.effective_radius_m)} m`,
                    },
                  ]}
                  markers={[
                    {
                      id: "visit",
                      lat: visit.lat,
                      lng: visit.lng,
                      tone: severityMeta[alert.severity].tone,
                      title: "Where the visit was made",
                      detail: visit.engineer?.full_name ?? undefined,
                    },
                    {
                      id: "record",
                      lat: record.baseline_lat,
                      lng: record.baseline_lng,
                      tone: "navy",
                      title: "Recorded position",
                      emphasis: true,
                    },
                  ]}
                />
              </div>
            )}

          {record && (
            <table className="compare" aria-label="Record and visit">
              <thead>
                <tr>
                  <th scope="col" />
                  <th scope="col">Record</th>
                  <th scope="col">This visit</th>
                </tr>
              </thead>
              <tbody>
                {(
                  [
                    ["Floor", record.floor, visit.floor],
                    ["Room", record.room, visit.room],
                    ["Exact location", record.exact_location, visit.exact_location],
                  ] as const
                ).map(([label, before, now]) => (
                  <tr key={label} className={changed(before, now) ? "is-changed" : ""}>
                    <th scope="row">{label}</th>
                    <td>{before || "—"}</td>
                    <td>
                      {now || "—"}
                      {changed(before, now) && <span className="sr-only"> (changed)</span>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}

          <h3>Checks</h3>
          <ul className="checks">
            {[...visit.results]
              .sort((a, b) => (a.result === "pass" ? 1 : 0) - (b.result === "pass" ? 1 : 0))
              .map((r) => (
                <li key={r.rule} className={`check-${r.result}`}>
                  <span className="check-icon" aria-hidden="true">
                    {RESULT_ICON[r.result]}
                  </span>
                  <span>{r.message || r.rule.replace(/_/g, " ")}</span>
                  <span className="sr-only">{r.result}</span>
                </li>
              ))}
          </ul>

          {visit.photos.length > 0 && (
            <>
              <h3>Photos</h3>
              <Image.PreviewGroup>
                <div className="photos">
                  {visit.photos.map((p) => (
                    <figure key={p.url}>
                      <Image
                        src={p.url}
                        alt={p.kind === "LABEL_PHOTO" ? "Label photo" : "Console photo"}
                        width="100%"
                      />
                      <figcaption>{p.kind === "LABEL_PHOTO" ? "Label" : "Console"}</figcaption>
                    </figure>
                  ))}
                </div>
              </Image.PreviewGroup>
            </>
          )}
        </section>
      )}

      <Modal
        open={closing !== null}
        title={copy?.title}
        okText={copy?.ok}
        okButtonProps={{ disabled: note.trim().length < 3, loading: act.isPending }}
        onOk={() => void confirmClose()}
        onCancel={() => {
          setClosing(null);
          setNote("");
        }}
        destroyOnHidden
      >
        <p>{copy?.help}</p>
        <Input.TextArea
          aria-label="Note"
          placeholder="Note (required)"
          value={note}
          onChange={(e) => setNote(e.target.value)}
          maxLength={1000}
          rows={4}
          showCount
        />
      </Modal>
    </div>
  );
}
