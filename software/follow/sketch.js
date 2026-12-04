// noprotect   (keeps the p5 editor from cutting off long-running loops, like the one listening to the T-Display)
// Desk arm brain, in p5.js
//
//   laptop camera -> your face (ml5) -> a mood (the tomato's rules)
//                                    -> the T-Display draws the eyes (Web Serial, over the USB cable)
//                                    -> the arm's angles (a pretend arm for now; the real one once we have his servo details)
//
//   your hand (ml5 handPose)        -> thumbs up: the eyes smile; middle finger: the eyes get angry
//
// Use Chrome (Web Serial). Click "Connect T-Display" once and pick the ESP32 port; after that it reconnects by itself.
// Keys: c calibrate (sit straight in front of the arm, look at it, press c)   m flip left/right
//       w pretend wave   s pretend you've sat 45 min   z skip 30 s ahead
//       1 pretend thumbs up   2 pretend middle finger
// T-Display buttons: BOOT = m, KEY = w.
//
// Served by Arm Doctor (http://127.0.0.1:8765/follow/), the arm is real: the angles go to Arm Doctor 20 times a
// second and it drives the servos (40% torque, slow speed, safe ranges). Space = Torque OFF.
// Anywhere else (the p5 web editor) the arm is a dry run.

// ---------------- things to tweak ----------------
const CAM_HFOV = 70;          // the laptop camera's view across, degrees (most MacBooks: 65-75)
const FOLLOW = 1.0;           // 1.0: the arm turns exactly towards you; less = lazier
const J1_RANGE = 80;          // the base turns at most this far either way from facing you (Arm Doctor also keeps it in its safe range)
const J4_RANGE = 25;          // the head tilts at most this far up or down
const DEADBAND = 2;           // degrees: smaller changes are ignored, so the arm doesn't twitch
const SPEED_J1 = 60, SPEED_J4 = 40, SPEED_POSE = 45;   // degrees a second

// the tomato's rules
const MOTION_MIN = 8, SURPRISE_JUMP = 150, HAPPY_LEVEL = 150, HAPPY_HOLD = 0.8, DARK_LEVEL = 12;
const SLEEPY_AFTER = 25, SLEEP_AFTER = 60, PEEKABOO = 3, SIT_LIMIT = 45 * 60, AWAY_RESET = 120;
const GAIN = 1.8;             // eyes: how far they move for how far you move in the picture

// hand signs
const SIGN_HOLD = 0.3;        // seconds a sign has to be held before it counts
const HAPPY_SIGN_FOR = 2.5, ANGRY_SIGN_FOR = 3;   // how long the mood lasts after you drop your hand
const STRAIGHT = 1.2, FOLDED = 1.0;   // fingertip-to-wrist vs knuckle-to-wrist: about 1.35 for a straight finger, 0.6 folded

// his arm (Bunny Arm): mm, degrees; servos 1-4 from the base up. Every horn was fitted at 2048 with the arm
// straight up and facing forward, so 0 deg = 2048 on every joint.
// Angles: q1 0 = the base faces you (Arm Doctor's J1_FRONT), + = the arm turns to its own left;
// q2, q3, q4 + = tips toward the front (q4 +: the face looks down).
const J2_AT = [24, 112], L1 = 110, L2 = 100, L_HEAD = 55;
const UPRIGHT = { q1: 0, q2: 0, q3: 0, q4: 0 };        // straight up, facing forward
const BUNNY = { q1: 0, q2: -80, q3: 105, q4: -26 };   // mood pose: sitting up like a bunny, looking ahead
const NAP = { q2: -50, q3: 140, q4: -75 };            // mood pose: head bowed, still facing forward
const SERVO_ZERO = { q1: 0, q2: 0, q3: 0, q4: 0 };    // joint angle at servo position 2048
const SERVO_SIGN = { q1: 1, q2: 1, q3: 1, q4: 1 };    // which way each servo turns for "+": the direction check sets it
const STAGES = ['', 'base only', '+ head tilt', '+ mood poses'];   // how much of the arm follows (start with 1)

// hand-sign moves (on top of following)
const HAPPY_MOVE = 2.4;       // s: the base wiggles about +-10 deg twice while the head nods
const ANGRY_SHAKE = 1.0;      // s: the head tips back with a short shake, then the arm stays turned a little away

// the real arm, when this page is served by Arm Doctor
const SERVER = location.port === '8765';
const ARM_HZ = 20;

const INK = 20, SOFT = 140, RED = [215, 38, 30], BG = [236, 235, 230], PANEL = [246, 245, 241];

let video, faceMesh, faces = [], small, prevCells = null;
let handPose, hands = [], handLinks = [];
const SIGN = { cand: '', since: 0, code: '', fake: '', fakeUntil: 0 };
let face = null, faceT = -9;          // your face, smoothed: {x, y, w} in video pixels
let reading = null;
let skew = 0, fakeUntil = 0, t0 = 0, lastNow = null;
let settings = {};
const M = newMoods();
const A = newArm();
const S = { port: null, writer: null, busy: false, ok: false, err: '', lastSend: 0 };
const ARM = { port: '', on: false, busy: false, reply: null, err: '', lastSend: 0, sign: {}, locked: false, startedAt: 0 };

function preload() {
  faceMesh = ml5.faceMesh({ maxFaces: 1, refineLandmarks: false, flipped: true });
  handPose = ml5.handPose({ maxHands: 2, flipped: true });
}

