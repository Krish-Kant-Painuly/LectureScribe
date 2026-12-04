"use client";

import { useEffect, useMemo, useRef, useState } from "react";

import {
  ArrowLeft,
  Check,
  CircleAlert,
  Download,
  FileText,
  FileAudio,
  LoaderCircle,
  MessageCircle,
  Play,
  RefreshCw,
  Square,
  Sparkles,
  StickyNote,
  Subtitles,
  Timer,
  Trash2,
  WandSparkles,
} from "lucide-react";

import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

import { api } from "../lib/api";
import { isAudioMedia } from "../lib/media";
import { JobStatus, Segment, Transcript } from "../lib/types";
import { YouTubePlayer, type YouTubePlayerHandle } from "./YouTubePlayer";
import { AskAI } from "./AskAI";

function clock(seconds: number) {
  const total = Math.max(0, Math.floor(seconds));
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = total % 60;

  return h
    ? `${h}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`
    : `${m}:${String(s).padStart(2, "0")}`;
}

function StageLine({
  label,
  state,
}: {
  label: string;
  state: string;
}) {
  const done = state === "ready";
  const active = state === "running" || state === "pending";

  return (
    <div className={`stage-line ${done ? "done" : ""}`}>
      <span className="stage-node">
        {done ? (
          <Check size={13} />
        ) : active ? (
          <LoaderCircle size={14} className="spin" />
        ) : (
          <span />
        )}
      </span>

      <span>{label}</span>

      {active && (
        <small>{state === "running" ? "Working" : "Waiting"}</small>
      )}
    </div>
  );
}

