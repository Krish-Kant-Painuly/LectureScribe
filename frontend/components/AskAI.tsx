"use client";

import { FormEvent, KeyboardEvent, useEffect, useRef, useState } from "react";
import { LoaderCircle, MessageCircle, Send, Sparkles } from "lucide-react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { api } from "../lib/api";
import type { AskMessage } from "../lib/types";

function clock(seconds: number) {
  const total = Math.max(0, Math.floor(seconds));
  const hours = Math.floor(total / 3600);
  const minutes = Math.floor((total % 3600) / 60);
  const secs = total % 60;
  return hours ? `${hours}:${String(minutes).padStart(2, "0")}:${String(secs).padStart(2, "0")}` : `${minutes}:${String(secs).padStart(2, "0")}`;
}

export function AskAI({ jobId, onSeek }: { jobId: string; onSeek: (seconds: number) => void }) {
  const [messages, setMessages] = useState<AskMessage[]>([]);
  const [question, setQuestion] = useState("");
  const [loadingHistory, setLoadingHistory] = useState(true);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState("");
  const endRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let live = true;
    setLoadingHistory(true);
    setMessages([]);
    setError("");
    api.askHistory(jobId)
      .then((result) => { if (live) setMessages(result.messages); })
      .catch((reason) => { if (live) setError(reason instanceof Error ? reason.message : "Could not load this conversation."); })
      .finally(() => { if (live) setLoadingHistory(false); });
    return () => { live = false; };
  }, [jobId]);

  useEffect(() => {
    endRef.current?.scrollIntoView({ block: "end", behavior: "smooth" });
  }, [messages, sending]);

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const trimmed = question.trim();
    if (!trimmed || sending) return;
    setSending(true);
    setError("");
    try {
      const turn = await api.askQuestion(jobId, trimmed);
      setMessages((current) => [...current, turn.user_message, turn.assistant_message]);
      setQuestion("");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Ask AI could not answer just now.");
    } finally {
      setSending(false);
    }
  };

  const submitOnEnter = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      event.currentTarget.form?.requestSubmit();
    }
  };

  return (
    <div className="ask-ai-panel">
      <div className="ask-ai-heading">
        <span className="ask-ai-heading-icon"><MessageCircle size={17} /></span>
        <div><strong>Ask about this recording</strong><small>Answers are grounded in the transcript; related extra context is labeled.</small></div>
      </div>
      <div className="ask-thread" aria-live="polite">
        {loadingHistory ? (
          <div className="ask-state"><LoaderCircle size={19} className="spin" /> Loading conversation…</div>
        ) : messages.length === 0 ? (
          <div className="ask-empty"><span><Sparkles size={20} /></span><strong>What would you like to understand?</strong><p>Ask about a concept, example, definition, or point made in the recording. Answers cite the video, and helpful general explanations are labeled.</p></div>
        ) : messages.map((message) => (
          <article className={`ask-message ${message.role}`} key={message.message_id}>
            {message.role === "assistant" && <span className="ask-avatar"><MessageCircle size={15} /></span>}
            <div className="ask-message-content">
              <div className="ask-bubble"><ReactMarkdown remarkPlugins={[remarkGfm]}>{message.content}</ReactMarkdown></div>
              {message.sources.length > 0 && <div className="ask-sources" aria-label="Transcript sources">
                <span>From this recording</span>
                {message.sources.map((source) => <button type="button" key={`${message.message_id}-${source.source_id}`} title={source.excerpt} onClick={() => onSeek(source.start)}>
                  <span>{clock(source.start)}</span><small>{source.excerpt}</small>
                </button>)}
              </div>}
            </div>
          </article>
        ))}
        {sending && <div className="ask-state"><LoaderCircle size={17} className="spin" /> Checking the transcript…</div>}
        <div ref={endRef} />
      </div>
      <form className="ask-composer" onSubmit={submit}>
        {error && <p className="ask-error" role="alert">{error}</p>}
        <div className="ask-input-wrap">
          <textarea value={question} onChange={(event) => setQuestion(event.target.value)} onKeyDown={submitOnEnter} placeholder="Ask anything about this content…" maxLength={2000} rows={2} aria-label="Ask a question about this recording" disabled={loadingHistory || sending} />
          <button type="submit" aria-label="Send question" disabled={!question.trim() || loadingHistory || sending}><Send size={17} /></button>
        </div>
        <small>Video claims include transcript sources; related extra context is labeled · Enter to send, Shift+Enter for a new line</small>
      </form>
    </div>
  );
}
