import { HistoryItem, JobStatus, Transcript } from "./types";

const API_URL = process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000";

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const response = await fetch(`${API_URL}${path}`, options);
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new Error(body?.error?.message || `Request failed (${response.status})`);
  }
  if (response.status === 204) return undefined as T;
  return response.json();
}

export const api = {
  baseUrl: API_URL,
  upload: (file: File) => { const form = new FormData(); form.append("file", file); return request<{job_id:string; state:string; filename:string}>("/api/upload", { method: "POST", body: form }); },
  status: (id: string) => request<JobStatus>(`/api/jobs/${id}`),
  deleteJob: (id: string) => request<void>(`/api/jobs/${id}`, { method: "DELETE" }),
  renameJob: (id: string, name: string) => request<JobStatus>(`/api/jobs/${id}/name`, { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ name }) }),
  transcript: (id: string) => request<Transcript>(`/api/jobs/${id}/transcript`),
  history: () => request<{jobs: HistoryItem[]}>("/api/jobs"),
  generate: (id: string, kind: "notes" | "summary") => request(`/api/jobs/${id}/generate/${kind}`, { method: "POST" }),
  content: (id: string, kind: "notes" | "summary") => request<{content:string}>(`/api/jobs/${id}/content/${kind}`),
  download: (id: string, kind: string) => `${API_URL}/api/jobs/${id}/download/${kind}`,
  media: (id: string) => `${API_URL}/api/jobs/${id}/media`,
};
