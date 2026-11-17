import { Skeleton } from "antd";
import { lazy, Suspense, useState, type ComponentProps } from "react";

import type { ConsoleMap as ConsoleMapType } from "./ConsoleMap";
import { googleUsable, markGoogleBroken } from "./mapProvider";

// Each map library loads only when a map is shown (keeps the first page light).
const OsmMap = lazy(() => import("./ConsoleMap").then((m) => ({ default: m.ConsoleMap })));
const GoogleMap = lazy(() =>
  import("./GoogleConsoleMap").then((m) => ({ default: m.GoogleConsoleMap })),
);

type MapProps = ComponentProps<typeof ConsoleMapType>;

/** The dashboard map (E13-4): Google Maps when configured, OpenStreetMap otherwise or on failure. */
export function LazyConsoleMap(props: MapProps) {
  const [google, setGoogle] = useState(googleUsable);
  const fallback = <Skeleton.Node active style={{ width: "100%", height: props.height ?? 420 }} />;
  return (
    <Suspense fallback={fallback}>
      {google ? (
        <GoogleMap
          {...props}
          onFailure={() => {
            markGoogleBroken();
            setGoogle(false);
          }}
        />
      ) : (
        <OsmMap {...props} />
      )}
    </Suspense>
  );
}
