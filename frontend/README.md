# LectureScribe AI - Frontend

A warm, focused study desk for the LectureScribe backend. The UI is deliberately
not a generic white AI dashboard: it uses an ink, sea-glass and coral palette,
editorial typography, a persistent history rail, a real media player and a
transcript that you can click to seek through.

## Run it

```powershell
npm install
copy .env.local.example .env.local
npm run dev
```

Open http://localhost:3000. The backend must be running at the URL in
`NEXT_PUBLIC_API_URL` (default `http://127.0.0.1:8000`).

## What is included

- Drag and drop upload with supported-format guidance
- Responsive single-screen workspace, redesigned for mobile rather than simply shrunk
- Local/private status cues, history rail and persistent job selection
- Honest queued, extracting, transcribing, complete and failed states
- Seekable media player using the backend's range-enabled media endpoint
- Click any transcript segment to seek and play from that moment
- TXT and SRT downloads
- On-demand Summary and Notes tabs, with loading and empty states
- Markdown rendering with GFM support
- Keyboard focus states, touch-sized controls and reduced clutter on small screens

## Design direction

The interface uses tinted neutrals and a committed sea-glass teal accent, with
small coral and yellow signals for warmth. `Space Grotesk` creates a compact
editorial display voice while `DM Sans` keeps long transcripts comfortable.
No dark-mode switch, no decorative gradients, no nested cards, no dashboard
clutter.
