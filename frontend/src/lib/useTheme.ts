import { useCallback, useEffect, useState } from "react";

export type Theme = "light" | "dark";

function read(): Theme {
  try {
    return localStorage.getItem("wingman-theme") === "dark" ? "dark" : "light";
  } catch {
    return "light";
  }
}

/** Light by default; the choice is stored in localStorage and applied to <html data-theme>. */
export function useTheme() {
  const [theme, setTheme] = useState<Theme>(read);

  useEffect(() => {
    document.documentElement.setAttribute("data-theme", theme);
    try {
      localStorage.setItem("wingman-theme", theme);
    } catch {
      /* private mode: the theme still applies for this session */
    }
  }, [theme]);

  const toggle = useCallback(() => setTheme((t) => (t === "light" ? "dark" : "light")), []);
  return { theme, toggle };
}
