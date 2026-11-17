import {
  AlertOutlined,
  AppstoreOutlined,
  DesktopOutlined,
  BankOutlined,
  HistoryOutlined,
  LogoutOutlined,
  SettingOutlined,
  TagsOutlined,
  TeamOutlined,
} from "@ant-design/icons";
import { initials, roleLabel } from "@geo/ui";
import { Avatar, Badge, Dropdown, Layout, Menu, type MenuProps } from "antd";
import { useState } from "react";
import { Outlet, useLocation, useNavigate } from "react-router";

import { useGeo, useSession } from "@geo/react-session";
import { GuideProvider } from "../guide/GuideProvider";
import { HelpMenu } from "../guide/HelpMenu";
import { useAlertSummary } from "../pages/alerts/queries";
import { BrandMark } from "./BrandMark";

const { Sider, Content } = Layout;

export function AppLayout() {
  const session = useSession();
  const { session: actions } = useGeo();
  const navigate = useNavigate();
  const location = useLocation();
  const [collapsed, setCollapsed] = useState(false);
  const alertSummary = useAlertSummary();

  if (session.status !== "signed-in") return null;
  const { user } = session;

  const items: MenuProps["items"] = [
    { key: "/", icon: <AppstoreOutlined />, label: "Overview" },
    { key: "/consoles", icon: <DesktopOutlined />, label: "Consoles" },
    { key: "/visits", icon: <HistoryOutlined />, label: "Visits" },
    {
      key: "/alerts",
      icon: <AlertOutlined />,
      label: (
        <span className="menu-label">
          Alerts
          {(alertSummary.data?.open ?? 0) > 0 && (
            <Badge
              count={alertSummary.data?.open}
              overflowCount={99}
              color={(alertSummary.data?.exceptions ?? 0) > 0 ? "#D92D20" : "#DC6803"}
              title={`${alertSummary.data?.open} open alerts`}
            />
          )}
        </span>
      ),
    },
    { key: "/tags", icon: <TagsOutlined />, label: "NFC tags" },
    ...(user.role === "ADMIN"
      ? [
          { key: "/hospitals", icon: <BankOutlined />, label: "Hospitals" },
          { key: "/users", icon: <TeamOutlined />, label: "Users" },
          { key: "/settings", icon: <SettingOutlined />, label: "Settings" },
        ]
      : []),
  ];
  const selected =
    ["/consoles", "/visits", "/alerts", "/tags", "/users", "/settings", "/hospitals"].find((path) =>
      location.pathname.startsWith(path),
    ) ?? "/";

  const accountMenu: MenuProps = {
    items: [{ key: "logout", icon: <LogoutOutlined />, label: "Sign out" }],
    onClick: ({ key }) => {
      if (key === "logout")
        void actions.logout().finally(() => void navigate("/login", { replace: true }));
    },
  };

  return (
    <GuideProvider user={user}>
      <Layout style={{ minHeight: "100vh" }}>
        <Sider
          width={232}
          breakpoint="lg"
          collapsedWidth={0}
          collapsed={collapsed}
          onCollapse={setCollapsed}
          className="sider"
        >
          <div className="sider-inner">
            <div className="brand">
              <BrandMark size={36} />
              <div>
                <div className="brand-name">Geo Tagging</div>
                <div className="brand-client">Translumania · Admin</div>
              </div>
            </div>
            <div data-tour="nav" className="sider-nav">
              <Menu
                mode="inline"
                theme="dark"
                selectedKeys={[selected]}
                items={items}
                onClick={({ key }) => void navigate(key)}
                className="sider-menu"
              />
            </div>
            <HelpMenu />
            <Dropdown menu={accountMenu} placement="topLeft" trigger={["click"]}>
              <button type="button" aria-label="Account menu" className="account-button">
                <Avatar className="account-avatar">{initials(user.full_name)}</Avatar>
                <span className="account-text">
                  <span className="account-name">{user.full_name}</span>
                  <span className="account-role">{roleLabel[user.role]}</span>
                </span>
              </button>
            </Dropdown>
          </div>
        </Sider>
        <Content>
          <Outlet />
        </Content>
      </Layout>
    </GuideProvider>
  );
}
