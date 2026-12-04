"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { BookOpen, CheckCircle2, Command, Info, PanelLeftClose, PanelLeftOpen, ShieldCheck } from "lucide-react";

import { AppSidebar, type AppView } from "../components/AppSidebar";
import { CancelledWorkspace, FailedWorkspace, ProcessingWorkspace, ResultWorkspace } from "../components/ResultWorkspace";
import { HomeLanding } from "../components/HomeLanding";
import { RecentWorkPage } from "../components/RecentWorkPage";
import { SignInDialog } from "../components/SignInDialog";
import { SignOutDialog } from "../components/SignOutDialog";
import { UploadPanel } from "../components/UploadPanel";
import { YouTubeIntake } from "../components/YouTubeIntake";
import { api } from "../lib/api";
import { sourceView } from "../lib/media";
import { Account, HistoryItem, JobStatus, Transcript } from "../lib/types";

export default function Home() {
  const [job, setJob] = useState<JobStatus | null>(null);
  const [transcript, setTranscript] = useState<Transcript | null>(null);
  const [history, setHistory] = useState<HistoryItem[]>([]);
  const [notice, setNotice] = useState<{ message: string; kind: "success" | "error" } | null>(null);
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const [cancellingId, setCancellingId] = useState<string | null>(null);
  const cancellingJobRef = useRef<string | null>(null);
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
      if ((view === "video" || view === "audio" || view === "youtube") && jobId) url.searchParams.set("jobId", jobId);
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
    if ((view === "video" || view === "audio" || view === "youtube") && jobId) loadJob(jobId);
  }, [loadHistory, loadJob]);

  const syncFromBrowserHistory = useCallback(() => {
    const params = new URLSearchParams(window.location.search);
    const requestedView = params.get("view");
    const view: AppView = requestedView === "video" || requestedView === "audio" || requestedView === "youtube" || requestedView === "recent" ? requestedView : "home";
    const jobId = view === "video" || view === "audio" || view === "youtube" ? params.get("jobId") : null;
    setActiveView(view);
    setNotice(null);
    if (view === "recent") loadHistory();
    if (jobId && authReady) {
      if (account) loadJob(jobId);
      else setSignInOpen(true);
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
    if (!job || job.state === "failed" || job.state === "cancelled") return;
    const derivedRunning = [job.stages.summary.status, job.stages.notes.status]
      .some((stage) => stage === "running" || stage === "pending");
    if (job.state === "completed" && !derivedRunning) return;
    const timer = window.setInterval(() => {
      api.status(job.job_id).then((next) => {
        if (cancellingJobRef.current === job.job_id && next.state !== "cancelled") return;
        setJob(next);
        if (next.state === "completed" && job.state !== "completed") {
          api.transcript(job.job_id).then(setTranscript);
          loadHistory();
        }
      }).catch((error) => showNotice(error.message, "error"));
    }, 2000);
    return () => window.clearInterval(timer);
  }, [job, loadHistory, showNotice]);

  const upload = async (file: File, mediaType: "video" | "audio") => {
    if (!account) { setSignInOpen(true); return; }
    setNotice(null);
    try {
      const created = await api.upload(file, mediaType);
      setJob({
        job_id: created.job_id,
        state: "queued",
        filename: file.name,
        source_type: created.source_type,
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
        media_ext: `.${file.name.split(".").pop()?.toLowerCase() || ""}`,
        size_bytes: file.size,
        created_at: new Date().toISOString(),
        updated_at: new Date().toISOString(),
      });
      setTranscript(null);
      navigate(mediaType, created.job_id, true);
      loadHistory();
    } catch (error) {
      showNotice(error instanceof Error ? error.message : "Upload failed", "error");
    }
  };

  const startYoutube = async (url: string) => {
    if (!account) { setSignInOpen(true); return; }
    setNotice(null);
    const created = await api.youtube(url);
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
    navigate("youtube", created.job_id);
    loadHistory();
    window.scrollTo({ top: 0, behavior: "smooth" });
  };

  const reset = () => {
    cancellingJobRef.current = null;
    setJob(null);
    setTranscript(null);
    setNotice(null);
    loadHistory();
  };

  const cancelTranscription = async (jobId: string) => {
    cancellingJobRef.current = jobId;
    setCancellingId(jobId);
    setNotice(null);
    try {
      const updated = await api.cancelJob(jobId);
      setJob(updated);
      if (updated.state === "completed") {
        loadJob(jobId);
        return;
      }
      if (updated.state === "cancelled") setTranscript(null);
      showNotice(updated.state === "cancelled" ? "Transcription stopped." : "This transcription has already finished.");
    } catch (error) {
      cancellingJobRef.current = null;
      showNotice(error instanceof Error ? error.message : "Could not stop this transcription.", "error");
    } finally {
      setCancellingId(null);
    }
  };

  const removeRecording = async (jobId: string, filename: string) => {
    if (!window.confirm(`Delete “${filename}” and its saved recording, transcript, notes, and summary? This cannot be undone.`)) return;
    const isCurrentJob = job?.job_id === jobId;
    const wasVisible = Boolean(isCurrentJob && job && activeView === sourceView(job));
    if (isCurrentJob) {
      setJob(null);
      setTranscript(null);
    }
    setDeletingId(jobId);
    setNotice(null);
    try {
      if (wasVisible) await new Promise<void>((resolve) => window.setTimeout(resolve, 50));
      await api.deleteJob(jobId);
      setHistory((items) => items.filter((item) => item.job_id !== jobId));
      if (wasVisible && job) navigate(sourceView(job), undefined, true);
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
      onBack={() => returnToIntake(sourceView(job))}
      onDelete={() => removeRecording(job.job_id, job.filename)}
      deleting={deletingId === job.job_id}
    />
  ) : job?.state === "failed" ? (
    <FailedWorkspace job={job} onReset={() => { reset(); navigate(sourceView(job)); }} />
  ) : job?.state === "cancelled" ? (
    <CancelledWorkspace job={job} onReset={() => { reset(); navigate(sourceView(job)); }} />
  ) : job ? (
    <ProcessingWorkspace job={job} onCancel={() => cancelTranscription(job.job_id)} cancelling={cancellingId === job.job_id} />
  ) : null;

  const uploadIntake = (
    <div className="home-content">
      <div className="hero-copy">
        <div className="eyebrow">A QUIETER WAY TO STUDY</div>
        <h1>Make your lectures<br /><em>legible.</em></h1>
        <p>Drop in a recording. Get the words, the structure and the bits worth remembering.</p>
        <div className="hero-proof"><span><ShieldCheck size={16} /> Your work stays private</span><span><CheckCircle2 size={16} /> Sign in to save recordings</span></div>
      </div>
      <UploadPanel mediaType="video" onUpload={(file) => upload(file, "video")} authenticated={Boolean(account)} onAuthRequired={() => setSignInOpen(true)} />
      <div className="feature-row">
        <div><BookOpen size={18} /><strong>Transcript first</strong><span>Readable, timestamped, downloadable.</span></div>
        <div><Command size={18} /><strong>Study on demand</strong><span>Notes and summary when you ask.</span></div>
        <div><Info size={18} /><strong>Made for lectures</strong><span>Handles long recordings with care.</span></div>
      </div>
    </div>
  );

  const audioIntake = (
    <div className="home-content">
      <div className="hero-copy">
        <div className="eyebrow">A QUIETER WAY TO STUDY</div>
        <h1>Make your audio<br /><em>legible.</em></h1>
        <p>Drop in an audio recording. Get the words, the structure and the bits worth remembering.</p>
        <div className="hero-proof"><span><ShieldCheck size={16} /> Your work stays private</span><span><CheckCircle2 size={16} /> Sign in to save recordings</span></div>
      </div>
      <UploadPanel mediaType="audio" onUpload={(file) => upload(file, "audio")} authenticated={Boolean(account)} onAuthRequired={() => setSignInOpen(true)} />
      <div className="feature-row">
        <div><BookOpen size={18} /><strong>Transcript first</strong><span>Readable, timestamped, downloadable.</span></div>
        <div><Command size={18} /><strong>Study on demand</strong><span>Notes and summary when you ask.</span></div>
        <div><Info size={18} /><strong>Made for recordings</strong><span>Turn spoken audio into useful study material.</span></div>
      </div>
    </div>
  );

  const returnToIntake = (view: "video" | "audio" | "youtube") => {
    if (job && sourceView(job) === view) {
      setJob(null);
      setTranscript(null);
    }
    navigate(view);
  };

  const navigateFromSidebar = (view: AppView) => {
    if (view === "video" || view === "audio" || view === "youtube") {
      const sameSourceJob = job && sourceView(job) === view;
      if (sameSourceJob && (job.state === "completed" || job.state === "failed" || job.state === "cancelled")) {
        setJob(null);
        setTranscript(null);
        navigate(view);
        return;
      }
      navigate(view, sameSourceJob && job ? job.job_id : undefined);
      return;
    }
    navigate(view);
  };

  useEffect(() => {
    syncFromBrowserHistory();
    window.addEventListener("popstate", syncFromBrowserHistory);
    return () => window.removeEventListener("popstate", syncFromBrowserHistory);
  }, [syncFromBrowserHistory]);

  const currentView = activeView === "home" ? (
    <HomeLanding onStart={startTranscribing} onYoutube={() => navigate("youtube")} />
  ) : activeView === "video" ? (
    job && sourceView(job) === "video" ? transcriptionView : uploadIntake
  ) : activeView === "audio" ? (
    job && sourceView(job) === "audio" ? transcriptionView : audioIntake
  ) : activeView === "recent" ? (
    <RecentWorkPage
      items={history}
      signedIn={Boolean(account)}
      onSignIn={() => setSignInOpen(true)}
      selected={job?.job_id}
      deletingId={deletingId}
      onSelect={(item) => navigate(sourceView(item), item.job_id)}
      onDelete={deleteRecording}
      onRename={renameRecording}
    />
  ) : (
    job && sourceView(job) === "youtube" ? transcriptionView : <YouTubeIntake onSubmit={startYoutube} authenticated={Boolean(account)} onAuthRequired={() => setSignInOpen(true)} />
  );

  const isShowingCurrentJob = Boolean(job && activeView === sourceView(job));
  const isProcessing = Boolean(job && ["queued", "extracting_audio", "transcribing", "generating_artifacts"].includes(job.state));
  const mainStageClass = [
    "main-stage",
    job?.state === "completed" ? "result-stage" : "",
    activeView === "recent" ? "recent-stage compact-top-stage" : "",
    activeView === "video" && !isShowingCurrentJob ? "video-intake-stage compact-top-stage" : "",
    activeView === "audio" && !isShowingCurrentJob ? "audio-intake-stage compact-top-stage" : "",
    activeView === "youtube" && !isShowingCurrentJob ? "youtube-intake-stage compact-top-stage" : "",
    isShowingCurrentJob && isProcessing ? "processing-stage compact-top-stage" : "",
  ].filter(Boolean).join(" ");

  const toggleSidebar = () => setSidebarOpen((open) => !open);

  return (
    <main className="app-shell">
      <AppSidebar
        open={sidebarOpen}
        activeView={activeView}
        onToggle={toggleSidebar}
        onNavigate={navigateFromSidebar}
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
        <section className={mainStageClass}>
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
