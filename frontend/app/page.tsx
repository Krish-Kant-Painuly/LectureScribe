"use client";

import { useCallback, useEffect, useState } from "react";
import { BookOpen, CheckCircle2, Command, Info, PanelLeftClose, PanelLeftOpen, ShieldCheck, X } from "lucide-react";

import { AppSidebar, type AppView } from "../components/AppSidebar";
import { FailedWorkspace, ProcessingWorkspace, ResultWorkspace } from "../components/ResultWorkspace";
import { HomeLanding } from "../components/HomeLanding";
import { RecentWorkPage } from "../components/RecentWorkPage";
import { SignInDialog } from "../components/SignInDialog";
import { UploadPanel } from "../components/UploadPanel";
import { api } from "../lib/api";
import { HistoryItem, JobStatus, Transcript } from "../lib/types";

export default function Home() {
  const [job, setJob] = useState<JobStatus | null>(null);
  const [transcript, setTranscript] = useState<Transcript | null>(null);
  const [history, setHistory] = useState<HistoryItem[]>([]);
  const [notice, setNotice] = useState("");
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const [sidebarOpen, setSidebarOpen] = useState(true);
  const [activeView, setActiveView] = useState<AppView>("home");
  const [signInOpen, setSignInOpen] = useState(false);

  const loadHistory = useCallback(() => {
    api.history().then((response) => setHistory(response.jobs)).catch(() => undefined);
  }, []);

  const loadJob = useCallback((id: string) => {
    api.status(id).then(setJob).catch((error) => setNotice(error.message));
    api.transcript(id).then(setTranscript).catch(() => setTranscript(null));
  }, []);

  useEffect(() => { loadHistory(); }, [loadHistory]);

  useEffect(() => {
    if (window.matchMedia("(max-width: 900px)").matches) setSidebarOpen(false);
  }, []);

  useEffect(() => {
    if (!job || ["completed", "failed"].includes(job.state)) return;
    const timer = window.setInterval(() => {
      api.status(job.job_id).then((next) => {
        setJob(next);
        if (next.state === "completed") {
          api.transcript(job.job_id).then(setTranscript);
          loadHistory();
        }
      }).catch((error) => setNotice(error.message));
    }, 2000);
    return () => window.clearInterval(timer);
  }, [job, loadHistory]);

  const upload = async (file: File) => {
    setNotice("");
    try {
      const created = await api.upload(file);
      setJob({
        job_id: created.job_id,
        state: "queued",
        filename: file.name,
        progress: 3,
        message: "Queued for processing",
        artifacts: { txt: false, srt: false, json: false, notes: false, summary: false },
        stages: {
          audio: { status: "pending" },
          transcription: { status: "pending" },
          artifacts: { status: "pending" },
          notes: { status: "idle" },
          summary: { status: "idle" },
        },
        warnings: [],
        version: 2,
        media_ext: "",
        size_bytes: file.size,
        created_at: new Date().toISOString(),
        updated_at: new Date().toISOString(),
      });
      setTranscript(null);
      loadHistory();
    } catch (error) {
      setNotice(error instanceof Error ? error.message : "Upload failed");
    }
  };

  const reset = () => {
    setJob(null);
    setTranscript(null);
    setNotice("");
    loadHistory();
  };

  const removeRecording = async (jobId: string, filename: string) => {
    if (!window.confirm(`Delete “${filename}” and its saved recording, transcript, notes, and summary? This cannot be undone.`)) return;
    const wasOpen = job?.job_id === jobId;
    if (wasOpen) {
      setJob(null);
      setTranscript(null);
    }
    setDeletingId(jobId);
    setNotice("");
    try {
      if (wasOpen) await new Promise<void>((resolve) => window.setTimeout(resolve, 50));
      await api.deleteJob(jobId);
      setHistory((items) => items.filter((item) => item.job_id !== jobId));
      setNotice(`Deleted ${filename}.`);
      loadHistory();
    } catch (error) {
      setNotice(error instanceof Error ? error.message : "Could not delete this recording.");
    } finally {
      setDeletingId(null);
    }
  };

  const deleteRecording = (item: HistoryItem) => removeRecording(item.job_id, item.filename);

  const renameRecording = async (item: HistoryItem) => {
    const currentName = item.filename.replace(/\.[^/.]+$/, "");
    const name = window.prompt("Rename recording (file extension stays the same)", currentName)?.trim();
    if (!name || name === currentName) return;
    try {
      const updated = await api.renameJob(item.job_id, name);
      setHistory((items) => items.map((existing) => existing.job_id === item.job_id ? { ...existing, filename: updated.filename } : existing));
      if (job?.job_id === item.job_id) setJob(updated);
      setNotice("Recording renamed.");
    } catch (error) {
      setNotice(error instanceof Error ? error.message : "Could not rename this recording.");
    }
  };

  const startTranscribing = () => {
    if (job) reset();
    setActiveView("video");
    window.scrollTo({ top: 0, behavior: "smooth" });
  };

  const transcriptionView = job?.state === "completed" ? (
    <ResultWorkspace
      job={job}
      transcript={transcript}
      onRefresh={() => loadJob(job.job_id)}
      onDelete={() => removeRecording(job.job_id, job.filename)}
      deleting={deletingId === job.job_id}
    />
  ) : job?.state === "failed" ? (
    <FailedWorkspace job={job} onReset={reset} />
  ) : job ? (
    <ProcessingWorkspace job={job} />
  ) : (
    <div className="home-content">
      <div className="hero-copy">
        <div className="eyebrow">A QUIETER WAY TO STUDY</div>
        <h1>Make your lectures<br /><em>legible.</em></h1>
        <p>Drop in a recording. Get the words, the structure and the bits worth remembering.</p>
        <div className="hero-proof"><span><ShieldCheck size={16} /> Runs locally</span><span><CheckCircle2 size={16} /> No account needed</span></div>
      </div>
      <UploadPanel onUpload={upload} />
      <div className="feature-row">
        <div><BookOpen size={18} /><strong>Transcript first</strong><span>Readable, timestamped, downloadable.</span></div>
        <div><Command size={18} /><strong>Study on demand</strong><span>Notes and summary when you ask.</span></div>
        <div><Info size={18} /><strong>Made for lectures</strong><span>Handles long recordings with care.</span></div>
      </div>
    </div>
  );

  const currentView = activeView === "home" ? (
    <HomeLanding onStart={startTranscribing} onYoutube={() => setActiveView("youtube")} />
  ) : activeView === "video" ? (
    transcriptionView
  ) : activeView === "recent" ? (
    <RecentWorkPage
      items={history}
      selected={job?.job_id}
      deletingId={deletingId}
      onSelect={(item) => { setActiveView("video"); loadJob(item.job_id); }}
      onDelete={deleteRecording}
      onRename={renameRecording}
    />
  ) : (
    <div className="tool-placeholder">
      <div className="placeholder-icon"><span className="youtube-placeholder-mark">▶</span></div>
      <div className="eyebrow">COMING SOON</div>
      <h1>YouTube Video to Text</h1>
      <p>Paste a YouTube link here in a future update. For now, use Video to Text to upload a recording from your device.</p>
      <button className="primary-button" onClick={() => setActiveView("video")}>Go to Video to Text</button>
    </div>
  );

  const toggleSidebar = () => setSidebarOpen((open) => !open);

  return (
    <main className="app-shell">
      <AppSidebar
        open={sidebarOpen}
        activeView={activeView}
        onToggle={toggleSidebar}
        onNavigate={(view) => {
          setActiveView(view);
          if (view === "recent") loadHistory();
        }}
        onSignIn={() => setSignInOpen(true)}
      />
      <header className={`topbar ${sidebarOpen ? "sidebar-open" : "sidebar-collapsed"}`}>
        <button className="mobile-sidebar-toggle" type="button" aria-label={sidebarOpen ? "Close side panel" : "Open side panel"} onClick={toggleSidebar}>
          {sidebarOpen ? <PanelLeftClose size={19} /> : <PanelLeftOpen size={19} />}
        </button>
        <span className="mobile-page-title">LectureScribe</span>
      </header>
      <div className={`app-layout ${sidebarOpen ? "sidebar-open" : "sidebar-collapsed"}`}>
        <button className="sidebar-scrim" aria-label="Close side panel" onClick={() => setSidebarOpen(false)} />
        <section className="main-stage">
          {notice && <div className="notice"><Info size={16} />{notice}<button onClick={() => setNotice("")}><X size={15} /></button></div>}
          {currentView}
        </section>
      </div>
      <footer className={sidebarOpen ? "sidebar-open" : "sidebar-collapsed"}>
        <span>LectureScribe</span>
        <span>Built for thoughtful learning.</span>
        <span>Made for the long haul.</span>
      </footer>
      <SignInDialog open={signInOpen} onClose={() => setSignInOpen(false)} />
    </main>
  );
}
