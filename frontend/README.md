# Frontend

The LectureScribe frontend is a Next.js application. The full project setup, backend configuration, privacy notes, and run instructions are in the [root README](../README.md).

## Quick start

From this directory in PowerShell:

```powershell
npm ci
Copy-Item .env.local.example .env.local
npm run dev
```

The frontend runs at [http://localhost:3000](http://localhost:3000) and expects the backend at `http://127.0.0.1:8000` by default. Set `NEXT_PUBLIC_API_URL` in `.env.local` to change it.
