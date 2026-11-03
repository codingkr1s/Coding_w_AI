import { useEffect, useState } from "react";

import { Home } from "./components/Home";
import { Workspace } from "./components/Workspace";
import { api } from "./lib/api";
import type { Health } from "./lib/types";
import { useHashRoute } from "./lib/useHashRoute";

export function App() {
  const { route, navigate } = useHashRoute();
  const [health, setHealth] = useState<Health | null>(null);

  useEffect(() => {
    api.health().then(setHealth).catch(() => setHealth(null));
  }, [route.projectId]);

  if (route.projectId) {
    return (
      <Workspace key={route.projectId} projectId={route.projectId} view={route.view} health={health} navigate={navigate} />
    );
  }
  return <Home health={health} navigate={navigate} />;
}
