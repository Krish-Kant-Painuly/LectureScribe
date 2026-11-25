import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "LectureScribe | Your lecture, made legible",
  description: "Turn lecture recordings into transcripts, notes and summaries.",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <html lang="en"><body>{children}</body></html>;
}
