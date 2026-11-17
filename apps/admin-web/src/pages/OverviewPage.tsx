import {
  AlertOutlined,
  CheckCircleOutlined,
  ClockCircleOutlined,
  DesktopOutlined,
  HistoryOutlined,
  PlusOutlined,
  StopOutlined,
  TagsOutlined,
  TeamOutlined,
  UserAddOutlined,
} from "@ant-design/icons";
import { Button, Card, Empty } from "antd";
import type { ReactNode } from "react";
import { Link, useNavigate } from "react-router";

import { useSession } from "@geo/react-session";

import { assetStatusMeta, formatRelative } from "@geo/ui";

import { LoadError } from "../components/states";
import { ToneTag } from "../components/ToneTag";
import { useAlerts, useAlertSummary } from "./alerts/queries";
import { LazyConsoleMap } from "../components/map/LazyMap";
import { consoleMarkers } from "../components/map/markers";
import { useConsoleMap, visitStatusMeta } from "./consoles/queries";
import { useOverviewStats } from "./visits/queries";
import { useTags, type TagStatus } from "./tags/queries";
import { useUsers, type UserRole } from "./users/queries";

/** Count of tags in one status (one tiny query; the list endpoint returns the total). */
function useTagCount(status: TagStatus) {
  return useTags({ status, limit: 1, offset: 0 }).data?.total;
}

function useActiveUserCount(role: UserRole, enabled: boolean) {
  return useUsers({ role, active: true, limit: 1, offset: 0 }, enabled).data?.total;
}

function Kpi({
  label,
  value,
  hint,
  icon,
  tone,
  to,
}: {
  label: string;
  value: number | string | undefined;
  hint: string;
  icon: ReactNode;
  tone: "teal" | "blue" | "grey" | "navy" | "red";
  to?: string;
}) {
  const navigate = useNavigate();
  return (
    <section
      className={`kpi kpi-${tone} ${to ? "kpi-link" : ""}`}
      aria-label={label}
      onClick={to ? () => void navigate(to) : undefined}
    >
      <span className="kpi-icon">{icon}</span>
      {to ? (
        <Link className="kpi-label" to={to} onClick={(e) => e.stopPropagation()}>
          {label}
        </Link>
      ) : (
        <span className="kpi-label">{label}</span>
      )}
      <span className="kpi-value">{value ?? "–"}</span>
      <span className="kpi-hint">{hint}</span>
    </section>
  );
}

const STATUS_ORDER = ["VERIFIED", "PENDING_VERIFICATION", "NEEDS_REVIEW", "EXCEPTION"] as const;

