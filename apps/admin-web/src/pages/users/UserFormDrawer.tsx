import { ApiError, errorMessage, type User } from "@geo/api-client";
import { roleLabel } from "@geo/ui";
import { Alert, App, Button, Drawer, Form, Input, Select, Space } from "antd";
import { useState } from "react";

import { useCreateUser, useUpdateUser, type UserCreate, type UserRole } from "./queries";

const ROLE_OPTIONS = (Object.keys(roleLabel) as UserRole[]).map((value) => ({
  value,
  label: roleLabel[value],
}));

interface FormValues {
  email: string;
  full_name: string;
  mobile?: string;
  role: UserRole;
  region?: string;
  password?: string;
}

interface Props {
  open: boolean;
  user: User | null; // null = create
  onClose: () => void;
}

export function UserFormDrawer({ open, user, onClose }: Props) {
  const [form] = Form.useForm<FormValues>();
  const { message } = App.useApp();
  const create = useCreateUser();
  const update = useUpdateUser();
  const [error, setError] = useState<string | null>(null);
  const editing = user !== null;
  const pending = create.isPending || update.isPending;

  // The parent remounts this component (via `key`) each time it opens, so initial values and
  // error state are always fresh without syncing state in an effect.
  const initialValues: Partial<FormValues> = user
    ? {
        email: user.email,
        full_name: user.full_name,
        mobile: user.mobile ?? undefined,
        role: user.role,
        region: user.region ?? undefined,
      }
    : {};

  const onFinish = async (values: FormValues) => {
    setError(null);
    const optional = (v?: string) => (v?.trim() ? v.trim() : null);
    try {
      if (user) {
        await update.mutateAsync({
          id: user.id,
          body: {
            full_name: values.full_name,
            mobile: optional(values.mobile),
            role: values.role,
            region: optional(values.region),
          },
        });
        void message.success("User updated");
      } else {
        const body: UserCreate = {
          email: values.email,
          full_name: values.full_name,
          role: values.role,
          mobile: optional(values.mobile),
          region: optional(values.region),
          password: values.password ?? "",
        };
        await create.mutateAsync(body);
        void message.success("User created");
      }
      onClose();
    } catch (err) {
      if (err instanceof ApiError) {
        const fields = err.fieldErrors();
        const known = Object.entries(fields).filter(([name]) => name in values);
        if (known.length) {
          form.setFields(
            known.map(([name, msg]) => ({ name: name as keyof FormValues, errors: [msg] })),
          );
          return;
        }
        if (err.code === "email_taken") {
          form.setFields([{ name: "email", errors: [err.message] }]);
          return;
        }
      }
      setError(errorMessage(err));
    }
  };

  return (
    <Drawer
      title={editing ? "Edit user" : "New user"}
      open={open}
      onClose={onClose}
      size={440}
      destroyOnHidden
      footer={
        <Space style={{ float: "right" }}>
          <Button onClick={onClose}>Cancel</Button>
          <Button type="primary" loading={pending} onClick={() => form.submit()}>
            {editing ? "Save changes" : "Create user"}
          </Button>
        </Space>
      }
    >
      {error && <Alert type="error" title={error} showIcon style={{ marginBottom: 16 }} />}
      <Form<FormValues>
        form={form}
        layout="vertical"
        requiredMark="optional"
        onFinish={onFinish}
        initialValues={initialValues}
        disabled={pending}
      >
        <Form.Item
          label="Email"
          name="email"
          rules={[{ required: true, type: "email", message: "Enter a valid email" }]}
        >
          <Input autoComplete="off" disabled={editing} />
        </Form.Item>
        <Form.Item
          label="Full name"
          name="full_name"
          rules={[{ required: true, min: 2, max: 120, whitespace: true }]}
        >
          <Input autoComplete="off" />
        </Form.Item>
        <Form.Item label="Role" name="role" rules={[{ required: true, message: "Select a role" }]}>
          <Select options={ROLE_OPTIONS} placeholder="Select role" />
        </Form.Item>
        <Form.Item
          label="Mobile"
          name="mobile"
          rules={[
            {
              pattern: /^\+?[0-9\s-]{10,20}$/,
              message: "10-15 digits, optionally starting with +",
            },
          ]}
        >
          <Input inputMode="tel" placeholder="+91 98xxxxxxxx" />
        </Form.Item>
        <Form.Item label="Region" name="region" rules={[{ max: 60 }]}>
          <Input placeholder="e.g. North" />
        </Form.Item>
        {!editing && (
          <Form.Item
            label="Initial password"
            name="password"
            extra="At least 10 characters; a short phrase works well. Common passwords are refused. Share it securely; the user can change it after signing in."
            rules={[
              { required: true, message: "Set an initial password" },
              { min: 10, max: 128, message: "10-128 characters" },
            ]}
          >
            <Input.Password autoComplete="new-password" />
          </Form.Item>
        )}
      </Form>
    </Drawer>
  );
}
