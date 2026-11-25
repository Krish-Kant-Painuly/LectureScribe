"use client";

import { ArrowRight, BookOpen, Clapperboard, Clock3, FileText, Headphones, LockKeyhole, Sparkles, Subtitles, Upload } from "lucide-react";

export function HomeLanding({ onStart, onYoutube }: { onStart: () => void; onYoutube: () => void }) {
  return (
    <div className="landing-page">
      <section className="landing-hero">
        <div className="landing-copy">
          <div className="landing-kicker"><span className="status-pip" /> YOUR LECTURES, MADE USEFUL</div>
          <h1>Spend less time replaying.<br /><em>Keep more of what matters.</em></h1>
          <p>LectureScribe turns audio and video recordings into timestamped transcripts, concise summaries, and clear study notes you can return to anytime.</p>
          <div className="landing-actions">
            <button className="primary-button" onClick={onStart}><Upload size={17} /> Transcribe a recording <ArrowRight size={16} /></button>
            <button className="landing-secondary" onClick={onYoutube}><Clapperboard size={16} /> YouTube link <span>Transcript + notes</span></button>
          </div>
          <div className="landing-trust">
            <span><LockKeyhole size={15} /> Local transcription</span>
            <span><Clock3 size={15} /> Time-linked dialogue</span>
            <span><BookOpen size={15} /> Notes when you need them</span>
          </div>
        </div>

        <div className="landing-visual" aria-label="Illustration of a lecture transcript and study notes">
          <div className="visual-glow" />
          <div className="visual-player">
            <div className="visual-player-top"><span className="visual-play"><Clapperboard size={15} /></span><div><strong>Lecture recording</strong><small>Audio & video</small></div><span className="visual-live-dot" /></div>
            <div className="visual-wave" aria-hidden="true">{Array.from({ length: 44 }, (_, index) => <i key={index} style={{ height: `${18 + ((index * 17 + 11) % 70)}%` }} />)}</div>
            <div className="visual-time"><span>12:48</span><span>52:16</span></div>
            <div className="visual-transcript"><time>12:48</time><p>Let’s connect this idea to the example from the previous section.</p></div>
            <div className="visual-transcript subdued"><time>12:55</time><p>That gives us a useful way to understand the result.</p></div>
          </div>
          <div className="visual-note-card"><div><span className="visual-note-icon"><Sparkles size={15} /></span><strong>Study notes</strong></div><b>Key idea</b><p>Build understanding from the main concepts, with timestamps to revisit the original lecture.</p><div className="visual-note-lines"><i /><i /><i /></div></div>
          <div className="visual-caption"><span><Subtitles size={14} /> TRANSCRIPT</span><span><FileText size={14} /> SUMMARY & NOTES</span></div>
        </div>
      </section>

      <section className="landing-capabilities" aria-label="What LectureScribe does">
        <div className="landing-section-heading"><div className="eyebrow">A CLEARER WAY TO STUDY</div><h2>From recording to revision.</h2></div>
        <div className="capability-grid">
          <article><span className="capability-icon"><Headphones size={19} /></span><h3>Capture the whole lecture</h3><p>Upload an audio or video recording and get a readable transcript organized around timestamps.</p></article>
          <article><span className="capability-icon"><Subtitles size={19} /></span><h3>Jump to the exact moment</h3><p>Follow along as the recording plays, or select a transcript line to return to that moment.</p></article>
          <article><span className="capability-icon"><Sparkles size={19} /></span><h3>Make it easier to review</h3><p>Generate a focused summary or structured study notes from the transcript when you are ready.</p></article>
        </div>
      </section>

      <section className="landing-how">
        <div><div className="eyebrow">A SIMPLE WORKFLOW</div><h2>Listen once.<br />Find it again.</h2><p>Keep the recording, its transcript, and your study materials together in your private library.</p></div>
        <ol>
          <li><span>01</span><div><strong>Add a recording</strong><small>Choose an audio or video file from your device.</small></div></li>
          <li><span>02</span><div><strong>Follow the transcript</strong><small>Read timestamped dialogue and jump through playback.</small></div></li>
          <li><span>03</span><div><strong>Review your way</strong><small>Create notes or a summary and download the transcript.</small></div></li>
        </ol>
      </section>

      <section className="landing-bottom-cta">
        <div><span className="capability-icon"><Upload size={18} /></span><div><strong>Ready to make your next lecture easier to revisit?</strong><small>Sign in to save your recordings to your private library.</small></div></div>
        <button className="primary-button" onClick={onStart}>Start with a recording <ArrowRight size={16} /></button>
      </section>
    </div>
  );
}