/** Overview (E12-5): console KPIs, status breakdown, what needs attention, recent visits. */
export default function OverviewPage() {
  const session = useSession();
  const navigate = useNavigate();
  const user = session.status === "signed-in" ? session.user : null;
  const isAdmin = user?.role === "ADMIN";

  const alerts = useAlertSummary().data;
  const overview = useOverviewStats();
  const stats = overview.data;
  const mapPoints = useConsoleMap({}).data;
  const exceptions = useAlerts({
    severity: "EXCEPTION",
    open_only: true,
    limit: 5,
    offset: 0,
  }).data;
  const active = useTagCount("ACTIVE");
  const unassigned = useTagCount("UNASSIGNED");
  const revoked = useTagCount("REVOKED");
  const sales = useActiveUserCount("SALES", isAdmin);
  const engineers = useActiveUserCount("ENGINEER", isAdmin);
  const fieldStaff = sales === undefined || engineers === undefined ? undefined : sales + engineers;

  return (
    <div className="page">
      <header className="page-header">
        <div>
          <h1>Overview</h1>
          <p>Welcome back{user ? `, ${user.full_name.split(" ")[0]}` : ""}.</p>
        </div>
        {isAdmin && (
          <div className="page-actions">
            <Button icon={<UserAddOutlined />} onClick={() => void navigate("/users")}>
              Add user
            </Button>
            <Button type="primary" icon={<PlusOutlined />} onClick={() => void navigate("/tags")}>
              Create tags
            </Button>
          </div>
        )}
      </header>
      {overview.error && (
        <LoadError error={overview.error} onRetry={overview.refetch} style={{ marginBottom: 24 }} />
      )}

      <div className="kpi-grid" data-tour="kpis">
        <Kpi
          label="Open alerts"
          value={alerts?.open}
          hint={alerts ? `${alerts.exceptions} exceptions` : "Problems to review"}
          icon={<AlertOutlined />}
          tone={alerts && alerts.exceptions > 0 ? "red" : "grey"}
          to="/alerts"
        />
        <Kpi
          label="Consoles"
          value={stats?.consoles}
          hint={stats ? `${stats.registrations_30d} registered in the last 30 days` : "In service"}
          icon={<DesktopOutlined />}
          tone="navy"
          to="/consoles"
        />
        <Kpi
          label="Verified recently"
          value={stats ? `${stats.verified_recently_pct}%` : undefined}
          hint={
            stats
              ? `${stats.verified_recently} of ${stats.consoles} had a successful visit in the last ${stats.overdue_after_days} days`
              : "Successful visit in the overdue period"
          }
          icon={<CheckCircleOutlined />}
          tone="teal"
        />
        <Kpi
          label="Overdue"
          value={stats?.overdue}
          hint={stats ? `No visit in ${stats.overdue_after_days} days` : "No recent visit"}
          icon={<ClockCircleOutlined />}
          tone={stats && stats.overdue > 0 ? "red" : "grey"}
          to="/consoles?overdue=true"
        />
        <Kpi
          label="Visits (30 days)"
          value={stats?.visits_30d}
          hint={
            stats
              ? `${stats.visits_7d} this week · ${stats.without_tag_pct_30d}% without the tag`
              : "Verification visits"
          }
          icon={<HistoryOutlined />}
          tone="blue"
          to="/visits"
        />
      </div>

      <Card
        data-tour="map"
        title="Console map"
        className="section-card"
        size="small"
        extra={<Link to="/consoles?view=map">Open map view</Link>}
      >
        {mapPoints && mapPoints.items.length > 0 ? (
          <LazyConsoleMap
            label="Map of consoles coloured by status"
            markers={consoleMarkers(mapPoints.items)}
            cluster
            height={380}
            onSelect={(id) => void navigate(`/consoles/${id}`)}
          />
        ) : (
          <Empty
            image={Empty.PRESENTED_IMAGE_SIMPLE}
            description="No consoles with a recorded position yet"
          />
        )}
      </Card>

      <div className="overview-grid">
        <Card title="Console status" className="section-card" size="small">
          {stats && stats.consoles > 0 ? (
            <>
              <div className="status-bar" role="img" aria-label="Console status breakdown">
                {STATUS_ORDER.map((status) => {
                  const count = stats.by_status[status] ?? 0;
                  return count > 0 ? (
                    <span
                      key={status}
                      className={`status-bar-part status-${status.toLowerCase()}`}
                      style={{ flexGrow: count }}
                    />
                  ) : null;
                })}
              </div>
              <ul className="status-legend">
                {STATUS_ORDER.map((status) => (
                  <li key={status}>
                    <Link to={`/consoles?status=${status}`}>
                      <span className={`legend-dot status-${status.toLowerCase()}`} />
                      {assetStatusMeta[status].label}
                      <strong>{stats.by_status[status] ?? 0}</strong>
                    </Link>
                  </li>
                ))}
              </ul>
            </>
          ) : (
            <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="No consoles registered yet" />
          )}
        </Card>

        <Card
          data-tour="attention"
          title="Needs attention"
          className="section-card"
          size="small"
          extra={<Link to="/alerts">All alerts</Link>}
        >
          {exceptions && exceptions.items.length > 0 ? (
            <ul className="attention-list">
              {exceptions.items.map((a) => (
                <li key={a.id}>
                  <Link to={`/alerts?alert=${a.id}`}>
                    <strong>{a.title}</strong>
                    {a.asset && <span className="mono"> · {a.asset.serial_number}</span>}
                  </Link>
                  <div className="muted-small">{a.message}</div>
                </li>
              ))}
            </ul>
          ) : (
            <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="No open exceptions" />
          )}
          {stats && stats.overdue > 0 && (
            <Link to="/consoles?overdue=true" className="attention-more">
              {stats.overdue} console{stats.overdue === 1 ? " is" : "s are"} overdue for a visit
            </Link>
          )}
        </Card>
      </div>

      <Card
        title="Recent visits"
        className="section-card"
        size="small"
        extra={<Link to="/visits">All visits</Link>}
      >
        {stats && stats.recent_visits.length > 0 ? (
          <ul className="recent-list">
            {stats.recent_visits.map((v) => (
              <li key={v.id}>
                <ToneTag tone={visitStatusMeta[v.status].tone}>
                  {visitStatusMeta[v.status].label}
                </ToneTag>
                {v.console ? (
                  <Link to={`/consoles/${v.console.id}`} className="mono">
                    {v.console.serial_number}
                  </Link>
                ) : (
                  <span>—</span>
                )}
                <span className="muted-small">
                  {v.console?.hospital?.name ?? ""}
                  {v.engineer && ` · ${v.engineer.full_name}`} · {formatRelative(v.created_at)}
                </span>
              </li>
            ))}
          </ul>
        ) : (
          <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="No visits yet" />
        )}
      </Card>

      <h2 className="section-heading">Tags and staff</h2>
      <div className="kpi-grid">
        <Kpi
          label="Tags on consoles"
          value={active}
          hint="Registered and in use"
          icon={<CheckCircleOutlined />}
          tone="teal"
        />
        <Kpi
          label="Tags ready to use"
          value={unassigned}
          hint="Created, not yet registered"
          icon={<TagsOutlined />}
          tone="blue"
        />
        <Kpi
          label="Revoked tags"
          value={revoked}
          hint="Lost, damaged or replaced"
          icon={<StopOutlined />}
          tone="grey"
        />
        {isAdmin && (
          <Kpi
            label="Field staff"
            value={fieldStaff}
            hint={
              sales === undefined || engineers === undefined
                ? "Active sales and engineers"
                : `${sales} sales · ${engineers} engineers`
            }
            icon={<TeamOutlined />}
            tone="navy"
          />
        )}
      </div>
    </div>
  );
}