function setup() {
  const cnv = createCanvas(1180, 640);
  pixelDensity(1);
  Object.assign(cnv.elt.style, { width: '100%', height: 'auto', maxWidth: '1180px' });   // shrinks to fit the preview (p5's own .style() would also shrink what background() clears)
  textFont('Helvetica');
  video = createCapture(VIDEO, { flipped: true });
  video.size(640, 480);
  video.hide();
  faceMesh.detectStart(video, r => { faces = r; });
  handPose.detectStart(video, r => { hands = r; });
  handLinks = handPose.getConnections();
  small = createGraphics(160, 120);
  small.pixelDensity(1);
  try { settings = JSON.parse(localStorage.getItem('deskArmBrain') || '{}'); } catch (e) { settings = {}; }
  M.mirror = !!settings.mirror;
  if (settings.calibration) A.cal = settings.calibration;
  A.stage = [1, 2, 3].includes(settings.stage) ? settings.stage : 1;
  A.face = typeof settings.faceOffset === 'number' ? settings.faceOffset : 0;   // fine-tuning around "facing you"
  const bar = createDiv('').class('bar');
  const b1 = createButton('Connect T-Display'); b1.parent(bar); b1.mousePressed(connectScreen);
  const b2 = createButton('Calibrate (c)'); b2.parent(bar); b2.mousePressed(() => keyAct('c'));
  const b3 = createButton('Pretend wave (w)'); b3.parent(bar); b3.mousePressed(() => keyAct('w'));
  if (SERVER) armControls();
  t0 = millis() / 1000;
  autoConnect();
}

function clock() { return millis() / 1000 - t0 + skew; }

function draw() {
  const now = clock();
  const dt = lastNow === null ? 1 / 30 : constrain(now - lastNow, 0, 0.2);
  lastNow = now;
  reading = look(now);
  if (now < fakeUntil) { reading.m = 240; reading.mx = 500 + floor(320 * sin(now * 18.85)); reading.my = 470; }
  reading.sign = readSign(now);
  moodsReading(M, reading, now);
  if (reading.sign) signMood(M, reading.sign, now);
  moodsTick(M, now);
  armUpdate(A, reading, M, now, dt);
  if (SERVER && ARM.on && now - ARM.lastSend >= 1 / ARM_HZ) { ARM.lastSend = now; armSend(); }
  if (now - S.lastSend > 1 / 15) {                 // about 15 lines a second
    S.lastSend = now;
    const g = gaze(M), c = captions(M, now);
    send(`E ${M.mood} ${g[0].toFixed(3)} ${g[1].toFixed(3)}|${c[0]}|${c[1]}\n`);
  }
  drawAll(now);
}

// =====================================================================
//  seeing: your face, and what moved
// =====================================================================
function look(now) {
  if (faces.length) {
    const b = faces[0].box;
    const v = { x: b.xMin + b.width / 2, y: b.yMin + b.height / 2, w: b.width };
    face = (!face || now - faceT > 0.4) ? v : { x: (face.x + v.x) / 2, y: (face.y + v.y) / 2, w: (face.w + v.w) / 2 };
    faceT = now;
  } else if (face && now - faceT > 0.4) face = null;      // keep it through a missed frame or two
  // motion: a 20 x 15 grid of 8 x 8 cells, the same as the tomato's camera
  small.image(video, 0, 0, 160, 120);
  small.loadPixels();
  const cells = new Float32Array(300);
  let total = 0;
  for (let gy = 0; gy < 15; gy++) {
    for (let gx = 0; gx < 20; gx++) {
      let s = 0;
      for (let y = gy * 8; y < gy * 8 + 8; y++) {
        for (let x = gx * 8; x < gx * 8 + 8; x++) {
          const i = (y * 160 + x) * 4;
          s += small.pixels[i] * 0.3 + small.pixels[i + 1] * 0.59 + small.pixels[i + 2] * 0.11;
        }
      }
      cells[gy * 20 + gx] = s / 64; total += s / 64;
    }
  }
  const r = { fx: -1, fy: -1, fw: 0, m: 0, mx: -1, my: -1, light: Math.round(total / 300), moved: null };
  if (prevCells) {
    let prevTotal = 0; for (let i = 0; i < 300; i++) prevTotal += prevCells[i];
    const shift = (total - prevTotal) / 300;                // take out auto-exposure
    let n = 0, sx = 0, sy = 0, sw = 0;
    r.moved = new Uint8Array(300);
    for (let i = 0; i < 300; i++) {
      const d = Math.abs(cells[i] - prevCells[i] - shift);
      if (d > 12) { r.moved[i] = 1; n++; sx += (i % 20 + 0.5) * d; sy += (Math.floor(i / 20) + 0.5) * d; sw += d; }
    }
    r.m = Math.round(n * 1000 / 300);
    if (n) { r.mx = Math.round(sx / sw / 20 * 1000); r.my = Math.round(sy / sw / 15 * 1000); }
  }
  prevCells = cells;
  if (face) { r.fx = face.x / video.width * 1000; r.fy = face.y / video.height * 1000; r.fw = face.w / video.width * 1000; }
  return r;
}

