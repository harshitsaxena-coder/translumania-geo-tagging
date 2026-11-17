import { CheckOutlined, QuestionCircleOutlined } from "@ant-design/icons";
import { Dropdown, type MenuProps } from "antd";
import { useState } from "react";
import { useNavigate } from "react-router";

import { useGuide } from "./guideContext";
import { autoToursOn, setAutoTours, type TourId } from "./tours";

/** Sidebar "Help": replay a tour, or stop tours from starting by themselves (E12-16). */
export function HelpMenu() {
  const { tours, start } = useGuide();
  const navigate = useNavigate();
  const [auto, setAuto] = useState(autoToursOn);
  const menu: MenuProps = {
    items: [
      { key: "help", label: "Step-by-step guides" },
      { type: "divider" },
      { type: "group", label: "Guided tours" },
      ...tours.map((t) => ({ key: `tour:${t.id}`, label: t.title })),
      { type: "divider" },
      {
        key: "auto",
        icon: auto ? <CheckOutlined /> : <span className="menu-icon-space" />,
        label: "Show tours automatically",
      },
    ],
    onClick: ({ key }) => {
      if (key === "help") {
        void navigate("/help");
      } else if (key === "auto") {
        setAutoTours(!auto);
        setAuto(!auto);
      } else if (key.startsWith("tour:")) {
        start(key.slice(5) as TourId);
      }
    },
  };
  return (
    <Dropdown menu={menu} placement="topLeft" trigger={["click"]}>
      <button type="button" className="help-button" data-tour="help">
        <QuestionCircleOutlined /> Help
      </button>
    </Dropdown>
  );
}
