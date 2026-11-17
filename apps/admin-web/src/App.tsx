import type { GeoApi } from "@geo/api-client";
import { ApiProvider } from "@geo/react-session";
import { QueryClientProvider } from "@tanstack/react-query";
import { App as AntApp, ConfigProvider, Spin } from "antd";
import { Suspense, useEffect, useState } from "react";
import { createBrowserRouter, RouterProvider } from "react-router";

import { makeQueryClient } from "./lib/queryClient";
import { routes } from "./routes";
import { theme } from "./theme";

const fallback = (
  <div className="center-screen" role="status">
    <Spin size="large" />
  </div>
);

export function App({ geo }: { geo: GeoApi }) {
  const [queryClient] = useState(makeQueryClient);
  const [router] = useState(() => createBrowserRouter(routes));

  useEffect(() => {
    void geo.session.restore();
    // Drop cached data from the previous user the moment the session ends.
    return geo.session.subscribe(() => {
      if (geo.session.get().status === "signed-out") queryClient.clear();
    });
  }, [geo, queryClient]);

  return (
    <ConfigProvider theme={theme}>
      <AntApp>
        <ApiProvider value={geo}>
          <QueryClientProvider client={queryClient}>
            <Suspense fallback={fallback}>
              <RouterProvider router={router} />
            </Suspense>
          </QueryClientProvider>
        </ApiProvider>
      </AntApp>
    </ConfigProvider>
  );
}