// =====================================================================
//  hand signs: thumbs up and the middle finger, read from the 21 points of each hand
// =====================================================================
// Points: 0 wrist; thumb 1-4; index 5-8; middle 9-12; ring 13-16; pinky 17-20 (knuckle, middle joint, top joint, tip).
function handSign(h) {
  const k = h.keypoints, k3 = h.keypoints3D;
  if (!k || k.length < 21) return { sign: '', code: '' };
  const P = k3 && k3.length === 21 ? k3 : k;                 // bends in 3D (the hand can be turned any way); "up" in the picture
  const d = (a, b) => Math.hypot(P[a].x - P[b].x, P[a].y - P[b].y, (P[a].z || 0) - (P[b].z || 0));
  const reach = f => d(f + 3, 0) / d(f + 1, 0);               // fingertip vs middle joint, both from the wrist
  const [ri, rm, rr, rp] = [5, 9, 13, 17].map(reach);
  const ys = k.map(p => p.y), xs = k.map(p => p.x);
  const size = (Math.max(...ys) - Math.min(...ys)) + (Math.max(...xs) - Math.min(...xs));
  const highest = (i) => { let m = Infinity; for (let j = 1; j < 21; j++) if (j !== i) m = Math.min(m, ys[j]); return m; };
  // thumb: fairly straight, pointing up, its tip above every other point of the hand
  const straight = d(2, 4) / (d(2, 3) + d(3, 4));
  const tx = k[4].x - k[2].x, ty = k[4].y - k[2].y;
  const thumbUp = straight > 0.85 && -ty / Math.hypot(tx, ty) > 0.6 && ys[4] < highest(4) - 0.06 * size;
  const code = (thumbUp ? '^' : 't') + [ri, rm, rr, rp].map(r => r > STRAIGHT ? '|' : r < FOLDED ? 'o' : '~').join('');
  if (thumbUp && ri < FOLDED && rm < FOLDED && rr < FOLDED && rp < FOLDED) return { sign: 'thumbs up', code };
  if (rm > STRAIGHT && ri < FOLDED && rr < FOLDED + 0.1 && rp < FOLDED + 0.1 && ys[12] < highest(12) && ys[12] < ys[10])
    return { sign: 'middle finger', code };
  return { sign: '', code };
}

function readSign(now) {
  let s = '', code = '';
  for (const h of hands) { const r = handSign(h); code = r.code; if (r.sign) { s = r.sign; break; } }
  SIGN.code = hands.length ? code : '';
  if (now < SIGN.fakeUntil) return SIGN.fake;
  if (s !== SIGN.cand) { SIGN.cand = s; SIGN.since = now; }  // a new sign: wait to see it held
  return s && now - SIGN.since >= SIGN_HOLD ? s : '';
}

function signMood(M, s, now) {
  if (M.dark) return;
  M.lastSeen = now;
  if (s === 'thumbs up') {
    setMood(M, 'happy', now);
    M.happyUntil = Math.max(M.happyUntil, now + HAPPY_SIGN_FOR); M.holdUntil = now + HAPPY_SIGN_FOR;
  } else if (s === 'middle finger') {
    setMood(M, 'angry', now);
    M.holdUntil = now + ANGRY_SIGN_FOR;
    M.banner = ['How', 'rude!']; M.bannerUntil = now + ANGRY_SIGN_FOR;
  }
}

// =====================================================================
//  feeling: the tomato's moods, with your face counting as "you're there"
// =====================================================================
function newMoods() {
  return { mood: 'awake', since: 0, lastSeen: 0, happyUntil: 0, busySince: 0, activity: 0, dark: false,
           sitSince: 0, owedWalk: false, banner: ['', ''], bannerUntil: 0, seen: [0, 0], want: [0, 0], nextGlance: 0, mirror: false,
           holdUntil: 0 };                                      // a hand sign's mood holds until then
}

function setMood(M, m, now) {
  if (m === M.mood) return;
  M.mood = m; M.since = now;
  if (m === 'happy') M.happyUntil = now + 2.5;
}

function lookAt(M, x, y) {
  let nx = (x - 500) / 500, ny = (y - 500) / 500;          // a mirror picture: you to the right, eyes to the right
  if (M.mirror) nx = -nx;
  let gx = constrain(nx * GAIN, -1, 1), gy = constrain(ny * GAIN, -1, 1);
  const r = Math.hypot(gx, gy);
  if (r > 1) { gx /= r; gy /= r; }
  M.want = M.seen = [gx, gy];
}

function moodsReading(M, r, now) {
  M.activity = M.activity * 0.75 + r.m * 0.25;
  if (!M.dark && r.light < DARK_LEVEL) { M.dark = true; setMood(M, 'asleep', now); }
  else if (M.dark && r.light > DARK_LEVEL + 8) {
    M.dark = false;
    if (now - M.lastSeen > AWAY_RESET) M.sitSince = 0;
    M.lastSeen = now; setMood(M, 'surprised', now);
  }
  if (M.dark) return;
  const isFace = r.fx >= 0, moving = r.m >= MOTION_MIN && r.mx >= 0;
  if (!isFace && !moving) return;
  if (isFace) lookAt(M, r.fx, r.fy); else lookAt(M, r.mx, r.my);
  const quiet = now - M.lastSeen;
  const back = M.sitSince && quiet > AWAY_RESET;
  if (!M.sitSince || back) {                                 // you just arrived, or came back from a break
    M.sitSince = now;
    if (M.owedWalk) {
      M.owedWalk = false; M.lastSeen = now;
      setMood(M, 'happy', now); M.happyUntil = now + 4;
      M.banner = ['Nice', 'walk!']; M.bannerUntil = now + 4;
      return;
    }
  }
  if (now < M.holdUntil) { M.lastSeen = now; return; }       // a hand sign is in charge for now
  if (M.mood === 'asleep') { if (isFace || r.m >= MOTION_MIN * 2) setMood(M, 'surprised', now); else return; }
  else if (M.mood === 'sleepy') setMood(M, 'awake', now);
  else if (M.mood !== 'happy' && quiet > PEEKABOO && (isFace || r.m >= SURPRISE_JUMP)) setMood(M, 'surprised', now);   // peekaboo
  M.lastSeen = now;
}

