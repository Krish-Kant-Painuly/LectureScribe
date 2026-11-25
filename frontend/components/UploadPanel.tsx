"use client";
import { useRef, useState } from "react";
import { FileVideo, FileAudio, UploadCloud, X, ArrowUpRight } from "lucide-react";

const formats = ["MP4", "MKV", "MOV", "WEBM", "MP3", "WAV", "M4A"];
export function UploadPanel({ onUpload, onAuthRequired, authenticated, disabled }: { onUpload: (file: File) => void; onAuthRequired: () => void; authenticated: boolean; disabled?: boolean }) {
  const inputRef = useRef<HTMLInputElement>(null); const [dragging, setDragging] = useState(false); const [picked, setPicked] = useState<File | null>(null);
  const accept = ".mp4,.mkv,.mov,.webm,.avi,.mp3,.wav,.m4a,.flac,.ogg";
  const choose = (file?: File) => { if (!file) return; if (!authenticated) { onAuthRequired(); return; } setPicked(file); };
  const submit = () => { if (!authenticated) { onAuthRequired(); return; } if (picked) onUpload(picked); };
  return <section id="upload-panel" className={`upload-panel ${dragging ? "dragging" : ""}`} onDragOver={e => {e.preventDefault(); setDragging(true)}} onDragLeave={() => setDragging(false)} onDrop={e => {e.preventDefault(); setDragging(false); choose(e.dataTransfer.files?.[0])}}>
    <input ref={inputRef} type="file" accept={accept} hidden onChange={e => choose(e.target.files?.[0])} />
    {!picked ? <>
      <div className="upload-orbit"><span className="orbit-dot dot-one"/><span className="orbit-dot dot-two"/><span className="upload-icon"><UploadCloud size={27}/></span></div>
      <h2>Drop a lecture here</h2><p>or <button className="text-button" onClick={() => inputRef.current?.click()}>browse your files</button></p>
      <div className="format-row">{formats.map(f => <span key={f}>{f}</span>)}<span className="format-more">+ more</span></div>
    </> : <div className="picked-file"><div className="file-icon">{picked.type.startsWith("video") ? <FileVideo size={25}/> : <FileAudio size={25}/>}</div><div className="file-info"><strong>{picked.name}</strong><span>{(picked.size / 1024 / 1024).toFixed(1)} MB · Ready to transcribe</span></div><button aria-label="Remove file" className="icon-button" onClick={() => setPicked(null)}><X size={18}/></button><button className="primary-button upload-action" disabled={disabled} onClick={submit}>Start transcription <ArrowUpRight size={17}/></button></div>}
  </section>
}
