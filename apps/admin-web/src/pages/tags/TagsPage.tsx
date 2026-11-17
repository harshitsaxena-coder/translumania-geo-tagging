import { MoreOutlined, PlusOutlined, SearchOutlined } from "@ant-design/icons";
import { formatRelative, tones } from "@geo/ui";
import { Button, Card, Dropdown, Input, Select, Space, Table, Tag as Pill } from "antd";
import type { TableProps } from "antd";
import { useMemo, useState } from "react";

import { useSession } from "@geo/react-session";
import { EmptyText, LoadError } from "../../components/states";
import { useDebouncedValue } from "../../lib/useDebouncedValue";
import { CreateTagsModal } from "./CreateTagsModal";
import { ReplaceTagModal, RevokeTagModal } from "./TagActionModals";
import { tagStatusMeta, useTags, type Tag, type TagFilters, type TagStatus } from "./queries";

const PAGE_SIZE = 25;

const STATUS_FILTER = [
  { value: "", label: "Any status" },
  ...(Object.keys(tagStatusMeta) as TagStatus[]).map((value) => ({
    value,
    label: tagStatusMeta[value].label,
  })),
];

export default function TagsPage() {
  const session = useSession();
  const isAdmin = session.status === "signed-in" && session.user.role === "ADMIN";
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState("");
  const [page, setPage] = useState(1);
  const [creating, setCreating] = useState(false);
  const [revoking, setRevoking] = useState<Tag | null>(null);
  const [replacing, setReplacing] = useState<Tag | null>(null);

  const q = useDebouncedValue(search.trim(), 300);
  const filters = useMemo<TagFilters>(
    () => ({
      q: q || undefined,
      status: (status || undefined) as TagStatus | undefined,
      limit: PAGE_SIZE,
      offset: (page - 1) * PAGE_SIZE,
    }),
    [q, status, page],
  );
  const { data, isLoading, isFetching, error, refetch } = useTags(filters);

  const columns: TableProps<Tag>["columns"] = [
    {
      title: "Tag",
      dataIndex: "code",
      render: (code: string) => <span className="mono">{code}</span>,
    },
    {
      title: "Status",
      dataIndex: "status",
      render: (s: TagStatus) => {
        const meta = tagStatusMeta[s];
        const tone = tones[meta.tone];
        return (
          <Pill variant="filled" style={{ background: tone.bg, color: tone.fg, fontWeight: 600 }}>
            {meta.label}
          </Pill>
        );
      },
    },
    {
      title: "Console",
      key: "console",
      render: (_, t) =>
        t.asset ? (
          <div>
            <div className="mono">{t.asset.serial_number}</div>
            {t.asset.hospital && (
              <div style={{ fontSize: 12, color: "#667085" }}>
                {t.asset.hospital.name}, {t.asset.hospital.city}
              </div>
            )}
          </div>
        ) : (
          "—"
        ),
    },
    {
      title: "Assigned",
      dataIndex: "assigned_at",
      render: (v: string | null) => (v ? formatRelative(v) : "—"),
      responsive: ["md"],
    },
    {
      title: "Note",
      key: "note",
      responsive: ["lg"],
      render: (_, t) =>
        t.status === "REVOKED" ? (
          <span style={{ color: "#667085" }}>
            {t.revoke_reason}
            {t.replaced_by_id ? " (replaced)" : ""}
          </span>
        ) : null,
    },
    ...(isAdmin
      ? [
          {
            title: <span className="sr-only">Actions</span>,
            key: "actions",
            align: "right" as const,
            render: (_: unknown, t: Tag) =>
              t.status === "REVOKED" ? null : (
                <Dropdown
                  trigger={["click"]}
                  menu={{
                    items: [
                      ...(t.status === "ACTIVE" ? [{ key: "replace", label: "Replace tag" }] : []),
                      { key: "revoke", label: "Revoke", danger: true },
                    ],
                    onClick: ({ key }) => {
                      if (key === "replace") setReplacing(t);
                      if (key === "revoke") setRevoking(t);
                    },
                  }}
                >
                  <Button
                    type="text"
                    icon={<MoreOutlined />}
                    aria-label={`Actions for ${t.code}`}
                  />
                </Dropdown>
              ),
          },
        ]
      : []),
  ];

  return (
    <div className="page">
      <header className="page-header">
        <div>
          <h1>NFC tags</h1>
          <p>Every physical tag, the console it is on, and its history.</p>
        </div>
        {isAdmin && (
          <Button
            type="primary"
            data-tour="create-tags"
            icon={<PlusOutlined />}
            onClick={() => setCreating(true)}
          >
            Create tags
          </Button>
        )}
      </header>

      <Card styles={{ body: { padding: 0 } }}>
        <Space wrap style={{ padding: 16 }}>
          <Input
            aria-label="Search tags"
            allowClear
            prefix={<SearchOutlined style={{ color: "#667085" }} />}
            placeholder="Search tag code or console serial"
            value={search}
            maxLength={64}
            onChange={(e) => {
              setSearch(e.target.value);
              setPage(1);
            }}
            style={{ width: 280 }}
          />
          <Select
            aria-label="Filter by status"
            value={status}
            options={STATUS_FILTER}
            onChange={(v) => {
              setStatus(v);
              setPage(1);
            }}
            style={{ width: 160 }}
          />
        </Space>
        {error && <LoadError error={error} onRetry={refetch} style={{ margin: "0 16px 16px" }} />}
        <Table<Tag>
          rowKey="id"
          columns={columns}
          dataSource={data?.items ?? []}
          loading={isLoading || isFetching}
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
                filtered={Boolean(q || status)}
                onClear={() => {
                  setSearch("");
                  setStatus("");
                  setPage(1);
                }}
                filteredText="No tags match these filters"
                emptyText="No tags yet"
              />
            ),
          }}
        />
      </Card>

      {isAdmin && (
        <>
          <CreateTagsModal open={creating} onClose={() => setCreating(false)} />
          <RevokeTagModal tag={revoking} onClose={() => setRevoking(null)} />
          <ReplaceTagModal tag={replacing} onClose={() => setReplacing(null)} />
        </>
      )}
    </div>
  );
}
