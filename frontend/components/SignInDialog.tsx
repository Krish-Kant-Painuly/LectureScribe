"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";
import { X } from "lucide-react";

export function SignInDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const [message, setMessage] = useState("");

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    if (open && !dialog.open) {
      setMessage("");
      dialog.showModal();
    } else if (!open && dialog.open) {
      dialog.close();
    }
  }, [open]);

  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    event.currentTarget.reset();
    setMessage("Sign-in is not connected yet. Your details were not sent or saved.");
  };

  return (
    <dialog
      ref={dialogRef}
      className="sign-in-dialog"
      aria-labelledby="sign-in-title"
      onCancel={(event) => { event.preventDefault(); onClose(); }}
      onClick={(event) => { if (event.target === dialogRef.current) onClose(); }}
    >
      <div className="sign-in-heading">
        <div>
          <div className="eyebrow">YOUR LECTURESCRIBE ACCOUNT</div>
          <h2 id="sign-in-title">Sign in</h2>
        </div>
        <button className="sign-in-close" type="button" aria-label="Close sign-in dialog" onClick={onClose}><X size={18} /></button>
      </div>
      <p className="sign-in-description">Sign in to continue to your account.</p>
      <form onSubmit={submit}>
        <label htmlFor="sign-in-email">Email</label>
        <input id="sign-in-email" name="email" type="email" autoComplete="username" placeholder="you@example.com" required />
        <label htmlFor="sign-in-password">Password</label>
        <input id="sign-in-password" name="password" type="password" autoComplete="current-password" placeholder="Your password" required />
        {message && <p className="sign-in-message" role="status">{message}</p>}
        <button className="primary-button sign-in-submit" type="submit">Sign In</button>
      </form>
    </dialog>
  );
}