function moodsTick(M, now) {
  const quiet = now - M.lastSeen;
  if (M.activity >= HAPPY_LEVEL && !M.dark) { if (!M.busySince) M.busySince = now; } else M.busySince = 0;
  if (now < M.holdUntil && !M.dark) return;                    // a hand sign is in charge for now
  const sitLong = M.sitSince && !M.dark && now - M.sitSince >= SIT_LIMIT;
  if (sitLong && quiet < SLEEPY_AFTER && ['awake', 'happy', 'sleepy'].includes(M.mood)) { setMood(M, 'angry', now); M.owedWalk = true; }
  const busyLong = M.busySince && now - M.busySince > HAPPY_HOLD;
  switch (M.mood) {
    case 'angry': if (!sitLong) setMood(M, 'awake', now); else if (quiet > SLEEPY_AFTER) setMood(M, 'sleepy', now); break;
    case 'surprised': if (now - M.since > 1.3) setMood(M, busyLong ? 'happy' : 'awake', now); break;
    case 'awake': if (busyLong) setMood(M, 'happy', now); else if (quiet > SLEEPY_AFTER) setMood(M, 'sleepy', now); break;
    case 'happy': if (M.busySince) M.happyUntil = now + 2.5; if (now > M.happyUntil) setMood(M, 'awake', now); break;
    case 'sleepy': if (quiet > SLEEP_AFTER) setMood(M, 'asleep', now); break;
  }
  if (M.mood === 'awake' && quiet > 4 && now >= M.nextGlance) {         // nobody moving: a little look around
    if (Math.random() < 1 / 3) M.want = M.seen;
    else {
      let gx = M.seen[0] + random(-0.2, 0.2), gy = M.seen[1] + random(-0.24, 0.24);
      const r = Math.hypot(gx, gy); if (r > 1) { gx /= r; gy /= r; }
      M.want = [gx, gy];
    }
    M.nextGlance = now + random(1.5, 4.5);
  }
}

function gaze(M) { return M.mood === 'sleepy' ? [M.seen[0], Math.max(M.seen[1], 8 / 34)] : M.want; }

function captions(M, now) {
  if (now < M.bannerUntil) return M.banner;
  if (M.mood === 'angry') return Math.floor(now / 2.5) % 2 ? ['Sitting', `${Math.floor((now - M.sitSince) / 60)} min`] : ['Take a', 'walk!'];
  return ['', ''];
}

// =====================================================================
//  moving: where the arm should point. The laptop camera stays put, so where you are in the picture is a direction.
// =====================================================================
function newArm() {
  return { q: { ...UPRIGHT }, track: [0, 0], cal: [0, 0], stage: 1, face: 0, f: 0.5 / Math.tan(CAM_HFOV / 2 * Math.PI / 180) };
}

function bearing(A, fx, fy) {          // your direction from the camera, degrees: + = the arm's left (your right) / up
  const ah = Math.atan((fx / 1000 - 0.5) / A.f) * 180 / Math.PI;
  const av = Math.atan((0.5 - fy / 1000) / (A.f * 640 / 480)) * 180 / Math.PI;
  return [ah, av];
}

function armUpdate(A, r, M, now, dt) {
  if (r.fx >= 0 && M.mood !== 'asleep') {
    const fx = M.mirror ? 1000 - r.fx : r.fx;
    const [ah, av] = bearing(A, fx, r.fy);
    const want = [constrain((ah - A.cal[0]) * FOLLOW, -J1_RANGE, J1_RANGE), constrain((av - A.cal[1]) * FOLLOW, -J4_RANGE, J4_RANGE)];
    if (Math.abs(want[0] - A.track[0]) > DEADBAND || Math.abs(want[1] - A.track[1]) > DEADBAND) A.track = want;
  }
  // stage 1: only the base follows you, the rest stays upright; 2: the head tilts too; 3: mood poses (bunny / nap)
  const pose = A.stage >= 3 ? (M.mood === 'asleep' ? NAP : BUNNY) : UPRIGHT, since = now - M.since;
  const tilt = A.stage >= 2 && M.mood !== 'asleep' ? A.track[1] : 0;
  const g = { q1: A.track[0] + A.face, q2: pose.q2, q3: pose.q3, q4: pose.q4 - tilt };   // A.face: "Where it faces"
  if (A.stage >= 2 && M.mood === 'surprised' && since < 0.8) g.q4 -= 6;                 // head pops up
  if (A.stage >= 2 && M.mood === 'sleepy') g.q4 += 10;                                  // drooping
  if (A.stage < 3 && M.mood === 'asleep') g.q4 += 15;                                   // a small bow (stage 3 naps)
  if (M.mood === 'happy' && since < HAPPY_MOVE) {             // happy move (thumbs up, or a wave)
    g.q1 += 10 * tri(since / 1.2);                            // side to side twice, about 33 deg/s
    g.q4 += 6 * (0.5 - 0.5 * Math.cos(TWO_PI * since / 0.8)); // three little nods
  }
  if (M.mood === 'angry') {                                   // angry move (middle finger, or sitting too long)
    if (since < ANGRY_SHAKE) { g.q4 -= 12; g.q1 += 4 * tri(since / 0.5); }      // head back, a short shake
    else { g.q4 -= 6; g.q1 += A.track[0] >= 0 ? -20 : 20; }                     // then turned a little away
  }
  g.q1 = constrain(g.q1, -J1_RANGE - 5, J1_RANGE + 5);
  for (const [k, spd] of [['q1', SPEED_J1], ['q4', SPEED_J4], ['q2', SPEED_POSE], ['q3', SPEED_POSE]]) {
    const step = spd * dt;
    A.q[k] += constrain(g[k] - A.q[k], -step, step);
  }
}

