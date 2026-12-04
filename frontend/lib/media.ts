const AUDIO_EXTENSIONS = new Set([".mp3", ".wav", ".m4a", ".flac", ".ogg"]);
type MediaDescriptor = { source_type?: string; media_ext?: string };

export function isAudioMedia(job: MediaDescriptor): boolean {
  return job.source_type === "audio" || AUDIO_EXTENSIONS.has((job.media_ext || "").toLowerCase());
}

export function sourceView(job: MediaDescriptor): "video" | "audio" | "youtube" {
  if (job.source_type === "youtube") return "youtube";
  return isAudioMedia(job) ? "audio" : "video";
}
