import { MoreOutlined, PlusOutlined, SearchOutlined } from "@ant-design/icons";
import { errorMessage, type User } from "@geo/api-client";
import { formatRelative, roleLabel, tones } from "@geo/ui";
import {
  App,
  Button,
  Card,
  Dropdown,
  Input,
  Select,
  Space,
  Table,
  Tag,
  type TableProps,
} from "antd";
import { useMemo, useState } from "react";

import { useSession } from "@geo/react-session";
import { EmptyText, LoadError } from "../../components/states";
import { useDebouncedValue } from "../../lib/useDebouncedValue";
import { ResetPasswordModal } from "./ResetPasswordModal";
import { UserFormDrawer } from "./UserFormDrawer";
import { useUpdateUser, useUsers, type UserFilters, type UserRole } from "./queries";

const PAGE_SIZE = 25;
const ROLE_FILTER = [
  { value: "", label: "All roles" },
  ...(Object.keys(roleLabel) as UserRole[]).map((value) => ({ value, label: roleLabel[value] })),
];
const STATUS_FILTER = [
  { value: "", label: "Any status" },
  { value: "true", label: "Active" },
  { value: "false", label: "Inactive" },
];

export default function UsersPage() {
  const session = useSession();
  const currentUserId = session.status === "signed-in" ? session.user.id : null;
  const { modal, message } = App.useApp();
  const [search, setSearch] = useState("");
  const [role, setRole] = useState<string>("");
  const [active, setActive] = useState<string>("");
  const [page, setPage] = useState(1);
  const [drawer, setDrawer] = useState<{ open: boolean; user: User | null; key: number }>({
    open: false,
    user: null,
    key: 0,
  });
  const [resetFor, setResetFor] = useState<User | null>(null);
  const update = useUpdateUser();

  // Debounced so typing a name sends one request, not one per keystroke.
  const q = useDebouncedValue(search.trim(), 300);
  const filters = useMemo<UserFilters>(
    () => ({
      q: q || undefined,
      role: (role || undefined) as UserRole | undefined,
      active: active === "" ? undefined : active === "true",
      limit: PAGE_SIZE,
      offset: (page - 1) * PAGE_SIZE,
    }),
    [q, role, active, page],
  );
  const { data, isLoading, isFetching, error, refetch } = useUsers(filters);

  const toggleActive = (user: User) => {
    const deactivate = user.is_active;
    modal.confirm({
      title: deactivate ? `Deactivate ${user.full_name}?` : `Reactivate ${user.full_name}?`,
      content: deactivate
        ? "They will be signed out immediately and cannot sign in until reactivated. Their history is kept."
        : "They will be able to sign in again.",
      okText: deactivate ? "Deactivate" : "Reactivate",
      okButtonProps: { danger: deactivate },
      onOk: async () => {
        try {
          await update.mutateAsync({ id: user.id, body: { is_active: !user.is_active } });
          void message.success(deactivate ? "User deactivated" : "User reactivated");
        } catch (err) {
          void message.error(errorMessage(err));
        }
      },
    });
  };

  const columns: TableProps<User>["columns"] = [
    {
      title: "Name",
      key: "name",
      render: (_, u) => (
        <div>
          <div style={{ fontWeight: 600 }}>{u.full_name}</div>
          <div style={{ fontSize: 12, color: "#667085" }}>{u.email}</div>
        </div>
      ),
    },
    { title: "Role", dataIndex: "role", render: (r: UserRole) => roleLabel[r] },
    {
      title: "Region",
      dataIndex: "region",
      render: (r: string | null) => r ?? "—",
      responsive: ["md"],
    },
    {
      title: "Mobile",
      dataIndex: "mobile",
      render: (m: string | null) => m ?? "—",
      responsive: ["lg"],
    },
    {
      title: "Status",
      dataIndex: "is_active",
      render: (isActive: boolean) => {
        const tone = isActive ? tones.success : tones.neutral;
        return (
          <Tag variant="filled" style={{ background: tone.bg, color: tone.fg, fontWeight: 600 }}>
            {isActive ? "Active" : "Inactive"}
          </Tag>
        );
      },
    },
    {
      title: "Last sign-in",
      dataIndex: "last_login_at",
      render: (v: string | null) => formatRelative(v),
      responsive: ["md"],
    },
    {
      title: <span className="sr-only">Actions</span>,
      key: "actions",
      align: "right",
      render: (_, u) => {
        const isSelf = u.id === currentUserId;
        return (
          <Dropdown
            trigger={["click"]}
            menu={{
              items: [
                { key: "edit", label: "Edit" },
                { key: "reset", label: "Reset password" },
                { type: "divider" },
                {
                  key: "toggle",
                  label: u.is_active ? "Deactivate" : "Reactivate",
                  danger: u.is_active,
                  disabled: isSelf,
                },
              ],
              onClick: ({ key }) => {
                if (key === "edit") setDrawer((d) => ({ open: true, user: u, key: d.key + 1 }));
                if (key === "reset") setResetFor(u);
                if (key === "toggle") toggleActive(u);
              },
            }}
          >
            <Button type="text" icon={<MoreOutlined />} aria-label={`Actions for ${u.full_name}`} />
          </Dropdown>
        );
      },
    },
  ];

  return (
    <div className="page">
      <header className="page-header">
        <div>
          <h1>Users</h1>
          <p>Sales, service engineers, administrators and client viewers.</p>
        </div>
        <Button
          type="primary"
          data-tour="add-user"
          icon={<PlusOutlined />}
          onClick={() => setDrawer((d) => ({ open: true, user: null, key: d.key + 1 }))}
        >
          New user
        </Button>
      </header>

      <Card styles={{ body: { padding: 0 } }}>
        <Space wrap style={{ padding: 16 }}>
          <Input
            aria-label="Search users"
            allowClear
            prefix={<SearchOutlined style={{ color: "#667085" }} />}
            placeholder="Search name or email"
            value={search}
            maxLength={100}
            onChange={(e) => {
              setSearch(e.target.value);
              setPage(1);
            }}
            style={{ width: 260 }}
          />
          <Select
            aria-label="Filter by role"
            value={role}
            options={ROLE_FILTER}
            onChange={(v) => {
              setRole(v);
              setPage(1);
            }}
            style={{ width: 180 }}
          />
          <Select
            aria-label="Filter by status"
            value={active}
            options={STATUS_FILTER}
            onChange={(v) => {
              setActive(v);
              setPage(1);
            }}
            style={{ width: 150 }}
          />
        </Space>
        {error && <LoadError error={error} onRetry={refetch} style={{ margin: "0 16px 16px" }} />}
        <Table<User>
          rowKey="id"
          columns={columns}
          dataSource={data?.items ?? []}
          loading={isLoading || isFetching}
          scroll={{ x: 720 }}
          locale={{
            emptyText: (
              <EmptyText
                filtered={Boolean(q || role || active)}
                onClear={() => {
                  setSearch("");
                  setRole("");
                  setActive("");
                  setPage(1);
                }}
                filteredText="No users match these filters"
                emptyText="No users yet"
              />
            ),
          }}
          pagination={{
            current: page,
            pageSize: PAGE_SIZE,
            total: data?.total ?? 0,
            showSizeChanger: false,
            onChange: setPage,
            showTotal: (total) => `${total} users`,
          }}
        />
      </Card>

      <UserFormDrawer
        key={drawer.key}
        open={drawer.open}
        user={drawer.user}
        onClose={() => setDrawer((d) => ({ ...d, open: false }))}
      />
      <ResetPasswordModal user={resetFor} onClose={() => setResetFor(null)} />
    </div>
  );
}
