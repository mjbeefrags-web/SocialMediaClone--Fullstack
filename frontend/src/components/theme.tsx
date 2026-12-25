import { Moon, Sun } from "lucide-react";
import { useState } from "react";

export function ThemeButton() {
  const [theme, setTheme] = useState(document.documentElement.dataset.theme);
  const next = theme === "dark" ? "light" : "dark";
  return (
    <button className="icon-button" aria-label={`Switch to ${next} mode`} onClick={() => {
      document.documentElement.dataset.theme = next;
      localStorage.setItem("nocturne-theme", next);
      setTheme(next);
    }}>
      {theme === "dark" ? <Sun /> : <Moon />}
    </button>
  );
}
