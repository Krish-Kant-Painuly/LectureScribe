"use client";

import { PanelLeftClose, PanelLeftOpen, History, House, Subtitles, UserRound, Youtube } from "lucide-react";
import { Logo } from "./Logo";

export type AppView = "home" | "video" | "youtube" | "recent";

export function AppSidebar({
  open,
  activeView,
  onToggle,
  onNavigate,
  onSignIn,
}: {
  open: boolean;
  activeView: AppView;
  onToggle: () => void;
  onNavigate: (view: AppView) => void;
  onSignIn: () => void;
}) {
  return (
    <aside className={`app-sidebar ${open ? "open" : "collapsed"}`}>
      <div className="sidebar-brand">
        <button
          className="sidebar-toggle"
          type="button"
          aria-label={open ? "Close side panel" : "Open side panel"}
          title={open ? "Close side panel" : "Open side panel"}
          aria-expanded={open}
          onClick={onToggle}
        >
          {open ? <PanelLeftClose size={19} /> : <PanelLeftOpen size={19} />}
        </button>
        {open && <Logo />}
      </div>

      <nav className="sidebar-navigation" aria-label="Main navigation">
        <button className={activeView === "home" ? "active" : ""} aria-current={activeView === "home" ? "page" : undefined} onClick={() => onNavigate("home")}>
          <House size={17} /><span>Home</span>
        </button>
        <button className={activeView === "video" ? "active" : ""} aria-current={activeView === "video" ? "page" : undefined} onClick={() => onNavigate("video")}>
          <Subtitles size={17} /><span>Video to Text</span>
        </button>
        <button className={activeView === "youtube" ? "active" : ""} aria-current={activeView === "youtube" ? "page" : undefined} onClick={() => onNavigate("youtube")}>
          <Youtube size={17} /><span>YouTube Video to Text</span>
        </button>
      </nav>

      <div className="sidebar-section-link">
        <button className={activeView === "recent" ? "active" : ""} aria-current={activeView === "recent" ? "page" : undefined} onClick={() => onNavigate("recent")}>
          <History size={17} /><span>Recent Work</span>
        </button>
      </div>

      <button className="sidebar-account" type="button" onClick={onSignIn}>
        <UserRound size={18} />
        <span>Sign In</span>
      </button>
    </aside>
  );
}
