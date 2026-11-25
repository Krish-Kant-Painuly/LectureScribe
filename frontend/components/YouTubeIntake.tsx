"use client";

import { useState, type FormEvent } from "react";
import { ArrowRight, CircleAlert, Link2, LoaderCircle, Youtube } from "lucide-react";

export function YouTubeIntake({
  onSubmit,
  authenticated,
  onAuthRequired,
}: {
  onSubmit: (url: string) => Promise<void>;
  authenticated: boolean;
  onAuthRequired: () => void;
}) {
  const [url, setUrl] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!url.trim() || submitting) return;
    if (!authenticated) { onAuthRequired(); return; }
    setSubmitting(true);
    setError("");
    try {
      await onSubmit(url.trim());
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not start this YouTube transcript.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="youtube-page">
      <div className="youtube-intake-card">
        <div className="youtube-intake-icon"><Youtube size={25} /></div>
        <div className="eyebrow">YOUTUBE VIDEO TO TEXT</div>
        <h1>Turn a YouTube video into text.</h1>
        <p className="youtube-intake-description">
          Paste a public video link to explore its transcript, jump to moments in the video, and create study notes and summaries.
        </p>
        <form className="youtube-url-form" onSubmit={submit}>
          <label htmlFor="youtube-url">YouTube video URL</label>
          <div className="youtube-url-field">
            <Link2 size={18} />
            <input
              id="youtube-url"
              type="url"
              inputMode="url"
              autoComplete="url"
              placeholder="https://www.youtube.com/watch?v=..."
              value={url}
              onChange={(event) => setUrl(event.target.value)}
              required
            />
            <button className="primary-button" type="submit" disabled={!url.trim() || submitting}>
              {submitting ? <><LoaderCircle size={16} className="spin" /> Preparing transcript</> : <>Get transcript <ArrowRight size={16} /></>}
            </button>
          </div>
          {error && <div className="youtube-form-error"><CircleAlert size={15} />{error}</div>}
        </form>
      </div>
    </div>
  );
}
