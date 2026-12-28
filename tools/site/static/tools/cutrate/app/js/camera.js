// The camera: opening it, holding its settings still, and reading its frames
// with the times they were taken.

// Why there is no camera, in words for the page.
export function explain(error, { secure = globalThis.isSecureContext } = {}) {
  if (!secure || (error && error.name === 'NoCameraApi')) return ['This page can\u2019t use the camera here', 'A browser gives the camera only to a page whose address starts with https (or to localhost). Open Cutrate from its https address.'];
  switch (error && error.name) {
    case 'NotAllowedError': return ['The camera wasn\u2019t allowed', 'Cutrate can\u2019t measure without it. Allow the camera for this page in your browser\u2019s site settings, then try again. On an iPhone, also look in Settings, under your browser.'];
    case 'NotFoundError': case 'OverconstrainedError': return ['No camera was found', 'Cutrate needs a phone or a computer with a camera.'];
    case 'NotReadableError': case 'AbortError': return ['The camera didn\u2019t start', 'Another app may be using it. Close other camera apps and video calls, then try again.'];
    case 'Hidden': return ['The camera was closed', 'You left this page, so Cutrate turned the camera off and dropped the measurement. Keep the page open for the 30 seconds.'];
    case 'Turned': return ['The phone was turned', 'Turning the phone moved the TV out of the box, so there is no result. Hold it one way for the 30 seconds.'];
    case 'Ended': return ['The camera stopped', 'The phone turned the camera off part-way, so there is no result.'];
    default: return ['The camera didn\u2019t work', 'Something went wrong with the camera. Try again, or restart the browser.'];
  }
}

export async function openCamera() {
  if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) throw Object.assign(new Error('no camera API'), { name: 'NoCameraApi' });
  return navigator.mediaDevices.getUserMedia({ audio: false, video: { facingMode: { ideal: 'environment' }, width: { ideal: 1280 }, height: { ideal: 720 }, frameRate: { ideal: 30 } } });
}

// Fixes exposure, focus and white balance where the browser can. Resolves to
// the names of those that are held; the rest go on by themselves, and the
// detector has to tell their shifts apart.
export async function holdSettings(track) {
  const held = [];
  const can = track.getCapabilities ? track.getCapabilities() : {};
  const now = track.getSettings ? track.getSettings() : {};
  for (const [mode, value, name] of [['exposureMode', 'exposureTime', 'exposure'], ['focusMode', 'focusDistance', 'focus'], ['whiteBalanceMode', 'colorTemperature', 'colour']]) {
    if (!Array.isArray(can[mode]) || !can[mode].includes('manual')) continue;
    const want = { [mode]: 'manual' };
    if (now[value] !== undefined) want[value] = now[value]; // stay where it is
    try {
      await track.applyConstraints({ advanced: [want] });
      if (track.getSettings()[mode] === 'manual') held.push(name);
    } catch { /* not on this phone */ }
  }
  return held;
}

// Which clock to trust for a frame's time. captureTime is when the camera took
// it, but not every browser gives it, and some give one that stands still.
export function pickClock(samples) {
  for (const key of ['captureTime', 'mediaTime']) {
    const v = samples.map((s) => s[key]);
    if (v.length > 2 && v.every((x) => Number.isFinite(x)) && v.every((x, i) => !i || x > v[i - 1])) return { key, scale: key === 'captureTime' ? 1 / 1000 : 1 };
  }
  return { key: 'now', scale: 1 / 1000 };
}

// Plays the camera in a video element. A camera that opens but sends no picture
// would leave the page waiting: in some browsers play() never ends, in others
// it says it plays.
export async function startVideo(video, wait = 10000) {
  let timer, on = true;
  const picture = async () => { await video.play(); while (on && !video.videoWidth) await new Promise((ok) => setTimeout(ok, 50)); };
  const late = new Promise((_, no) => { timer = setTimeout(() => no(Object.assign(new Error('no picture'), { name: 'NotReadableError' })), wait); });
  try { await Promise.race([picture(), late]); } finally { on = false; clearTimeout(timer); }
}

// Calls fn({ now, mediaTime, captureTime }) for each new camera frame. Returns a
// stop function. Without requestVideoFrameCallback it can't know which frames
// are new, and says so with `guess`: the clock of a camera's video runs on
// between frames, so most come twice on a screen that redraws 60 times a second.
export function eachFrame(video, fn) {
  let on = true;
  if (video.requestVideoFrameCallback) {
    const next = (now, meta) => {
      if (!on) return;
      video.requestVideoFrameCallback(next);
      fn({ now, mediaTime: meta.mediaTime, captureTime: meta.captureTime });
    };
    video.requestVideoFrameCallback(next);
  } else {
    let last = -1;
    const next = (now) => {
      if (!on) return;
      requestAnimationFrame(next);
      if (video.currentTime !== last) { last = video.currentTime; fn({ now, guess: true }); }
    };
    requestAnimationFrame(next);
  }
  return () => { on = false; };
}

// Whether a guessed frame is only the one before it again. A camera's own noise
// makes two real frames differ; if they don't for a tenth of a second, the
// picture is truly still, and counts.
export function sameFrame(a, b, seconds) {
  if (!b || seconds >= 0.1 || a.length !== b.length) return false;
  for (let i = 0; i < a.length; i++) if (a[i] !== b[i]) return false;
  return true;
}

// The small picture's size: 160 on the long side, even numbers, the camera's shape.
export function smallSize(width, height) {
  const k = 160 / Math.max(width, height), even = (v) => Math.max(2, Math.round(v * k / 2) * 2);
  return { width: even(width), height: even(height) };
}
