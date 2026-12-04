"use client";

import { PanelLeftClose, PanelLeftOpen, History, House, Subtitles, UserRound, Youtube, AudioLines } from "lucide-react";
import { Logo } from "./Logo";
import type { Account } from "../lib/types";

export type AppView = "home" | "video" | "audio" | "youtube" | "recent";

export function AppSidebar({
  open,
  activeView,
  onToggle,
  onNavigate,
  onSignIn,
  onSignOut,
  account,
}: {
  open: boolean;
  activeView: AppView;
  onToggle: () => void;
  onNavigate: (view: AppView) => void;
  onSignIn: () => void;
  onSignOut: () => void;
  account: Account | null;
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
        <button className={activeView === "audio" ? "active" : ""} aria-current={activeView === "audio" ? "page" : undefined} onClick={() => onNavigate("audio")}>
          <AudioLines size={17} /><span>Audio to Text</span>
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

      <button className="sidebar-account" type="button" onClick={account ? onSignOut : onSignIn} title={account ? "Sign out" : "Sign in"}>
        <UserRound size={18} />
        <span>{account ? <><strong>Hi, {account.username}</strong><small>Sign out</small></> : "Sign In"}</span>
      </button>
    </aside>
  );
}
