"use client";

import { FormEvent, KeyboardEvent, useEffect, useRef, useState } from "react";
import { LoaderCircle, MessageCircle, Send, Sparkles, Square } from "lucide-react";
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

function readableMarkdown(content: string) {
  const lines = content.split(/(\n\s*\n)/);
  for (let index = 0; index < lines.length; index += 2) {
    const block = lines[index];
    const numbered = Array.from(block.matchAll(/(?<![\w.])(\d{1,2})[.)]\s+/g));
    const numberedPrefix = numbered.length ? block.slice(0, numbered[0].index).trim() : "";
    const hasNumberedIntro = !numberedPrefix || (numberedPrefix.length <= 100 && /[:.]$/.test(numberedPrefix));
    if (numbered.length > 1 && hasNumberedIntro) {
      const sequence = numbered.map((match) => Number(match[1]));
      if (sequence.every((number, itemIndex) => number === itemIndex + 1)) {
        const formatted = numbered.map((match, itemIndex) => {
          const start = (match.index ?? 0) + match[0].length;
          const end = numbered[itemIndex + 1]?.index ?? block.length;
          return `${itemIndex + 1}. ${block.slice(start, end).trim()}`;
        }).join("\n");
        lines[index] = numberedPrefix ? `${numberedPrefix}\n\n${formatted}` : formatted;
        continue;
      }
    }
    const bullets = Array.from(block.matchAll(/(?<!\S)[•●]\s+/g));
    const bulletPrefix = bullets.length ? block.slice(0, bullets[0].index).trim() : "";
    const hasBulletIntro = !bulletPrefix || (bulletPrefix.length <= 100 && /[:.]$/.test(bulletPrefix));
    if (bullets.length > 1 && hasBulletIntro) {
      const formatted = bullets.map((match, itemIndex) => {
        const start = (match.index ?? 0) + match[0].length;
        const end = bullets[itemIndex + 1]?.index ?? block.length;
        return `- ${block.slice(start, end).trim()}`;
      }).join("\n");
      lines[index] = bulletPrefix ? `${bulletPrefix}\n\n${formatted}` : formatted;
    }
  }
  return lines.join("");
}

export function AskAI({ jobId, onSeek }: { jobId: string; onSeek: (seconds: number) => void }) {
  const [messages, setMessages] = useState<AskMessage[]>([]);
  const [question, setQuestion] = useState("");
  const [loadingHistory, setLoadingHistory] = useState(true);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState("");
  const [stoppedMessages, setStoppedMessages] = useState<number[]>([]);
  const endRef = useRef<HTMLDivElement>(null);
  const activeRequestRef = useRef<{ requestId: string; controller: AbortController; optimisticMessageId: number } | null>(null);

  useEffect(() => {
    let live = true;
    setLoadingHistory(true);
    setMessages([]);
    setStoppedMessages([]);
    setError("");
    api.askHistory(jobId)
      .then((result) => { if (live) setMessages(result.messages); })
      .catch((reason) => { if (live) setError(reason instanceof Error ? reason.message : "Could not load this conversation."); })
      .finally(() => { if (live) setLoadingHistory(false); });
    return () => { live = false; };
  }, [jobId]);

  useEffect(() => {
    endRef.current?.scrollIntoView({ block: "end", behavior: "smooth" });
  }, [messages, sending, stoppedMessages]);

  const stop = () => {
    const activeRequest = activeRequestRef.current;
    if (!activeRequest) return;
    activeRequestRef.current = null;
    setSending(false);
    setStoppedMessages((current) => [...current, activeRequest.optimisticMessageId]);
    void api.cancelAsk(jobId, activeRequest.requestId).catch(() => {
      setError("The stop request could not reach the backend. The answer may still finish.");
    });
    activeRequest.controller.abort();
  };

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const trimmed = question.trim();
    if (!trimmed || sending) return;
    const requestId = crypto.randomUUID();
    const optimisticMessageId = -Date.now();
    const controller = new AbortController();
    const optimisticMessage: AskMessage = {
      message_id: optimisticMessageId,
      role: "user",
      content: trimmed,
      sources: [],
      created_at: new Date().toISOString(),
    };
    activeRequestRef.current = { requestId, controller, optimisticMessageId };
    setMessages((current) => [...current, optimisticMessage]);
    setSending(true);
    setQuestion("");
    setStoppedMessages([]);
    setError("");
    try {
      const turn = await api.askQuestion(jobId, trimmed, requestId, controller.signal);
      setMessages((current) => {
        const index = current.findIndex((message) => message.message_id === optimisticMessageId);
        if (index < 0) return [...current, turn.user_message, turn.assistant_message];
        return [...current.slice(0, index), turn.user_message, ...current.slice(index + 1), turn.assistant_message];
      });
    } catch (reason) {
      if (!controller.signal.aborted) {
        setMessages((current) => current.filter((message) => message.message_id !== optimisticMessageId));
        setQuestion(trimmed);
        setError(reason instanceof Error ? reason.message : "Ask AI could not answer just now.");
      }
    } finally {
      if (activeRequestRef.current?.requestId === requestId) {
        activeRequestRef.current = null;
        setSending(false);
      }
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
              <div className="ask-bubble"><ReactMarkdown remarkPlugins={[remarkGfm]}>{message.role === "assistant" ? readableMarkdown(message.content) : message.content}</ReactMarkdown></div>
              {stoppedMessages.includes(message.message_id) && <small className="ask-stopped">Generation stopped.</small>}
              {message.sources.length > 0 && <div className="ask-sources" aria-label="Transcript sources">
                <span>From this recording</span>
                {message.sources.map((source) => <button type="button" key={`${message.message_id}-${source.source_id}`} title={source.excerpt} onClick={() => onSeek(source.start)}>
                  <span>{clock(source.start)}</span><small>{source.excerpt}</small>
                </button>)}
              </div>}
            </div>
          </article>
        ))}
        {sending && <div className="ask-state"><LoaderCircle size={17} className="spin" /> Generating answer…</div>}
        <div ref={endRef} />
      </div>
      <form className="ask-composer" onSubmit={submit}>
        {error && <p className="ask-error" role="alert">{error}</p>}
        <div className="ask-input-wrap">
          <textarea value={question} onChange={(event) => setQuestion(event.target.value)} onKeyDown={submitOnEnter} placeholder="Ask anything about this content…" maxLength={2000} rows={2} aria-label="Ask a question about this recording" disabled={loadingHistory || sending} />
          {sending ? (
            <button type="button" className="ask-stop-button" aria-label="Stop generating" title="Stop generating" onClick={stop}><Square size={14} fill="currentColor" /></button>
          ) : (
            <button type="submit" aria-label="Send question" disabled={!question.trim() || loadingHistory}><Send size={17} /></button>
          )}
        </div>
        <small>Video claims include transcript sources; related extra context is labeled · Enter to send, Shift+Enter for a new line</small>
      </form>
    </div>
  );
}
