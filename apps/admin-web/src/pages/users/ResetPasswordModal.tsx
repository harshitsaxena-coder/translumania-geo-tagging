import { ApiError, errorMessage, type User } from "@geo/api-client";
import { Alert, App, Form, Input, Modal } from "antd";
import { useState } from "react";

import { useResetPassword } from "./queries";

interface Props {
  user: User | null;
  onClose: () => void;
}

export function ResetPasswordModal({ user, onClose }: Props) {
  const [form] = Form.useForm<{ password: string }>();
  const { message } = App.useApp();
  const reset = useResetPassword();
  const [error, setError] = useState<string | null>(null);

  const close = () => {
    form.resetFields();
    setError(null);
    onClose();
  };

  const onFinish = async ({ password }: { password: string }) => {
    if (!user) return;
    setError(null);
    try {
      await reset.mutateAsync({ id: user.id, newPassword: password });
      void message.success("Password reset. The user's other sessions were signed out.");
      close();
    } catch (err) {
      const field = err instanceof ApiError ? err.fieldErrors().new_password : undefined;
      if (field) form.setFields([{ name: "password", errors: [field] }]);
      else setError(errorMessage(err));
    }
  };

  return (
    <Modal
      title={user ? `Reset password for ${user.full_name}` : ""}
      open={user !== null}
      onCancel={close}
      onOk={() => form.submit()}
      okText="Reset password"
      confirmLoading={reset.isPending}
      destroyOnHidden
    >
      <p style={{ color: "#475467" }}>
        This also unlocks the account and signs the user out everywhere.
      </p>
      {error && <Alert type="error" title={error} showIcon style={{ marginBottom: 12 }} />}
      <Form form={form} layout="vertical" onFinish={onFinish}>
        <Form.Item
          label="New password"
          name="password"
          rules={[
            { required: true, message: "Enter a new password" },
            { min: 10, max: 128, message: "10-128 characters" },
          ]}
        >
          <Input.Password autoComplete="new-password" autoFocus />
        </Form.Item>
      </Form>
    </Modal>
  );
}
