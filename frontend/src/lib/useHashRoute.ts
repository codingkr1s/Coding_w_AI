import { useCallback, useEffect, useState } from "react";

export interface Route {
  projectId: string | null;
  view: string;
}

function parse(hash: string): Route {
  const parts = hash.replace(/^#\/?/, "").split("/").filter(Boolean);
  if (parts[0] === "p" && parts[1]) {
    return { projectId: parts[1], view: parts[2] === "trace" ? "blueprint" : parts[2] ?? "overview" };
  }
  return { projectId: null, view: "home" };
}

/** Tiny hash router: #/ (home) and #/p/<project>/<view>. */
export function useHashRoute() {
  const [route, setRoute] = useState<Route>(() => parse(window.location.hash));

  useEffect(() => {
    const onChange = () => setRoute(parse(window.location.hash));
    window.addEventListener("hashchange", onChange);
    return () => window.removeEventListener("hashchange", onChange);
  }, []);

  const navigate = useCallback((projectId: string | null, view?: string) => {
    window.location.hash = projectId ? `#/p/${projectId}/${view ?? "overview"}` : "#/";
  }, []);

  return { route, navigate };
}
