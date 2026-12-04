import { Account, AskMessage, HistoryItem, JobStatus, Transcript } from "./types";

const localApiHost = typeof window !== "undefined" && window.location.hostname === "localhost" ? "localhost" : "127.0.0.1";
const API_URL = process.env.NEXT_PUBLIC_API_URL || `http://${localApiHost}:8000`;

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const response = await fetch(`${API_URL}${path}`, { ...options, credentials: "include" });
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new Error(body?.error?.message || `Request failed (${response.status})`);
  }
  if (response.status === 204) return undefined as T;
  return response.json();
}

export const api = {
  baseUrl: API_URL,
  register: (payload: { username: string; email: string; password: string }) => request<Account>("/api/auth/register", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) }),
  login: (payload: { email: string; password: string }) => request<Account>("/api/auth/login", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) }),
  me: () => request<Account>("/api/auth/me"),
  logout: () => request<void>("/api/auth/logout", { method: "POST" }),
  upload: (file: File, mediaType: "video" | "audio" = "video") => { const form = new FormData(); form.append("file", file); return request<{job_id:string; state:string; filename:string; source_type:"upload"|"audio"}>(mediaType === "audio" ? "/api/upload/audio" : "/api/upload", { method: "POST", body: form }); },
  youtube: (url: string) => request<{job_id:string; state:string; filename:string; youtube_video_id:string}>("/api/youtube", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ url }) }),
  status: (id: string) => request<JobStatus>(`/api/jobs/${id}`),
  cancelJob: (id: string) => request<JobStatus>(`/api/jobs/${id}/cancel`, { method: "POST" }),
  deleteJob: (id: string) => request<void>(`/api/jobs/${id}`, { method: "DELETE" }),
  renameJob: (id: string, name: string) => request<JobStatus>(`/api/jobs/${id}/name`, { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ name }) }),
  transcript: (id: string) => request<Transcript>(`/api/jobs/${id}/transcript`),
  history: () => request<{jobs: HistoryItem[]}>("/api/jobs"),
  generate: (id: string, kind: "notes" | "summary") => request(`/api/jobs/${id}/generate/${kind}`, { method: "POST" }),
  content: (id: string, kind: "notes" | "summary") => request<{content:string}>(`/api/jobs/${id}/content/${kind}`),
  askHistory: (id: string) => request<{messages: AskMessage[]}>(`/api/jobs/${id}/ask`),
  askQuestion: (id: string, question: string, requestId: string, signal: AbortSignal) => request<{user_message: AskMessage; assistant_message: AskMessage}>(`/api/jobs/${id}/ask`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ question, request_id: requestId }), signal }),
  cancelAsk: (id: string, requestId: string) => request<void>(`/api/jobs/${id}/ask/${requestId}/cancel`, { method: "POST" }),
  download: (id: string, kind: string) => `${API_URL}/api/jobs/${id}/download/${kind}`,
  media: (id: string) => `${API_URL}/api/jobs/${id}/media`,
};
