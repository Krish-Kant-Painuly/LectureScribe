"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";
import { X } from "lucide-react";
import { api } from "../lib/api";
import type { Account } from "../lib/types";

export function SignInDialog({ open, onClose, onAuthenticated }: { open: boolean; onClose: () => void; onAuthenticated: (account: Account) => void }) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const [message, setMessage] = useState("");
  const [mode, setMode] = useState<"login" | "register">("login");
  const [submitting, setSubmitting] = useState(false);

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

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (submitting) return;
    setSubmitting(true);
    setMessage("");
    const form = event.currentTarget;
    const values = new FormData(form);
    try {
      const account = mode === "register"
        ? await api.register({ username: String(values.get("username") || ""), email: String(values.get("email") || ""), password: String(values.get("password") || "") })
        : await api.login({ email: String(values.get("email") || ""), password: String(values.get("password") || "") });
      onAuthenticated(account);
      form.reset();
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Could not sign in. Please try again.");
    } finally {
      setSubmitting(false);
    }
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
          <h2 id="sign-in-title">{mode === "register" ? "Create your account" : "Sign in"}</h2>
        </div>
        <button className="sign-in-close" type="button" aria-label="Close sign-in dialog" onClick={onClose}><X size={18} /></button>
      </div>
      <p className="sign-in-description">{mode === "register" ? "Save your recordings and return to them from your library." : "Sign in to continue to your account."}</p>
      <form onSubmit={submit}>
        {mode === "register" && <><label htmlFor="sign-in-username">Username</label><input id="sign-in-username" name="username" type="text" autoComplete="name" minLength={2} maxLength={40} placeholder="Your name" required /></>}
        <label htmlFor="sign-in-email">Email</label>
        <input id="sign-in-email" name="email" type="email" autoComplete="email" placeholder="you@example.com" maxLength={254} required />
        <label htmlFor="sign-in-password">Password</label>
        <input id="sign-in-password" name="password" type="password" autoComplete={mode === "register" ? "new-password" : "current-password"} placeholder={mode === "register" ? "At least 8 characters" : "Your password"} minLength={mode === "register" ? 8 : 1} maxLength={128} required />
        {message && <p className="sign-in-message" role="status">{message}</p>}
        <button className="primary-button sign-in-submit" type="submit" disabled={submitting}>{submitting ? "Please wait…" : mode === "register" ? "Create account" : "Sign in"}</button>
      </form>
      <p className="sign-in-switch">{mode === "register" ? "Already have an account?" : "New to LectureScribe?"} <button type="button" onClick={() => { setMode(mode === "register" ? "login" : "register"); setMessage(""); }}>{mode === "register" ? "Sign in" : "Create account"}</button></p>
    </dialog>
  );
}