function armLine(sv) {                                        // the status line about the real arm
  if (!SERVER) return `servos 1-4 would get   ${sv.q1}   ${sv.q2}   ${sv.q3}   ${sv.q4}     (arm not connected: dry run)`;
  const d = ARM.reply, nums = o => [1, 2, 3, 4].map(i => (o && o[i] != null ? o[i] : '–')).join('  ');
  if (ARM.on && d) {
    const hot = Object.values(d.temp || {}), t = hot.length ? `   ${Math.max(...hot)} °C` : '';
    const ref = d.refused ? `   (${d.refused} jumps refused)` : '';
    const held = A.stage >= 3 && !(signed(2) && signed(3)) ? '   (shoulder + elbow stay upright until the direction check)' : '';
    return `arm: ${d.msg || 'starting…'}   sent ${nums(d.sent)}   now ${nums(d.pos)}${t}${ref}${held}`;
  }
  if (ARM.on) return 'arm: starting…';
  if (ARM.err) return 'arm: ' + ARM.err;
  return `arm: not following. Press "Start following"   [moves ${A.stage}: ${STAGES[A.stage]}]`;
}

function signed(i) { return ARM.sign[i] === 1 || ARM.sign[i] === -1; }

async function flip(i) {                                     // the base (1) or the head (4) went the wrong way
  const now = signed(i) ? ARM.sign[i] : 1, s = -now;
  try {
    const d = await api('follow_settings', { sign: { [i]: s } });
    ARM.sign = d.sign || ARM.sign; SERVO_SIGN['q' + i] = s; DIR.refresh();
  } catch (e) { ARM.err = "Arm Doctor isn't answering"; }
}

function tri(x) { return (2 / Math.PI) * Math.asin(Math.sin(TWO_PI * x)); }   // triangle wave, -1..1, starts at 0 going up

function servoNumbers(A) {
  const o = {};
  for (const k of ['q1', 'q2', 'q3', 'q4']) o[k] = Math.round(2048 + SERVO_SIGN[k] * (A.q[k] - SERVO_ZERO[k]) * 4096 / 360);
  return o;
}

// =====================================================================
//  the real arm: Arm Doctor drives the servos, this page sends it the angles
// =====================================================================
async function api(name, body = {}) {
  const r = await fetch('/api/' + name, { method: 'POST', headers: { 'Content-Type': 'application/json' },
                                          body: JSON.stringify({ port: ARM.port, ...body }) });
  return r.json();
}

async function armPort() {                                   // the arm's USB adapter (CH343), as Arm Doctor sees it
  if (ARM.port) return ARM.port;
  const d = await api('ports');
  const p = (d.ports || []).find(x => x.adapter);
  ARM.port = p ? p.device : '';
  return ARM.port;
}

async function loadSigns() {
  try {
    const d = await api('follow_settings');
    ARM.sign = d.sign || {};
    for (const i of [1, 2, 3, 4]) SERVO_SIGN['q' + i] = ARM.sign[i] === -1 ? -1 : 1;
    DIR.refresh();
  } catch (e) { ARM.err = "Arm Doctor isn't answering"; }
}

async function startFollow() {
  ARM.err = '';
  if (ARM.on) return;
  try {
    if (!(await armPort())) { ARM.err = "Can't find the arm's USB adapter. Check its USB cable."; return; }
    A.q = { ...UPRIGHT }; A.track = [0, 0];                   // the arm starts from upright, so the page does too
    const d = await api('follow_start', { limit: 40 });
    if (d.error) { ARM.err = d.error; return; }
    ARM.on = true; ARM.startedAt = clock(); ARM.reply = null; ARM.locked = true;
  } catch (e) { ARM.err = "Arm Doctor isn't answering"; }
}

async function stopFollow() {
  ARM.on = false;
  try {
    await api('follow_stop'); ARM.err = 'Stopping: back to upright…';
    for (let k = 0; k < 24; k++) {                           // watch it finish (12 s at most)
      await new Promise(r => setTimeout(r, 500));
      const L = await api('live');
      if (ARM.on) return;
      if (!L.busy) { ARM.err = L.error || L.msg || 'Stopped'; return; }
    }
  } catch (e) { ARM.err = "Arm Doctor isn't answering"; }
}

async function torqueOff() {
  ARM.on = false; ARM.locked = false;
  try {
    const d = await api('torque', { on: false });
    ARM.err = d.error || (d.errors && d.errors.length ? d.errors.join('; ') : 'Torque OFF: the arm is loose');
  } catch (e) { ARM.err = "Arm Doctor isn't answering"; }
}

function armSend() {
  if (ARM.busy) return;
  ARM.busy = true;
  const q = {};
  for (const k of ['q1', 'q2', 'q3', 'q4']) q[k] = Math.round(A.q[k] * 100) / 100;
  api('follow_frame', { q, mood: M.mood })
    .then(d => {
      ARM.reply = d;
      if (!d.following && clock() - ARM.startedAt > 1.5) { ARM.on = false; ARM.err = d.error || d.msg || 'Stopped'; }
    })
    .catch(() => { ARM.err = "Arm Doctor isn't answering"; })
    .finally(() => { ARM.busy = false; });
}

