"use client";
import { useRef, useState } from "react";
import { FileVideo, FileAudio, UploadCloud, X, ArrowUpRight } from "lucide-react";

const VIDEO_FORMATS = ["MP4", "MKV", "MOV", "WEBM", "AVI"];
const AUDIO_FORMATS = ["MP3", "WAV", "M4A", "FLAC", "OGG"];
const VIDEO_EXTENSIONS = new Set([".mp4", ".mkv", ".mov", ".webm", ".avi"]);
const AUDIO_EXTENSIONS = new Set([".mp3", ".wav", ".m4a", ".flac", ".ogg"]);

export function UploadPanel({ onUpload, onAuthRequired, authenticated, disabled, mediaType }: {
  onUpload: (file: File) => void;
  onAuthRequired: () => void;
  authenticated: boolean;
  disabled?: boolean;
  mediaType: "video" | "audio";
}) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);
  const [picked, setPicked] = useState<File | null>(null);
  const [fileError, setFileError] = useState("");
  const audio = mediaType === "audio";
  const formats = audio ? AUDIO_FORMATS : VIDEO_FORMATS;
  const extensions = audio ? AUDIO_EXTENSIONS : VIDEO_EXTENSIONS;
  const accept = formats.map((format) => `.${format.toLowerCase()}`).join(",");

  const choose = (file?: File) => {
    if (!file) return;
    if (!authenticated) { onAuthRequired(); return; }
    const extension = `.${file.name.split(".").pop()?.toLowerCase() || ""}`;
    if (!extensions.has(extension)) {
      setPicked(null);
      setFileError(`Choose a supported ${mediaType} file: ${formats.join(", ")}.`);
      if (inputRef.current) inputRef.current.value = "";
      return;
    }
    setFileError("");
    setPicked(file);
  };
  const submit = () => { if (!authenticated) { onAuthRequired(); return; } if (picked) onUpload(picked); };

  return <section id={`${mediaType}-upload-panel`} className={`upload-panel ${dragging ? "dragging" : ""}`} onDragOver={e => { e.preventDefault(); setDragging(true); }} onDragLeave={() => setDragging(false)} onDrop={e => { e.preventDefault(); setDragging(false); choose(e.dataTransfer.files?.[0]); }}>
    <input ref={inputRef} type="file" accept={accept} hidden onChange={e => choose(e.target.files?.[0])} />
    {!picked ? <>
      <div className="upload-orbit"><span className="orbit-dot dot-one"/><span className="orbit-dot dot-two"/><span className="upload-icon"><UploadCloud size={27}/></span></div>
      <h2>Drop a {audio ? "audio file" : "video"} here</h2>
      <p>or <button type="button" className="text-button" onClick={() => inputRef.current?.click()}>browse your files</button></p>
      <div className="format-row">{formats.map(f => <span key={f}>{f}</span>)}</div>
    </> : <div className="picked-file"><div className="file-icon">{audio ? <FileAudio size={25}/> : <FileVideo size={25}/>}</div><div className="file-info"><strong>{picked.name}</strong><span>{(picked.size / 1024 / 1024).toFixed(1)} MB · Ready to transcribe</span></div><button type="button" aria-label="Remove file" className="icon-button" onClick={() => { setPicked(null); setFileError(""); if (inputRef.current) inputRef.current.value = ""; }}><X size={18}/></button><button type="button" className="primary-button upload-action" disabled={disabled} onClick={submit}>Start transcription <ArrowUpRight size={17}/></button></div>}
    {fileError && <p className="upload-file-error" role="alert">{fileError}</p>}
  </section>;
}