export function ResultWorkspace({
  job,
  transcript,
  onRefresh,
  onBack,
  onDelete,
  deleting,
}: {
  job: JobStatus;
  transcript: Transcript | null;
  onRefresh: () => void;
  onBack: () => void;
  onDelete: () => void;
  deleting: boolean;
}) {
  const [tab, setTab] = useState<"summary" | "notes" | "ask">("summary");
  const [unread, setUnread] = useState({ summary: false, notes: false });
  const previousReady = useRef({ jobId: job.job_id, summary: false, notes: false });

  const [content, setContent] = useState("");
  const [generating, setGenerating] = useState(false);
  const tabBusy = generating || (tab !== "ask" && ["running", "pending"].includes(job.stages[tab].status));

  const videoRef = useRef<HTMLVideoElement>(null);
  const audioRef = useRef<HTMLAudioElement>(null);
  const youtubePlayerRef = useRef<YouTubePlayerHandle>(null);
  const transcriptPaneRef = useRef<HTMLDivElement>(null);

  const [currentTime, setCurrentTime] = useState(0);
  const lineRefs = useRef<(HTMLButtonElement | null)[]>([]);

  const segments = transcript?.segments || [];
  const title = job.filename.replace(/\.[^/.]+$/, "");

  useEffect(() => {
    const previous = previousReady.current;
    const sameJob = previous.jobId === job.job_id;
    const summaryReady = Boolean(job.artifacts.summary);
    const notesReady = Boolean(job.artifacts.notes);

    setUnread((current) => ({
      summary: summaryReady && (!sameJob || !previous.summary) ? true : current.summary,
      notes: notesReady && (!sameJob || !previous.notes) ? true : current.notes,
    }));
    previousReady.current = { jobId: job.job_id, summary: summaryReady, notes: notesReady };
  }, [job.job_id, job.artifacts.summary, job.artifacts.notes]);

  const openStudyTab = (nextTab: "summary" | "notes" | "ask") => {
    setTab(nextTab);
    if (nextTab !== "ask") setUnread((current) => ({ ...current, [nextTab]: false }));
  };

  const activeIndex = useMemo(() => {
    // Keep the last line whose start time has passed selected during pauses
    // between segments. findIndex's strict [start, end) check returned -1 in
    // those gaps, so playback stopped driving the transcript scroll.
    let low = 0;
    let high = segments.length - 1;
    let lastStarted = -1;

    while (low <= high) {
      const middle = Math.floor((low + high) / 2);
      if (segments[middle].start <= currentTime) {
        lastStarted = middle;
        low = middle + 1;
      } else {
        high = middle - 1;
      }
    }

    // Before the first timestamp, keep the first line as the scroll target.
    return lastStarted < 0 && segments.length ? 0 : lastStarted;
  }, [segments, currentTime]);

  useEffect(() => {
    setCurrentTime(0);
    if (transcriptPaneRef.current) transcriptPaneRef.current.scrollTop = 0;
  }, [job.job_id]);

  useEffect(() => {
    if (activeIndex < 0) return;

    const container = transcriptPaneRef.current;
    const activeLine = lineRefs.current[activeIndex];

    if (!container || !activeLine) return;

    const keepActiveLineVisible = () => {
      const paneRect = container.getBoundingClientRect();
      const lineRect = activeLine.getBoundingClientRect();
      const visibleTop = paneRect.top + container.clientTop;
      const visibleBottom = visibleTop + container.clientHeight;
      const edgeMargin = Math.min(48, container.clientHeight * 0.12);

      // Leave the line alone while it is comfortably visible. When it nears
      // the pane's edge, move only the transcript pane to keep it in view.
      if (
        lineRect.top >= visibleTop + edgeMargin &&
        lineRect.bottom <= visibleBottom - edgeMargin
      ) return;

      const lineTopInPane = lineRect.top - visibleTop;
      const targetTop =
        container.scrollTop +
        lineTopInPane -
        (container.clientHeight - lineRect.height) / 2;
      const maxScrollTop = container.scrollHeight - container.clientHeight;

      container.scrollTo({
        top: Math.max(0, Math.min(targetTop, maxScrollTop)),
        behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches
          ? "auto"
          : "smooth",
      });
    };

    keepActiveLineVisible();
    if (typeof ResizeObserver === "undefined") return;

    // Re-check after zoom/window resizing changes the pane or line dimensions.
    const observer = new ResizeObserver(keepActiveLineVisible);
    observer.observe(container);
    observer.observe(activeLine);
    return () => observer.disconnect();
  }, [activeIndex, job.job_id, segments.length]);

  useEffect(() => {
    if (tab === "ask") {
      setContent("");
      return;
    }
    if (job.artifacts[tab]) {
      api
        .content(job.job_id, tab)
        .then((r) => setContent(r.content))
        .catch(() =>
          setContent("Could not load this document yet.")
        );
    } else {
      setContent("");
    }
  }, [tab, job.artifacts, job.job_id]);

  const runGeneration = async (
    kind: "notes" | "summary"
  ) => {
    setGenerating(true);

    try {
      await api.generate(job.job_id, kind);
      onRefresh();
      setTab(kind);
    } catch (e) {
      alert(
        e instanceof Error
          ? e.message
          : "Could not start generation"
      );
    } finally {
      setGenerating(false);
    }
  };

  const seek = (seconds: number) => {
    if (job.source_type === "youtube") {
      youtubePlayerRef.current?.seekTo(seconds);
      return;
    }
    const media = isAudioMedia(job) ? audioRef.current : videoRef.current;
    if (!media) return;
    media.currentTime = seconds;
    media.play().catch(() => undefined);
  };

  const downloadText = async () => {
    if (tab === "ask") return;
    try {
      const result = await api.content(job.job_id, tab);
      const text = result.content
        .replace(/^#{1,6}\s+/gm, "")
        .replace(/\*\*(.*?)\*\*/g, "$1")
        .replace(/__(.*?)__/g, "$1")
        .replace(/\*(.*?)\*/g, "$1")
        .replace(/_(.*?)_/g, "$1")
        .replace(/\[([^\]]+)\]\([^)]+\)/g, "$1");
      const url = URL.createObjectURL(new Blob([text], { type: "text/plain;charset=utf-8" }));
      const link = document.createElement("a");
      link.href = url;
      link.download = `${title}-${tab}.txt`;
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (error) {
      alert(error instanceof Error ? error.message : `Could not download ${tab}.`);
    }
  };

  return (
    <div className="result-workspace">
      <div className="result-top">
        <div>
          <div className="eyebrow">
            TRANSCRIPTION COMPLETE
          </div>

          <h1>{title}</h1>

          <div className="result-meta">
            <span>
              <Timer size={14} />{" "}
              {clock(job.duration_seconds || 0)} recording
            </span>

            <span>
              <FileText size={14} /> {segments.length} segments
            </span>

            <span className="ready-badge">
              <Check size={13} /> Ready
            </span>
          </div>
        </div>

        <div className="result-actions">
          <button className="secondary-button" onClick={onBack}>
            <ArrowLeft size={15} />
            Back
          </button>
          <button className="secondary-button delete-recording-button" disabled={deleting} onClick={onDelete}>
            <Trash2 size={15} />
            {deleting ? "Deleting…" : "Delete"}
          </button>
        </div>
      </div>

      <div className="result-columns">
        <section className="media-transcript-column" aria-label="Recording and transcript">
          <div className="media-strip">
            {job.source_type === "youtube" && job.youtube_video_id ? (
              <YouTubePlayer
                ref={youtubePlayerRef}
                videoId={job.youtube_video_id}
                onTimeUpdate={setCurrentTime}
              />
            ) : job.source_type === "youtube" ? (
              <div className="youtube-player-fallback">
                <p>Video preview unavailable.</p>
                <a href="https://www.youtube.com" target="_blank" rel="noreferrer">Open YouTube</a>
              </div>
            ) : isAudioMedia(job) ? (
              <div className="audio-playback">
                <div className="audio-playback-title"><FileAudio size={22} /><div><small>AUDIO RECORDING</small><strong>{job.filename}</strong></div></div>
                <audio
                  ref={audioRef}
                  controls
                  preload="metadata"
                  crossOrigin="use-credentials"
                  src={api.media(job.job_id)}
                  onTimeUpdate={(event) => setCurrentTime(event.currentTarget.currentTime)}
                />
              </div>
            ) : (
              <video
                ref={videoRef}
                controls
                preload="metadata"
                crossOrigin="use-credentials"
                src={api.media(job.job_id)}
                onTimeUpdate={(event) => setCurrentTime(event.currentTarget.currentTime)}
              />
            )}
            <div className="media-caption">
              <span>{job.source_type === "youtube" ? "YouTube playback" : isAudioMedia(job) ? "Audio playback" : "Playback"}</span>
              <strong>Click any line below to jump through the recording</strong>
            </div>
          </div>
          <div className="transcript-heading-row">
            <div className="section-heading"><Subtitles size={16} /> Transcript</div>
            <details className="transcript-download-menu">
              <summary className="secondary-button"><Download size={15} /> Download transcript</summary>
              <div className="transcript-download-options">
                <a href={api.download(job.job_id, "txt")}>Download as TXT</a>
                <a href={api.download(job.job_id, "srt")}>Download as SRT</a>
              </div>
            </details>
          </div>
          <div ref={transcriptPaneRef} className="transcript-pane">
            {segments.map(
              (segment: Segment, index: number) => (
                <button
                  key={segment.id}
                  ref={(element) => {
                    lineRefs.current[index] = element;
                  }}
                  className={`transcript-line ${
                    activeIndex === index
                      ? "active"
                      : ""
                  }`}
                  aria-current={
                    activeIndex === index
                      ? "true"
                      : undefined
                  }
                  onClick={() => seek(segment.start)}
                >
                  <time>{clock(segment.start)}</time>

                  <span>{segment.text}</span>

                  <Play
                    size={13}
                    className="line-play"
                  />
                </button>
              )
            )}
          </div>
        </section>

        <section className="study-column" aria-label="Summary and notes">
          <div className="study-tabs">
            <button className={tab === "ask" ? "active" : ""} onClick={() => openStudyTab("ask")}>
              <MessageCircle size={16} /> Ask AI
            </button>
            <button className={tab === "summary" ? "active" : ""} onClick={() => openStudyTab("summary")}>
              <Sparkles size={16} /> Summary {job.artifacts.summary && unread.summary && <span className="tab-dot" />}
            </button>
            <button className={tab === "notes" ? "active" : ""} onClick={() => openStudyTab("notes")}>
              <StickyNote size={16} /> Notes {job.artifacts.notes && unread.notes && <span className="tab-dot" />}
            </button>
            {tab !== "ask" && job.artifacts[tab] && (
              <div className="study-actions">
                {(tab === "summary" || tab === "notes") && (
                  <button
                    className="regenerate-derived"
                    disabled={tabBusy}
                    onClick={() => runGeneration(tab)}
                    title={`Replace the current ${tab} with a newly generated one`}
                  >
                    <RefreshCw size={14} className={tabBusy ? "spin" : ""} />
                    {tabBusy ? "Regenerating…" : "Regenerate"}
                  </button>
                )}
                <button className="download-text" onClick={downloadText}><Download size={15} /> Download</button>
              </div>
            )}
          </div>
          <div className={`study-card ${tab === "ask" ? "ask-study-card" : ""}`}>
          {tab === "ask" ? (
            <AskAI jobId={job.job_id} onSeek={seek} />
          ) : job.artifacts[tab] ? (
            <article className="markdown-pane">
              <ReactMarkdown remarkPlugins={[remarkGfm]}>
                {content}
              </ReactMarkdown>
            </article>
          ) : (
            <div className="generate-empty">
            <div className="empty-mark">
              {tab === "notes" ? (
                <StickyNote size={24} />
              ) : (
                <Sparkles size={24} />
              )}
            </div>

            <h3>
              {tab === "notes"
                ? "Turn this into study notes"
                : "Get the short version"}
            </h3>

            <p>
              {tab === "notes"
                ? "Definitions, topic headings, revision questions and timestamps, grounded in your transcript."
                : "A focused overview with key takeaways, topics covered and what is worth revisiting."}
            </p>

            <button
              className="primary-button"
              disabled={tabBusy}
              onClick={() => runGeneration(tab)}
            >
              {tabBusy ? (
                <>
                  <LoaderCircle
                    size={16}
                    className="spin"
                  />
                  {" "}{tab === "summary" && job.stages.summary.status === "running" ? "Regenerating summary..." : `Generating ${tab}...`}
                </>
              ) : (
                <>
                  <WandSparkles size={16} />
                  {" "}Generate {tab}
                </>
              )}
            </button>
            </div>
          )}
          </div>
        </section>
      </div>
    </div>
  );
}

