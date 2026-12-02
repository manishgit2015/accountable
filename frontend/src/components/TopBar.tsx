import { MessageSquare, Plus } from "lucide-react";
import { NavLink } from "react-router";

import { Button } from "./Button";
import { UserMenu } from "./UserMenu";

/** The five sections, in top bar order. Routes and tabs both come from this list. */
export const SECTIONS = [
  { path: "/", label: "Dashboard" },
  { path: "/pipeline", label: "Pipeline" },
  { path: "/deals", label: "Deals" },
  { path: "/contacts", label: "Contacts" },
  { path: "/organizations", label: "Organizations" },
] as const;

interface TopBarProps {
  onAddDeal?: () => void;
  /** Whether the copilot panel is open, and what the Copilot button does (R130). */
  copilotOpen?: boolean;
  onToggleCopilot?: () => void;
}

/**
 * The floating top bar: wordmark, tabs, "Copilot", "Add deal" and the user menu (spec 3.9 Layout, R106, R130).
 * The search box (R120) isn't built yet (spec 17.1); when it is, it goes before the Copilot button.
 */
export function TopBar({ onAddDeal, copilotOpen = false, onToggleCopilot }: TopBarProps) {
  return (
    <header className="topbar">
      <NavLink to="/" className="brand" aria-label="Accountable, dashboard">
        <span className="brand-mark" aria-hidden="true">
          A
        </span>
        Accountable
      </NavLink>
      <nav className="tabs" aria-label="Sections">
        {SECTIONS.map((section) => (
          <NavLink key={section.path} to={section.path} end={section.path === "/"}>
            {section.label}
          </NavLink>
        ))}
      </nav>
      <div className="topbar-right">
        {onToggleCopilot && (
          <Button
            className={copilotOpen ? "copilot-button on" : "copilot-button"}
            aria-pressed={copilotOpen}
            onClick={onToggleCopilot}
          >
            <MessageSquare size={16} aria-hidden="true" />
            Copilot
          </Button>
        )}
        {/* Disabled only when no handler is given (the app always gives one). */}
        <Button variant="primary" onClick={onAddDeal} disabled={!onAddDeal}>
          <Plus size={16} aria-hidden="true" />
          Add deal
        </Button>
        <UserMenu />
      </div>
    </header>
  );
}