// buttons under the window, and the one-time direction check
const DIR = { rows: {}, refresh() {} };
const DIR_Q = {
  4: ['J4 wrist', 'Which way did the head tip?', 'Toward the front (face down)', 'Toward the back (face up)'],
  3: ['J3 elbow', 'Which way did the forearm tip?', 'Toward the front', 'Toward the back'],
  2: ['J2 shoulder', 'Which way did the upper arm tip?', 'Toward the front', 'Toward the back'],
  1: ['J1 base', 'Which way did the base turn?', "To the arm's own left", "To the arm's own right"],
};

function armControls() {
  const bar = createDiv('').class('bar');
  const go = createButton('Start following'); go.parent(bar); go.class('go'); go.mousePressed(startFollow);
  const st = createButton('Stop (back to facing you)'); st.parent(bar); st.mousePressed(stopFollow);
  const off = createButton('■ Torque OFF (space)'); off.parent(bar); off.class('stop'); off.mousePressed(torqueOff);
  const f1 = createButton('Base turns away from you? Flip'); f1.parent(bar); f1.mousePressed(() => flip(1));
  const f4 = createButton('Head nods the wrong way? Flip'); f4.parent(bar); f4.mousePressed(() => flip(4));
  createSpan('&nbsp; Moves:').parent(bar);
  for (const n of [1, 2, 3]) {
    const l = createElement('label'); l.parent(bar);
    const r = createElement('input'); r.attribute('type', 'radio'); r.attribute('name', 'stage'); r.parent(l);
    if (A.stage === n) r.attribute('checked', '');
    r.elt.onchange = () => { A.stage = n; settings.stage = n; saveSettings(); };
    l.elt.append(` ${n} ${STAGES[n]}`);
  }
  // where the base faces: shifts the direction it treats as "facing you" (live while it follows; remembered)
  const fbar = createDiv('').class('bar');
  createElement('b', 'Where it faces:').parent(fbar);
  const faceTxt = createSpan('');
  const showFace = () => faceTxt.html(A.face === 0 ? 'centre' : `${Math.abs(A.face)}° to your ${A.face > 0 ? 'right' : 'left'}`);
  const nudge = d => { A.face = constrain(A.face + d, -60, 60); settings.faceOffset = A.face; saveSettings(); showFace(); };
  for (const [label, d] of [['◀ 10°', -10], ['◀ 2°', -2]]) { const b = createButton(label); b.parent(fbar); b.mousePressed(() => nudge(d)); }
  faceTxt.parent(fbar); faceTxt.style('min-width', '130px').style('text-align', 'center');
  for (const [label, d] of [['2° ▶', 2], ['10° ▶', 10]]) { const b = createButton(label); b.parent(fbar); b.mousePressed(() => nudge(d)); }
  const fr = createButton('Reset'); fr.parent(fbar); fr.mousePressed(() => nudge(-A.face));
  createSpan('◀ ▶ = your left / right as you face the arm. Nudge while it follows until it points at you.').class('muted').parent(fbar);
  showFace();
  const p = createDiv('').class('panel');
  createElement('h3', 'Direction check: only needed for Moves 3 (the bunny and nap poses)').parent(p);
  createDiv("Following and the hand-sign moves work without it: if the base or head goes the wrong way, use Flip above. " +
            "The shoulder and elbow stay upright until they're checked. To check a joint: arm roughly upright, hands clear, " +
            "click Test; it moves to its middle, then about 13° one way at 40% strength, and back when you answer. " +
            "Answer from the arm's point of view: its front is the way it faces.").class('muted').parent(p);
  for (const i of [4, 3, 2, 1]) {                           // wrist first, base last, like Arm Doctor's checks
    const [name, q, a, b] = DIR_Q[i];
    const row = createDiv('').class('row'); row.parent(p);
    createElement('b', name).parent(row);
    const t = createButton('Test'); t.parent(row);
    const ask = createSpan(''); ask.parent(row); ask.hide();
    createSpan(q + ' ').parent(ask);
    const ba = createButton(a); ba.parent(ask);
    const bb = createButton(b); bb.parent(ask);
    const msg = createSpan(''); msg.class('muted'); msg.parent(row);
    t.mousePressed(() => testJoint(i));
    ba.mousePressed(() => answerJoint(i, 1));
    bb.mousePressed(() => answerJoint(i, -1));
    DIR.rows[i] = { ask, msg, busy: false };
  }
  DIR.refresh = () => {
    for (const i of [1, 2, 3, 4]) {
      const r = DIR.rows[i];
      if (r && !r.busy) r.msg.html(ARM.sign[i] === 1 || ARM.sign[i] === -1 ? 'set ✓' : 'not set yet');
    }
  };
  loadSigns();
}

function dirFail(row, text) { row.msg.html(text); row.busy = false; }

async function testJoint(i) {
  const row = DIR.rows[i];
  if (ARM.on) { row.msg.html('Stop following first'); return; }
  row.busy = true; row.ask.hide();
  try {
    if (!(await armPort())) return dirFail(row, "Can't find the arm's USB adapter");
    if (!ARM.locked) {
      row.msg.html('Locking every joint where it is…');
      const h = await api('hold'); if (h.error) return dirFail(row, h.error);
      ARM.locked = true;
    }
    row.msg.html('Moving to the middle…');
    let d = await api('move', { id: i, pos: 2048 });
    if (d.error || !d.reached) return dirFail(row, d.error || `stopped at ${d.pos}, not 2048: something is in the way?`);
    row.msg.html('Watch it move…');
    d = await api('move', { id: i, pos: 2200 });
    if (d.error || !d.reached) return dirFail(row, d.error || `stopped at ${d.pos}, not 2200: something is in the way?`);
    row.msg.html(''); row.ask.show();
  } catch (e) { dirFail(row, "Arm Doctor isn't answering"); }
}

