import { ApiError, errorMessage } from "@geo/api-client";
import { AuditOutlined, TagsOutlined, TeamOutlined } from "@ant-design/icons";
import { Alert, Button, Form, Input } from "antd";
import { useState } from "react";
import { Navigate, useLocation, useNavigate } from "react-router";

import { useGeo, useSession } from "@geo/react-session";
import { BrandMark } from "../layout/BrandMark";

interface LoginValues {
  email: string;
  password: string;
}

function safeRedirect(from: unknown): string {
  // Only same-app relative paths: never redirect to another origin after login.
  return typeof from === "string" && from.startsWith("/") && !from.startsWith("//") ? from : "/";
}

export default function LoginPage() {
  const session = useSession();
  const { session: actions } = useGeo();
  const navigate = useNavigate();
  const location = useLocation();
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const target = safeRedirect((location.state as { from?: unknown } | null)?.from);

  if (session.status === "signed-in") return <Navigate to={target} replace />;

  const onFinish = async ({ email, password }: LoginValues) => {
    setSubmitting(true);
    setError(null);
    try {
      await actions.login(email, password);
      void navigate(target, { replace: true });
    } catch (err) {
      setError(
        err instanceof ApiError && err.status === 422
          ? "Enter a valid email and password."
          : errorMessage(err),
      );
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="auth">
      <aside className="auth-brand">
        <div className="brand brand-lg">
          <BrandMark size={44} />
          <div>
            <div className="brand-name">Geo Tagging</div>
            <div className="brand-client">Translumania · Admin</div>
          </div>
        </div>
        <div className="auth-pitch">
          <h1>The registry of every IVL console in the field.</h1>
          <p>Manage NFC tags and field accounts, and follow every registration and visit.</p>
          <ul className="auth-points">
            <li>
              <span className="auth-point-icon">
                <TagsOutlined />
              </span>
              Create, print and track NFC tags
            </li>
            <li>
              <span className="auth-point-icon">
                <TeamOutlined />
              </span>
              Manage sales and service engineer accounts
            </li>
            <li>
              <span className="auth-point-icon">
                <AuditOutlined />
              </span>
              Every change is recorded in the audit log
            </li>
          </ul>
        </div>
        <p className="auth-foot">Authorised Translumania staff only.</p>
      </aside>
      <main className="auth-main">
        <div className="auth-card">
          <h2>Sign in</h2>
          <p className="auth-sub">Use your administrator or viewer account.</p>
          {error && (
            <Alert type="error" title={error} showIcon style={{ marginBottom: 16 }} role="alert" />
          )}
          <Form<LoginValues>
            layout="vertical"
            requiredMark={false}
            onFinish={onFinish}
            disabled={submitting}
            size="large"
          >
            <Form.Item
              label="Email"
              name="email"
              rules={[{ required: true, type: "email", message: "Enter a valid email address" }]}
            >
              <Input autoComplete="username" autoFocus inputMode="email" />
            </Form.Item>
            <Form.Item
              label="Password"
              name="password"
              rules={[{ required: true, message: "Enter your password" }]}
            >
              <Input.Password autoComplete="current-password" />
            </Form.Item>
            <Button type="primary" htmlType="submit" block size="large" loading={submitting}>
              Sign in
            </Button>
          </Form>
        </div>
      </main>
    </div>
  );
}
