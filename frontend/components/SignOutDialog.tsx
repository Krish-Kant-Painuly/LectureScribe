"use client";

import { useEffect, useRef, useState } from "react";
import { LogOut, X } from "lucide-react";

export function SignOutDialog({ open, onClose, onConfirm }: {
  open: boolean;
  onClose: () => void;
  onConfirm: () => Promise<boolean>;
}) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const [signingOut, setSigningOut] = useState(false);

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    if (open && !dialog.open) dialog.showModal();
    else if (!open && dialog.open) dialog.close();
  }, [open]);

  const confirm = async () => {
    if (signingOut) return;
    setSigningOut(true);
    try {
      if (await onConfirm()) onClose();
    } finally {
      setSigningOut(false);
    }
  };

  return (
    <dialog
      ref={dialogRef}
      className="sign-out-dialog"
      aria-labelledby="sign-out-title"
      onCancel={(event) => { event.preventDefault(); if (!signingOut) onClose(); }}
      onClick={(event) => { if (event.target === dialogRef.current && !signingOut) onClose(); }}
    >
      <div className="sign-in-heading">
        <div><div className="eyebrow">YOUR ACCOUNT</div><h2 id="sign-out-title">Sign out?</h2></div>
        <button className="sign-in-close" type="button" aria-label="Close sign-out dialog" onClick={onClose} disabled={signingOut}><X size={18} /></button>
      </div>
      <p className="sign-in-description">You’ll need to sign in again to upload recordings or view your library. Your saved recordings will stay in your account.</p>
      <div className="sign-out-actions">
        <button className="secondary-button" type="button" onClick={onClose} disabled={signingOut}>Cancel</button>
        <button className="primary-button" type="button" onClick={confirm} disabled={signingOut}><LogOut size={16} />{signingOut ? "Signing out…" : "Sign out"}</button>
      </div>
    </dialog>
  );
}