async function answerJoint(i, sign) {
  const row = DIR.rows[i]; row.ask.hide();
  try {
    const d = await api('follow_settings', { sign: { [i]: sign } });
    if (d.error) return dirFail(row, d.error);
    ARM.sign = d.sign || ARM.sign; SERVO_SIGN['q' + i] = sign;
    row.msg.html('Back to the middle…');
    await api('move', { id: i, pos: 2048 });
  } catch (e) { return dirFail(row, "Arm Doctor isn't answering"); }
  row.busy = false; DIR.refresh();
}

// =====================================================================
//  the screen: the T-Display over USB (Web Serial)
// =====================================================================
async function autoConnect() {
  if (!('serial' in navigator)) { S.err = 'No Web Serial here: open this in Chrome'; return; }
  navigator.serial.addEventListener('disconnect', e => { if (e.target === S.port) { S.ok = false; S.writer = null; S.err = 'T-Display unplugged'; } });
  navigator.serial.addEventListener('connect', () => autoConnect());
  try {
    const ports = await navigator.serial.getPorts();
    const p = ports.find(p => p.getInfo().usbVendorId === 0x303a) || ports[0];
    if (p && !S.ok) await openPort(p);
  } catch (e) { S.err = e.message; }
}

async function connectScreen() {
  if (!('serial' in navigator)) { S.err = 'No Web Serial here: open this in Chrome'; return; }
  try {
    const p = await navigator.serial.requestPort({ filters: [{ usbVendorId: 0x303a }] });
    await openPort(p);
  } catch (e) { S.err = e.message.includes('No port selected') ? '' : e.message; }
}

async function openPort(p) {
  try { await p.open({ baudRate: 115200 }); }
  catch (e) { if (!String(e).includes('already open')) { S.err = 'Could not open the T-Display (Arduino Serial Monitor open? close it): ' + e.message; return; } }
  S.port = p; S.writer = p.writable.getWriter(); S.ok = true; S.err = '';
  readLoop(p);
}

async function readLoop(p) {
  const reader = p.readable.getReader(), dec = new TextDecoder();
  let buf = '';
  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buf += dec.decode(value, { stream: true });
      let i;
      while ((i = buf.indexOf('\n')) >= 0) {
        const line = buf.slice(0, i).trim(); buf = buf.slice(i + 1);
        if (line === 'btn A') keyAct('m');
        else if (line === 'btn B') keyAct('w');
      }
    }
  } catch (e) { /* unplugged */ } finally { reader.releaseLock(); }
}

function send(line) {
  if (!S.writer || S.busy) return;
  S.busy = true;
  S.writer.write(new TextEncoder().encode(line))
    .then(() => { S.busy = false; })
    .catch(() => { S.busy = false; S.ok = false; S.writer = null; S.err = 'Lost the T-Display'; });
}

// =====================================================================
//  keys
// =====================================================================
function keyPressed() {
  if (key === ' ' && SERVER) { torqueOff(); return false; }   // space: Torque OFF (and no page scroll)
  keyAct(key.toLowerCase());
}

function keyAct(k) {
  const now = clock();
  if (k === 'm') { M.mirror = !M.mirror; settings.mirror = M.mirror; saveSettings(); }
  if (k === 'w') fakeUntil = now + 1.9;
  if (k === 's') { M.sitSince = now - SIT_LIMIT; M.lastSeen = now; if (M.mood === 'sleepy' || M.mood === 'asleep') setMood(M, 'awake', now); }
  if (k === 'z') skew += 30;                                     // time jumps ahead for everything at once
  if (k === '1' || k === '2') { SIGN.fake = k === '1' ? 'thumbs up' : 'middle finger'; SIGN.fakeUntil = now + 1.5; }
  if (k === 'c' && reading && reading.fx >= 0) {
    const fx = M.mirror ? 1000 - reading.fx : reading.fx;
    A.cal = bearing(A, fx, reading.fy); settings.calibration = A.cal; saveSettings();
  }
}

function saveSettings() { try { localStorage.setItem('deskArmBrain', JSON.stringify(settings)); } catch (e) { } }

