"use client";

import { forwardRef, useEffect, useImperativeHandle, useRef, useState } from "react";

type PlayerStateEvent = { data: number };
type PlayerErrorEvent = { data: number };
type PlayerApi = {
  destroy: () => void;
  getCurrentTime: () => number;
  playVideo: () => void;
  pauseVideo: () => void;
  seekTo: (seconds: number, allowSeekAhead: boolean) => void;
};
type PlayerConstructorOptions = {
  videoId: string;
  playerVars: Record<string, string | number>;
  events: {
    onReady: (event: { target: PlayerApi }) => void;
    onStateChange: (event: PlayerStateEvent) => void;
    onError: (event: PlayerErrorEvent) => void;
  };
};
type YouTubeApi = { Player: new (element: HTMLElement, options: PlayerConstructorOptions) => PlayerApi };

declare global {
  interface Window {
    YT?: YouTubeApi;
    onYouTubeIframeAPIReady?: () => void;
    __lectureScribeYouTubeApi?: Promise<YouTubeApi>;
  }
}

export type YouTubePlayerHandle = { seekTo: (seconds: number) => void };

function loadYouTubeApi(): Promise<YouTubeApi> {
  if (window.YT?.Player) return Promise.resolve(window.YT);
  if (window.__lectureScribeYouTubeApi) return window.__lectureScribeYouTubeApi;

  window.__lectureScribeYouTubeApi = new Promise<YouTubeApi>((resolve, reject) => {
    const previousCallback = window.onYouTubeIframeAPIReady;
    window.onYouTubeIframeAPIReady = () => {
      previousCallback?.();
      if (window.YT?.Player) resolve(window.YT);
      else reject(new Error("The YouTube player did not initialize."));
    };

    let script = document.querySelector<HTMLScriptElement>('script[src="https://www.youtube.com/iframe_api"]');
    if (!script) {
      script = document.createElement("script");
      script.src = "https://www.youtube.com/iframe_api";
      script.async = true;
      document.head.appendChild(script);
    }
    script.addEventListener("error", () => reject(new Error("Could not load the YouTube player.")), { once: true });
  });

  return window.__lectureScribeYouTubeApi;
}

export const YouTubePlayer = forwardRef<YouTubePlayerHandle, {
  videoId: string;
  onTimeUpdate: (seconds: number) => void;
}>(function YouTubePlayer({ videoId, onTimeUpdate }, ref) {
  const hostRef = useRef<HTMLDivElement>(null);
  const playerRef = useRef<PlayerApi | null>(null);
  const onTimeUpdateRef = useRef(onTimeUpdate);
  const [unavailable, setUnavailable] = useState(false);

  useEffect(() => { onTimeUpdateRef.current = onTimeUpdate; }, [onTimeUpdate]);

  useImperativeHandle(ref, () => ({
    seekTo(seconds: number) {
      const player = playerRef.current;
      if (!player) return;
      player.seekTo(seconds, true);
      player.playVideo();
    },
  }), []);

  useEffect(() => {
    let cancelled = false;
    let poll: number | undefined;
    let player: PlayerApi | undefined;
    setUnavailable(false);

    loadYouTubeApi().then((youtube) => {
      if (cancelled || !hostRef.current) return;
      player = new youtube.Player(hostRef.current, {
        videoId,
        playerVars: {
          autoplay: 0,
          controls: 1,
          enablejsapi: 1,
          playsinline: 1,
          rel: 0,
          origin: window.location.origin,
        },
        events: {
          onReady: (event) => {
            playerRef.current = event.target;
            onTimeUpdateRef.current(event.target.getCurrentTime() || 0);
          },
          onStateChange: (event) => {
            if (poll !== undefined) window.clearInterval(poll);
            poll = undefined;
            if (event.data === 1 && player) {
              poll = window.setInterval(() => {
                if (player) onTimeUpdateRef.current(player.getCurrentTime() || 0);
              }, 250);
            } else if (player) {
              onTimeUpdateRef.current(player.getCurrentTime() || 0);
            }
          },
          onError: () => setUnavailable(true),
        },
      });
    }).catch(() => setUnavailable(true));

    return () => {
      cancelled = true;
      if (poll !== undefined) window.clearInterval(poll);
      if (playerRef.current === player) playerRef.current = null;
      player?.destroy();
    };
  }, [videoId]);

  return (
    <div className="youtube-player-shell">
      <div ref={hostRef} className="youtube-player-host" />
      {unavailable && (
        <div className="youtube-player-fallback">
          <p>This video can’t be embedded here.</p>
          <a href={`https://www.youtube.com/watch?v=${encodeURIComponent(videoId)}`} target="_blank" rel="noreferrer">
            Watch on YouTube
          </a>
        </div>
      )}
    </div>
  );
});

YouTubePlayer.displayName = "YouTubePlayer";
