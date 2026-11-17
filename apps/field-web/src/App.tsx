import type { GeoApi } from "@geo/api-client";
import { ApiProvider } from "@geo/react-session";
import { Suspense, useEffect, useState } from "react";
import { createBrowserRouter, RouterProvider } from "react-router";

import { Loading } from "./pages/Loading";
import { routes } from "./routes";

export function App({ geo }: { geo: GeoApi }) {
  const [router] = useState(() => createBrowserRouter(routes));
  useEffect(() => {
    void geo.session.restore();
  }, [geo]);

  return (
    <ApiProvider value={geo}>
      <Suspense fallback={<Loading />}>
        <RouterProvider router={router} />
      </Suspense>
    </ApiProvider>
  );
}
