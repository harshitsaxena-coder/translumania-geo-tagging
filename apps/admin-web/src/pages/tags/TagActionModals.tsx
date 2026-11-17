import { ApiError, errorMessage } from "@geo/api-client";
import { Alert, App, Form, Input, Modal, Select } from "antd";
import { useState } from "react";

import { useDebouncedValue } from "../../lib/useDebouncedValue";
import { useAssignTag, useReplaceTag, useRevokeTag, useTags, type Tag } from "./queries";

const REASON_RULES = [
  { required: true, whitespace: true, message: "Enter a reason" },
  { min: 3, max: 300, message: "3–300 characters" },
];

function consoleLabel(tag: Tag): string {
  if (!tag.asset) return "no console";
  const where = tag.asset.hospital ? `, ${tag.asset.hospital.name}` : "";
  return `console ${tag.asset.serial_number}${where}`;
}

export function RevokeTagModal({ tag, onClose }: { tag: Tag | null; onClose: () => void }) {
  const [form] = Form.useForm<{ reason: string }>();
  const { message } = App.useApp();
  const revoke = useRevokeTag();
  const [error, setError] = useState<string | null>(null);

  const close = () => {
    form.resetFields();
    setError(null);
    onClose();
  };

  const onFinish = async ({ reason }: { reason: string }) => {
    if (!tag) return;
    try {
      await revoke.mutateAsync({ id: tag.id, reason: reason.trim() });
      void message.success(`Tag ${tag.code} revoked`);
      close();
    } catch (err) {
      setError(errorMessage(err));
    }
  };

  return (
    <Modal
      title={tag ? `Revoke tag ${tag.code}?` : ""}
      open={tag !== null}
      onCancel={close}
      onOk={() => form.submit()}
      okText="Revoke tag"
      okButtonProps={{ danger: true }}
      confirmLoading={revoke.isPending}
      destroyOnHidden
    >
      <p style={{ color: "#475467" }}>
        {tag?.status === "ACTIVE"
          ? `The tag stops working immediately and ${consoleLabel(tag)} will have no active tag. To move the console to a new tag in one step, use Replace instead.`
          : "The tag can never be used. This can't be undone."}
      </p>
      {error && <Alert type="error" title={error} showIcon style={{ marginBottom: 12 }} />}
      <Form form={form} layout="vertical" onFinish={onFinish} requiredMark={false}>
        <Form.Item label="Reason" name="reason" rules={REASON_RULES}>
          <Input.TextArea rows={2} maxLength={300} placeholder="e.g. Tag damaged or lost" />
        </Form.Item>
      </Form>
    </Modal>
  );
}

export function ReplaceTagModal({ tag, onClose }: { tag: Tag | null; onClose: () => void }) {
  const [form] = Form.useForm<{ newTagId: string; reason: string }>();
  const { message } = App.useApp();
  const replace = useReplaceTag();
  const [error, setError] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const q = useDebouncedValue(search.trim(), 300);
  const unassigned = useTags(
    { status: "UNASSIGNED", q: q || undefined, limit: 20, offset: 0 },
    tag !== null,
  );

  const close = () => {
    form.resetFields();
    setError(null);
    setSearch("");
    onClose();
  };

  const onFinish = async ({ newTagId, reason }: { newTagId: string; reason: string }) => {
    if (!tag) return;
    try {
      const created = await replace.mutateAsync({ id: tag.id, newTagId, reason: reason.trim() });
      void message.success(`Console moved from ${tag.code} to ${created.code}`);
      close();
    } catch (err) {
      const field = err instanceof ApiError ? err.fieldErrors().new_tag_id : undefined;
      if (field) form.setFields([{ name: "newTagId", errors: [field] }]);
      else setError(errorMessage(err));
    }
  };

  return (
    <Modal
      title={tag ? `Replace tag ${tag.code}` : ""}
      open={tag !== null}
      onCancel={close}
      onOk={() => form.submit()}
      okText="Replace tag"
      confirmLoading={replace.isPending}
      destroyOnHidden
    >
      <p style={{ color: "#475467" }}>
        {tag &&
          `Moves ${consoleLabel(tag)} to a new tag in one step. ${tag.code} is revoked and stops working.`}
      </p>
      {error && <Alert type="error" title={error} showIcon style={{ marginBottom: 12 }} />}
      <Form form={form} layout="vertical" onFinish={onFinish} requiredMark={false}>
        <Form.Item
          label="New tag"
          name="newTagId"
          rules={[{ required: true, message: "Choose an unassigned tag" }]}
        >
          <Select
            showSearch={{ filterOption: false, onSearch: setSearch }}
            placeholder="Search unassigned tags by code"
            loading={unassigned.isFetching}
            options={(unassigned.data?.items ?? []).map((t) => ({ value: t.id, label: t.code }))}
            notFoundContent={unassigned.isFetching ? "Searching…" : "No unassigned tags"}
          />
        </Form.Item>
        <Form.Item label="Reason" name="reason" rules={REASON_RULES}>
          <Input.TextArea rows={2} maxLength={300} placeholder="e.g. Old tag peeled off" />
        </Form.Item>
      </Form>
    </Modal>
  );
}

/** Fit an unassigned tag to a console that has no tag (from the console's page, E10-6). */
export function FitTagModal({
  console,
  onClose,
}: {
  console: { id: string; serial_number: string } | null;
  onClose: () => void;
}) {
  const [form] = Form.useForm<{ tagId: string }>();
  const { message } = App.useApp();
  const assign = useAssignTag();
  const [error, setError] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const q = useDebouncedValue(search.trim(), 300);
  const unassigned = useTags(
    { status: "UNASSIGNED", q: q || undefined, limit: 20, offset: 0 },
    console !== null,
  );

  const close = () => {
    form.resetFields();
    setError(null);
    setSearch("");
    onClose();
  };

  const onFinish = async ({ tagId }: { tagId: string }) => {
    if (!console) return;
    try {
      const tag = await assign.mutateAsync({ tagId, assetId: console.id });
      void message.success(`Tag ${tag.code} fitted to console ${console.serial_number}`);
      close();
    } catch (err) {
      setError(errorMessage(err));
    }
  };

  return (
    <Modal
      title={console ? `Fit a tag to ${console.serial_number}` : ""}
      open={console !== null}
      onCancel={close}
      onOk={() => form.submit()}
      okText="Fit tag"
      confirmLoading={assign.isPending}
      destroyOnHidden
    >
      <p style={{ color: "#475467" }}>
        Choose the code of the new tag stuck on this console. Its next visit can then start with a
        tap.
      </p>
      {error && <Alert type="error" title={error} showIcon style={{ marginBottom: 12 }} />}
      <Form form={form} layout="vertical" onFinish={onFinish} requiredMark={false}>
        <Form.Item
          label="Tag"
          name="tagId"
          rules={[{ required: true, message: "Choose an unassigned tag" }]}
        >
          <Select
            showSearch={{ filterOption: false, onSearch: setSearch }}
            placeholder="Search unassigned tags by code"
            loading={unassigned.isFetching}
            options={(unassigned.data?.items ?? []).map((t) => ({ value: t.id, label: t.code }))}
            notFoundContent={unassigned.isFetching ? "Searching…" : "No unassigned tags"}
          />
        </Form.Item>
      </Form>
    </Modal>
  );
}