// =====================================================================
//  the window
// =====================================================================
function drawAll(now) {
  background(...BG);
  image(video, 10, 10, 640, 480);
  const r = reading;
  if (r.moved) {
    noFill(); stroke(255, 200, 90, 160); strokeWeight(1);
    for (let i = 0; i < 300; i++) if (r.moved[i]) rect(10 + (i % 20) * 32, 10 + Math.floor(i / 20) * 32, 32, 32);
  }
  if (r.fx >= 0) {
    const x = 10 + r.fx / 1000 * 640, y = 10 + r.fy / 1000 * 480, w = r.fw / 1000 * 640;
    noFill(); stroke(60, 210, 60); strokeWeight(3);
    const top = Math.max(0, y - w * 0.62);
    rect(Math.max(0, x - w / 2), top, w, y + w * 0.62 - top, 6);
    line(x - 8, y, x + 8, y); line(x, y - 8, x, y + 8);
  }
  for (const h of hands) {                                       // your hands: the bones, and which sign they make
    const p = h.keypoints.map(q => [10 + constrain(q.x / video.width * 640, 0, 640), 10 + constrain(q.y / video.height * 480, 0, 480)]);
    const lit = handSign(h).sign;
    stroke(lit ? color(...RED) : color(90, 170, 255)); strokeWeight(lit ? 4 : 2);
    for (const [a, b] of handLinks) line(...p[a], ...p[b]);
    if (lit) { noStroke(); fill(...RED); textSize(20); textStyle(BOLD); text(lit, p[0][0] - 40, Math.min(p[0][1] + 30, 484)); textStyle(NORMAL); }
  }
  drawSide(670, 10, 500, 330);
  drawTop(670, 350, 500, 280, r);
  const sv = servoNumbers(A);
  noStroke(); fill(INK); textSize(17); textStyle(BOLD);
  const handTxt = r.sign || (SIGN.code ? 'no sign  ' + SIGN.code : 'none');
  text(`mood: ${M.mood}     face: ${r.fx >= 0 ? 'yes' : 'no'}     hand: ${handTxt}     motion: ${r.m}`, 14, 520);
  textStyle(NORMAL); textSize(14);
  text(`arm (degrees)   base ${fmt(A.q.q1)}   shoulder ${fmt(A.q.q2)}   elbow ${fmt(A.q.q3)}   wrist ${fmt(A.q.q4)}`, 14, 546);
  if (SERVER) { textStyle(BOLD); fill(ARM.on ? color(31, 111, 63) : color(...RED)); }   // the arm line stands out here
  else fill(SOFT);
  text(armLine(sv), 14, 568);
  textStyle(NORMAL); fill(SOFT);
  text(S.ok ? 'T-Display: connected' + (M.mirror ? '     left/right flipped' : '') : 'T-Display: ' + (S.err || 'not connected: click "Connect T-Display" below'), 14, 590);
  text(SERVER ? 'keys:  c calibrate   m flip   w wave   1 thumbs up   2 middle finger   space TORQUE OFF'
              : 'keys:  c calibrate   m flip   w wave   s sat 45 min   z skip 30 s   1 thumbs up   2 middle finger', 14, 612);
}

const fmt = v => (v >= 0 ? '+' : '') + v.toFixed(0);

function drawSide(x0, y0, w, h) {
  noStroke(); fill(...PANEL); rect(x0, y0, w, h, 10);
  fill(SOFT); textSize(11); text('ARM FROM THE SIDE', x0 + 14, y0 + 22);
  const s = 0.66, ox = x0 + w / 2 + 20, oy = y0 + h - 34;
  stroke(200); strokeWeight(1); line(x0 + 10, oy, x0 + w - 10, oy);
  const a2 = radians(A.q.q2), a3 = a2 + radians(A.q.q3), a4 = a3 + radians(A.q.q4);
  const P = [[0, 0], J2_AT];
  P.push([P[1][0] + L1 * Math.sin(a2), P[1][1] + L1 * Math.cos(a2)]);
  P.push([P[2][0] + L2 * Math.sin(a3), P[2][1] + L2 * Math.cos(a3)]);
  const Q = P.map(p => [ox + p[0] * s, oy - p[1] * s]);
  noStroke(); fill(205); rect(ox - 40, oy - 24, 80, 24, 4);                       // base
  stroke(120); strokeWeight(6); line(ox, oy - 24, Q[1][0], Q[1][1]);
  for (let i = 1; i < 3; i++) { stroke(120); strokeWeight(18); line(...Q[i], ...Q[i + 1]); stroke(250); strokeWeight(14); line(...Q[i], ...Q[i + 1]); }
  noStroke(); fill(INK); for (let i = 1; i < 4; i++) circle(...Q[i], 13);
  // the head: 57 tall, 43 deep, on the end of the wrist, screen facing forward (right).
  // Worked out by hand rather than with translate/rotate: the p5 editor's text output crashes on shapes drawn that way.
  const T = (px, py) => [Q[3][0] + px * Math.cos(a4) - py * Math.sin(a4), Q[3][1] + px * Math.sin(a4) + py * Math.cos(a4)];
  stroke(120); strokeWeight(8); line(...T(0, 0), ...T(0, -L_HEAD * s));          // the wrist roll, up to the head
  const hy = -(L_HEAD + 28) * s, hw = 21.5 * s, hh = 28.5 * s;
  stroke(INK); strokeWeight(2); fill(252);
  beginShape(); for (const [px, py] of [[-hw, hy - hh], [hw, hy - hh], [hw, hy + hh], [-hw, hy + hh]]) vertex(...T(px, py)); endShape(CLOSE);
  stroke(...RED); strokeWeight(4); line(...T(21 * s, -(L_HEAD + 8) * s), ...T(21 * s, -(L_HEAD + 48) * s));
  noStroke(); fill(INK); textSize(14); text(M.mood, x0 + 14, y0 + h - 12);
}

function drawTop(x0, y0, w, h, r) {
  noStroke(); fill(...PANEL); rect(x0, y0, w, h, 10);
  fill(SOFT); textSize(11); text('FROM ABOVE', x0 + 14, y0 + 22);
  const cx = x0 + w / 2, cy = y0 + 72;
  fill(205); circle(cx, cy, 68);
  const a = radians(A.q.q1);                     // 0 = straight at you; + = the arm's left, which is your right
  const tip = [cx + Math.sin(a) * 110, cy + Math.cos(a) * 110];
  stroke(120); strokeWeight(10); line(cx, cy, ...tip);
  noStroke(); fill(...RED); circle(...tip, 18);
  fill(SOFT); textSize(12); textAlign(CENTER); text('you and the laptop', cx, y0 + h - 12); textAlign(LEFT);
  if (r.fx >= 0) {
    const fx = M.mirror ? 1000 - r.fx : r.fx;
    const pa = radians(bearing(A, fx, r.fy)[0] - A.cal[0]);
    const pp = [cx + Math.sin(pa) * 170, cy + Math.cos(pa) * 170];
    fill(60, 170, 60); circle(...pp, 24); textSize(13); text('you', pp[0] + 16, pp[1] + 5);
  }
}
