export type JobState = "queued" | "extracting_audio" | "transcribing" | "generating_artifacts" | "completed" | "failed";
export type StageState = "idle" | "pending" | "running" | "ready" | "failed";

export type ArtifactFlags = { txt: boolean; srt: boolean; json: boolean; notes: boolean; summary: boolean };
export type Stage = { status: StageState; message?: string | null; updated_at?: string | null };
export type Stages = { audio: Stage; transcription: Stage; artifacts: Stage; notes: Stage; summary: Stage };
export type JobStatus = {
  version: number; job_id: string; state: JobState; progress: number; message: string;
  filename: string; media_ext: string; size_bytes: number; created_at: string; updated_at: string;
  duration_seconds?: number | null; language?: string | null; model?: string | null;
  artifacts: ArtifactFlags; stages: Stages; warnings: string[]; error?: { code: string; message: string } | null;
};
export type Segment = { id: number; start: number; end: number; text: string; words: { start: number; end: number; word: string }[] };
export type Transcript = { job_id: string; language?: string | null; duration?: number | null; text: string; segments: Segment[] };
export type HistoryItem = { job_id: string; filename: string; state: JobState; progress: number; created_at: string; duration_seconds?: number | null };