export function ProcessingWorkspace({
  job,
  onCancel,
  cancelling,
}: {
  job: JobStatus;
  onCancel: () => void;
  cancelling: boolean;
}) {
  return (
    <div className="processing-view">
      <div className="processing-orb">
        <LoaderCircle size={31} className="spin" />
      </div>

      <div className="eyebrow">
        {job.source_type === "youtube" ? "PREPARING YOUR YOUTUBE TRANSCRIPT" : "YOUR RECORDING IS IN MOTION"}
      </div>

      <h1>{job.message}</h1>

      <p>
        {job.source_type === "youtube" ? "We are preparing a transcript for " : "We are working locally on "}{" "}
        <strong>{job.filename}</strong>. You can leave
        this tab open.
      </p>

      <div className="progress-track">
        <span style={{ width: `${job.progress}%` }} />
      </div>

      <div className="progress-label">
        <span>{job.progress}% complete</span>
        <span>{job.source_type === "youtube" ? "Preparing your transcript" : "Private local processing"}</span>
      </div>

      <div className="stage-list">
        {job.source_type !== "youtube" && <StageLine label="Audio prepared" state={job.stages.audio.status} />}
        <StageLine
          label={job.source_type === "youtube" ? "Transcript prepared" : "Speech transcribed"}
          state={job.stages.transcription.status}
        />
        <StageLine
          label="Files assembled"
          state={job.stages.artifacts.status}
        />
      </div>

      <button className="secondary-button cancel-transcription-button" type="button" onClick={onCancel} disabled={cancelling}>
        <Square size={15} />
        {cancelling ? "Stopping transcription…" : "Stop transcription"}
      </button>
    </div>
  );
}

export function CancelledWorkspace({ job, onReset }: { job: JobStatus; onReset: () => void }) {
  return (
    <div className="error-view">
      <div className="error-mark"><Square size={25} /></div>
      <div className="eyebrow">TRANSCRIPTION STOPPED</div>
      <h1>Your transcription was stopped.</h1>
      <p>You can choose another {job.source_type === "youtube" ? "YouTube video" : "recording"} whenever you’re ready.</p>
      <button className="primary-button" onClick={onReset}>Choose another recording</button>
    </div>
  );
}

export function FailedWorkspace({
  job,
  onReset,
}: {
  job: JobStatus;
  onReset: () => void;
}) {
  return (
    <div className="error-view">
      <div className="error-mark">
        <CircleAlert size={28} />
      </div>

      <div className="eyebrow">WE HIT A SNAG</div>

      <h1>{job.source_type === "youtube" ? "This YouTube video could not be transcribed." : "That recording could not be finished."}</h1>

      <p>
        {job.error?.message ||
          "Try a different file or check that FFmpeg is installed."}
      </p>

      <button
        className="primary-button"
        onClick={onReset}
      >
        Try another recording
      </button>
    </div>
  );
}
