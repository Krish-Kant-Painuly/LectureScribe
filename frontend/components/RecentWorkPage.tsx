"use client";

import { useState } from "react";
import { Clock3, ChevronRight, FileText, MoreHorizontal, Pencil, Trash2, UserRound } from "lucide-react";
import { HistoryItem } from "../lib/types";

function relative(iso: string) {
  const minutes = Math.max(1, Math.round((Date.now() - new Date(iso).getTime()) / 60000));
  return minutes < 60 ? `${minutes}m ago` : `${Math.round(minutes / 60)}h ago`;
}

export function RecentWorkPage({
  items,
  selected,
  deletingId,
  onSelect,
  onDelete,
  onRename,
  signedIn,
  onSignIn,
}: {
  items: HistoryItem[];
  selected?: string;
  deletingId: string | null;
  onSelect: (item: HistoryItem) => void;
  onDelete: (item: HistoryItem) => void;
  onRename: (item: HistoryItem) => void;
  signedIn: boolean;
  onSignIn: () => void;
}) {
  const [openMenu, setOpenMenu] = useState<string | null>(null);

  return (
    <section className="recent-page">
      <div className="eyebrow">YOUR LIBRARY</div>
      <div className="recent-page-heading">
        <div>
          <h1>Recent Work</h1>
          <p>{signedIn ? "Open a recording to return to its transcript, notes, and summary." : "Sign in to see your saved recordings, transcripts, notes, and summaries."}</p>
        </div>
        {signedIn && <span className="recent-page-count">{items.length} recordings</span>}
      </div>

      {!signedIn ? (
        <div className="recent-page-empty signed-out-library"><UserRound size={24} /><h2>Sign in to view your library</h2><p>Your recordings are saved to your account. Sign in to see your recent work.</p><button className="primary-button" type="button" onClick={onSignIn}>Sign in</button></div>
      ) : items.length === 0 ? (
        <div className="recent-page-empty"><Clock3 size={23} /><p>Your recordings will appear here after you transcribe them.</p></div>
      ) : (
        <div className="recent-page-list">
          {items.map((item) => {
            const canDelete = item.state === "completed" || item.state === "failed" || item.state === "cancelled";
            return (
              <div className={`recent-page-row ${selected === item.job_id ? "selected" : ""}`} key={item.job_id}>
                <button className="recent-page-open" type="button" onClick={() => onSelect(item)}>
                  <span className="history-file"><FileText size={17} /></span>
                  <span className="recent-page-copy">
                    <strong>{item.filename}</strong>
                    <small>{relative(item.created_at)} · {item.state === "completed" ? "Ready" : item.state.replaceAll("_", " ")}</small>
                  </span>
                  <ChevronRight size={17} className="recent-page-arrow" />
                </button>
                <div className="recent-page-actions">
                  <button type="button" className="history-menu-button" aria-label={`Actions for ${item.filename}`} aria-haspopup="menu" aria-expanded={openMenu === item.job_id} onClick={() => setOpenMenu(openMenu === item.job_id ? null : item.job_id)}>
                    <MoreHorizontal size={18} />
                  </button>
                  {openMenu === item.job_id && (
                    <div className="history-menu" role="menu">
                      <button type="button" role="menuitem" onClick={() => { setOpenMenu(null); onRename(item); }}><Pencil size={14} /> Rename</button>
                      <button type="button" role="menuitem" disabled={!canDelete || deletingId === item.job_id} title={canDelete ? undefined : "Available after processing finishes"} onClick={() => { setOpenMenu(null); onDelete(item); }}><Trash2 size={14} /> Delete</button>
                    </div>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      )}
    </section>
  );
}
