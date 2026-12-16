// YouTube IFrame Player API wrapper: one player at a time, destroyed when the view changes.

let apiPromise = null;
function loadApi() {
  apiPromise ??= new Promise((resolve, reject) => {
    if (window.YT?.Player) return resolve(window.YT);
    window.onYouTubeIframeAPIReady = () => resolve(window.YT);
    const s = document.createElement('script');
    s.src = 'https://www.youtube.com/iframe_api';
    s.onerror = () => { apiPromise = null; reject(new Error('YouTube API failed to load')); };
    document.head.appendChild(s);
  });
  return apiPromise;
}

let current = null;

export function destroyPlayer() {
  if (current) { try { current.destroy(); } catch { /* already gone */ } current = null; }
}

/** Mounts a player in `host` (an empty element). `onError` fires on any load/playback error. */
export async function mountPlayer(host, videoId, onError) {
  destroyPlayer();
  const target = document.createElement('div');
  host.appendChild(target);
  try {
    const YT = await loadApi();
    if (!host.isConnected) return;
    const player = new YT.Player(target, {
      videoId,
      playerVars: { playsinline: 1, rel: 0, origin: location.origin },
      events: { onError },
    });
    current = player;
  } catch (e) {
    onError(e);
  }
}
