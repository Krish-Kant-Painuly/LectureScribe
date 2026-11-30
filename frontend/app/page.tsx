"use client";

import { useCallback, useEffect, useState } from "react";
import { BookOpen, CheckCircle2, Command, Info, PanelLeftClose, PanelLeftOpen, ShieldCheck } from "lucide-react";

import { AppSidebar, type AppView } from "../components/AppSidebar";
import { FailedWorkspace, ProcessingWorkspace, ResultWorkspace } from "../components/ResultWorkspace";
import { HomeLanding } from "../components/HomeLanding";
import { RecentWorkPage } from "../components/RecentWorkPage";
import { SignInDialog } from "../components/SignInDialog";
import { SignOutDialog } from "../components/SignOutDialog";
import { UploadPanel } from "../components/UploadPanel";
import { YouTubeIntake } from "../components/YouTubeIntake";
import { api } from "../lib/api";
import { Account, HistoryItem, JobStatus, Transcript } from "../lib/types";

export default function Home() {
  const [job, setJob] = useState<JobStatus | null>(null);
  const [transcript, setTranscript] = useState<Transcript | null>(null);
  const [history, setHistory] = useState<HistoryItem[]>([]);
  const [notice, setNotice] = useState<{ message: string; kind: "success" | "error" } | null>(null);
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const [sidebarOpen, setSidebarOpen] = useState(true);
  const [activeView, setActiveView] = useState<AppView>("home");
  const [signInOpen, setSignInOpen] = useState(false);
  const [signOutOpen, setSignOutOpen] = useState(false);
  const [account, setAccount] = useState<Account | null>(null);
  const [authReady, setAuthReady] = useState(false);

  const showNotice = useCallback((message: string, kind: "success" | "error" = "success") => {
    setNotice({ message, kind });
  }, []);

  useEffect(() => {
    if (!notice) return;
    const timer = window.setTimeout(() => setNotice(null), 7000);
    return () => window.clearTimeout(timer);
  }, [notice]);

  const loadHistory = useCallback(() => {
    if (!account) { setHistory([]); return; }
    api.history().then((response) => setHistory(response.jobs)).catch(() => undefined);
  }, [account]);

  const loadJob = useCallback((id: string) => {
    api.status(id).then(setJob).catch((error) => showNotice(error.message, "error"));
    api.transcript(id).then(setTranscript).catch(() => setTranscript(null));
  }, [showNotice]);

  const navigate = useCallback((view: AppView, jobId?: string, replace = false) => {
    setActiveView(view);
    const url = new URL(window.location.href);
    if (view === "home") {
      url.searchParams.delete("view");
      url.searchParams.delete("jobId");
    } else {
      url.searchParams.set("view", view);
      if (view === "video" && jobId) url.searchParams.set("jobId", jobId);
      else url.searchParams.delete("jobId");
    }
    const nextUrl = `${url.pathname}${url.search}${url.hash}`;
    const currentUrl = `${window.location.pathname}${window.location.search}${window.location.hash}`;
    if (nextUrl !== currentUrl) {
      const method = replace ? "replaceState" : "pushState";
      window.history[method]({ ...window.history.state, lectureScribeView: view, lectureScribeJobId: jobId }, "", nextUrl);
    }
    setNotice(null);
    if (view === "recent") loadHistory();
    if (view === "video" && jobId) loadJob(jobId);
    if (view !== "video" || !jobId) {
      setJob(null);
      setTranscript(null);
    }
  }, [loadHistory, loadJob]);

  const syncFromBrowserHistory = useCallback(() => {
    const params = new URLSearchParams(window.location.search);
    const requestedView = params.get("view");
    const view: AppView = requestedView === "video" || requestedView === "youtube" || requestedView === "recent" ? requestedView : "home";
    const jobId = view === "video" ? params.get("jobId") : null;
    setActiveView(view);
    setNotice(null);
    if (view === "recent") loadHistory();
    if (jobId && authReady) {
      if (account) loadJob(jobId);
      else setSignInOpen(true);
    }
    else if (view !== "video" || !jobId) {
      setJob(null);
      setTranscript(null);
    }
  }, [account, authReady, loadHistory, loadJob]);

  useEffect(() => {
    api.me().then(setAccount).catch(() => { setAccount(null); setHistory([]); }).finally(() => setAuthReady(true));
  }, []);

  useEffect(() => { if (account) loadHistory(); }, [account, loadHistory]);

  const handleAuthenticated = (nextAccount: Account) => {
    setAccount(nextAccount);
    setSignInOpen(false);
    api.history().then((response) => setHistory(response.jobs)).catch(() => setHistory([]));
    const params = new URLSearchParams(window.location.search);
    const selectedJob = params.get("jobId");
    if (selectedJob) loadJob(selectedJob);
  };

  const signOut = async () => {
    try {
      await api.logout();
    } catch (error) {
      showNotice(error instanceof Error ? `Could not sign out: ${error.message}` : "Could not sign out. Check that the backend is running and try again.", "error");
      return false;
    }
    setAccount(null);
    setHistory([]);
    setJob(null);
    setTranscript(null);
    navigate("home", undefined, true);
    showNotice("You have signed out.");
    return true;
  };

  useEffect(() => {
    if (window.matchMedia("(max-width: 900px)").matches) setSidebarOpen(false);
  }, []);

  useEffect(() => {
    if (!job || job.state === "failed") return;
    const derivedRunning = [job.stages.summary.status, job.stages.notes.status]
      .some((stage) => stage === "running" || stage === "pending");
    if (job.state === "completed" && !derivedRunning) return;
    const timer = window.setInterval(() => {
      api.status(job.job_id).then((next) => {
        setJob(next);
        if (next.state === "completed" && job.state !== "completed") {
          api.transcript(job.job_id).then(setTranscript);
          loadHistory();
        }
      }).catch((error) => showNotice(error.message, "error"));
    }, 2000);
    return () => window.clearInterval(timer);
  }, [job, loadHistory, showNotice]);

  const upload = async (file: File) => {
    if (!account) { setSignInOpen(true); return; }
    setNotice(null);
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
      navigate("video", created.job_id, true);
      loadHistory();
    } catch (error) {
      showNotice(error instanceof Error ? error.message : "Upload failed", "error");
    }
  };

  const startYoutube = async (url: string) => {
    if (!account) { setSignInOpen(true); return; }
    setNotice(null);
    const created = await api.youtube(url);
    navigate("video", created.job_id);
    const now = new Date().toISOString();
    setJob({
      version: 2,
      job_id: created.job_id,
      state: "queued",
      progress: 3,
      message: "Preparing YouTube transcript",
      filename: created.filename,
      source_type: "youtube",
      youtube_video_id: created.youtube_video_id,
      media_ext: "",
      size_bytes: 0,
      created_at: now,
      updated_at: now,
      artifacts: { txt: false, srt: false, json: false, notes: false, summary: false },
      stages: {
        audio: { status: "idle" },
        transcription: { status: "pending" },
        artifacts: { status: "pending" },
        notes: { status: "idle" },
        summary: { status: "idle" },
      },
      warnings: [],
    });
    setTranscript(null);
    loadHistory();
    loadJob(created.job_id);
    window.scrollTo({ top: 0, behavior: "smooth" });
  };

  const reset = () => {
    setJob(null);
    setTranscript(null);
    setNotice(null);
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
    setNotice(null);
    try {
      if (wasOpen) await new Promise<void>((resolve) => window.setTimeout(resolve, 50));
      await api.deleteJob(jobId);
      setHistory((items) => items.filter((item) => item.job_id !== jobId));
      if (wasOpen) navigate("video", undefined, true);
      showNotice(`Deleted ${filename}.`);
      loadHistory();
    } catch (error) {
      showNotice(error instanceof Error ? error.message : "Could not delete this recording.", "error");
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
      showNotice("Recording renamed.");
    } catch (error) {
      showNotice(error instanceof Error ? error.message : "Could not rename this recording.", "error");
    }
  };

  const startTranscribing = () => {
    if (job) reset();
    navigate("video");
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
    <FailedWorkspace job={job} onReset={() => { reset(); navigate(job.source_type === "youtube" ? "youtube" : "video"); }} />
  ) : job ? (
    <ProcessingWorkspace job={job} />
  ) : (
    <div className="home-content">
      <div className="hero-copy">
        <div className="eyebrow">A QUIETER WAY TO STUDY</div>
        <h1>Make your lectures<br /><em>legible.</em></h1>
        <p>Drop in a recording. Get the words, the structure and the bits worth remembering.</p>
        <div className="hero-proof"><span><ShieldCheck size={16} /> Your work stays private</span><span><CheckCircle2 size={16} /> Sign in to save recordings</span></div>
      </div>
      <UploadPanel onUpload={upload} authenticated={Boolean(account)} onAuthRequired={() => setSignInOpen(true)} />
      <div className="feature-row">
        <div><BookOpen size={18} /><strong>Transcript first</strong><span>Readable, timestamped, downloadable.</span></div>
        <div><Command size={18} /><strong>Study on demand</strong><span>Notes and summary when you ask.</span></div>
        <div><Info size={18} /><strong>Made for lectures</strong><span>Handles long recordings with care.</span></div>
      </div>
    </div>
  );

  useEffect(() => {
    syncFromBrowserHistory();
    window.addEventListener("popstate", syncFromBrowserHistory);
    return () => window.removeEventListener("popstate", syncFromBrowserHistory);
  }, [syncFromBrowserHistory]);

  const currentView = activeView === "home" ? (
    <HomeLanding onStart={startTranscribing} onYoutube={() => navigate("youtube")} />
  ) : activeView === "video" ? (
    transcriptionView
  ) : activeView === "recent" ? (
    <RecentWorkPage
      items={history}
      signedIn={Boolean(account)}
      onSignIn={() => setSignInOpen(true)}
      selected={job?.job_id}
      deletingId={deletingId}
      onSelect={(item) => navigate("video", item.job_id)}
      onDelete={deleteRecording}
      onRename={renameRecording}
    />
  ) : (
    <YouTubeIntake onSubmit={startYoutube} authenticated={Boolean(account)} onAuthRequired={() => setSignInOpen(true)} />
  );

  const toggleSidebar = () => setSidebarOpen((open) => !open);

  return (
    <main className="app-shell">
      <AppSidebar
        open={sidebarOpen}
        activeView={activeView}
        onToggle={toggleSidebar}
        onNavigate={(view) => navigate(view)}
        onSignIn={() => setSignInOpen(true)}
        account={account}
        onSignOut={() => setSignOutOpen(true)}
      />
      <header className={`topbar ${sidebarOpen ? "sidebar-open" : "sidebar-collapsed"}`}>
        <button className="mobile-sidebar-toggle" type="button" aria-label={sidebarOpen ? "Close side panel" : "Open side panel"} onClick={toggleSidebar}>
          {sidebarOpen ? <PanelLeftClose size={19} /> : <PanelLeftOpen size={19} />}
        </button>
        <span className="mobile-page-title">LectureScribe</span>
      </header>
      <div className={`app-layout ${sidebarOpen ? "sidebar-open" : "sidebar-collapsed"}`}>
        <button className="sidebar-scrim" aria-label="Close side panel" onClick={() => setSidebarOpen(false)} />
        <section className={`main-stage ${job?.state === "completed" ? "result-stage" : ""}`}>
          {notice && (
            <div className={`notice ${notice.kind}`} role={notice.kind === "error" ? "alert" : "status"} aria-live="polite">
              {notice.kind === "success" ? <CheckCircle2 size={17} /> : <Info size={17} />}
              <span>{notice.message}</span>
            </div>
          )}
          {currentView}
        </section>
      </div>
      <SignInDialog open={signInOpen} onClose={() => setSignInOpen(false)} onAuthenticated={handleAuthenticated} />
      <SignOutDialog open={signOutOpen} onClose={() => setSignOutOpen(false)} onConfirm={signOut} />
    </main>
  );
}
