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
const HEAD_NAME = 'BunnyHead';                          // the head (XIAO + screen + ears) over Bluetooth
const NUS = '6e400001-b5a3-f393-e0a9-e50e24dcca9e';     // Nordic UART service: lines in on RX, answers out on TX
const NUS_RX = '6e400002-b5a3-f393-e0a9-e50e24dcca9e', NUS_TX = '6e400003-b5a3-f393-e0a9-e50e24dcca9e';
const HEAD_HZ = 15;           // lines a second to the head
const EYE_RANGE = 20;         // head eyes: degrees off-centre for a full look sideways

// hand signs
const SIGN_HOLD = 0.3;        // seconds a sign has to be held before it counts
const HAPPY_SIGN_FOR = 2.5, ANGRY_SIGN_FOR = 3;   // how long the mood lasts after you drop your hand
const STRAIGHT = 1.2, FOLDED = 1.0;   // fingertip-to-wrist vs knuckle-to-wrist: about 1.35 for a straight finger, 0.6 folded

// body poses ("React to poses", modes 1-3). Distances are in shoulder-widths, measured from the middle of your shoulders,
// so they work whether you sit closer or farther. [enter, stay]: a pose is easier to stay in than to get into.
const POSE_HOLD = 0.4;           // seconds a pose has to be held before the arm reacts
const POSE_LET_GO = 1.0;         // seconds without it before the arm lets go (also when you leave the picture)
const POSE_PAUSE = 1.0;          // seconds after a reaction ends before a new one may start
const POSE_CONF = 0.3;           // a body point counts above this confidence (0..1)
const POSE_UP = [0.10, -0.15];   // a wrist is "up" this far above your nose...
const POSE_ELBOW_UP = [0.20, 0.05];   // ...or, when the wrist is out of the picture, its elbow this far above its shoulder
const POSE_FACE = [0.55, 0.75];  // hands over face: each wrist (or hand) at most this far from your nose
const POSE_CROSS = [0.05, -0.05];     // arms crossed: each wrist this far past your middle, on the other arm's side
const POSE_SLOW_FPS = 20;        // three trackers under this many frames a second for 5 s: hand tracking pauses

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
const STAGES = ['', 'base only', '+ head tilt', '+ mood poses', 'follow my hand (IK)', 'drag the arm'];   // how much of the arm follows (start with 1)

// Moves 4, inverse kinematics: the arm's head follows your hand (up/down, left/right, and front/back from how big
// your hand looks). Wrist point = r mm out from the base axis, z mm up from the desk.
const IK_W0_DEFAULT = [109, 264];   // mm: the middle of the box: shoulder -3 deg, elbow 68 deg, forearm 65 deg from vertical
                                    //    (Moves 5 can set another one: IK.w0, saved in the browser)
const IK_BOX = 30;            // mm each way: down, front and back (start small)
const IK_BOX_UP = 20;         // mm up: less, because the arm is nearly stretched up there (shoulder 112 up, links 110 + 100)
const IK_YAW = 20;            // deg each way, left/right
const IK_NEAR = 1.5;          // your hand looking this much bigger than when first seen = all the way toward you
const IK_UP = 2.5;            // how fast up/down fills the box: from the middle of the picture to 40% up = top of the box
const IK_GAINS = [1, 1.5, 2, 2.5, 3];   // Hand follow x: scales how far the arm moves for the same hand movement (and the box)
const IK = { gain: 1, size0: 0, seen: -9, lock: null, lockHand: null,   // lock: the followed hand's centre (0..1) when there are two
            r: IK_W0_DEFAULT[0], z: IK_W0_DEFAULT[1], yaw: 0, w0: [...IK_W0_DEFAULT] };
const MAN = { r: IK_W0_DEFAULT[0], z: IK_W0_DEFAULT[1], yaw: 0, drag: '' };   // Moves 5: where you dragged the arm
const SIDE = { x0: 670, y0: 10, w: 500, h: 330 }, TOP = { x0: 670, y0: 350, w: 500, h: 280 };   // the two arm views

// hand-sign moves (on top of following)
const HAPPY_MOVE = 1.2;       // s: the base wiggles about +-10 deg twice while the head nods (Arm Doctor speeds the
                              //    base and wrist up just for this, then back to the safe speed)
const ANGRY_SHAKE = 1.2;      // s: the head snaps back and the base shakes "no" twice (sped up like the happy dance),
                              //    then the arm sulks: turned away, head down, while the angry mood lasts

// the real arm, when this page is served by Arm Doctor
const SERVER = location.port === '8765';
const ARM_HZ = 20;

const INK = 20, SOFT = 140, RED = [215, 38, 30], BG = [236, 235, 230], PANEL = [246, 245, 241];

let video, faceMesh, faces = [], small, prevCells = null;
let handPose, hands = [], handLinks = [];
const SIGN = { cand: '', since: 0, code: '', fake: '', fakeUntil: 0 };
const POSE = { model: null, loading: false, ready: false, running: false, err: '', bodies: [], bodyT: -9, links: [],
               raw: { pose: '' }, cand: '', since: 0, active: '', seenT: -9, endT: -9, fake: '', fakeUntil: 0,
               fps: 60, slowSince: -1, handsPaused: false, reachQ1: 0, reach0: 0, ui: {} };
let face = null, faceT = -9;          // your face, smoothed: {x, y, w} in video pixels
let reading = null;
let skew = 0, fakeUntil = 0, t0 = 0, lastNow = null;
let settings = {};
const M = newMoods();
const A = newArm();
const S = { port: null, writer: null, busy: false, ok: false, err: '', lastSend: 0 };
const HEAD = { dev: null, rx: null, on: false, want: false, opening: false, busy: false, err: '', last: 0, pingT: 0, retryT: 0,
               queue: [], pauseUntil: 0, reply: '', replyT: -9, buf: '', seenT: -9, gaze: [0, 0], flipX: false, flipY: false, ui: {} };
const ARM = { port: '', on: false, busy: false, reply: null, err: '', lastSend: 0, sign: {}, locked: false, startedAt: 0,
              front: 3091, limits: {}, idle: null, idleT: 0, polling: false };   // idle: servo readings while not following

function preload() {
  faceMesh = ml5.faceMesh({ maxFaces: 1, refineLandmarks: false, flipped: true });
  handPose = ml5.handPose({ maxHands: 2, flipped: true });
}

function setup() {
  const cnv = createCanvas(1180, SERVER ? 662 : 640);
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
  A.stage = [1, 2, 3, 4, 5].includes(settings.stage) ? settings.stage : 1;
  if (Array.isArray(settings.ikW0) && settings.ikW0.length === 2) IK.w0 = settings.ikW0.map(Number);
  if (IK_GAINS.includes(settings.ikGain)) IK.gain = settings.ikGain;
  Object.assign(MAN, { r: IK.w0[0], z: IK.w0[1] });
  A.face = typeof settings.faceOffset === 'number' ? settings.faceOffset : 0;   // fine-tuning around "facing you"
  if (SERVER) armControls();
  const bar = SERVER ? DIR.tools : createDiv('').class('bar');           // on the Follow page these sit in "Setup and testing"
  const b1 = createButton('Connect T-Display'); b1.parent(bar); b1.mousePressed(connectScreen);
  const b2 = createButton('Calibrate camera (c)'); b2.parent(bar); b2.mousePressed(() => keyAct('c'));
  const b3 = createButton('Pretend wave (w)'); b3.parent(bar); b3.mousePressed(() => keyAct('w'));
  t0 = millis() / 1000;
  autoConnect();
  HEAD.flipX = !!settings.headFlipX; HEAD.flipY = !!settings.headFlipY;
  DEMO.speed = settings.demoSpeed === 1 ? 1 : 0.5;                       // ½× until you pick 1×
  headAuto();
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
  if (A.stage === 4) handTarget(now);
  if (SERVER && !ARM.on && now - ARM.idleT > 0.5) { ARM.idleT = now; pollIdle(); }   // the real arm, while not following
  if (SERVER) { poseTick(now); demoTick(dt); demoUi(now); poseUi(now); }
  armUpdate(A, reading, M, now, dt);
  if (SERVER && ARM.on && now - ARM.lastSend >= 1 / ARM_HZ) { ARM.lastSend = now; armSend(); }
  headTick(now);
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
//  body poses: one hand up, hands over face, arms crossed, both hands up (ml5 bodyPose, only while "React to poses" is on)
// =====================================================================
const POSE_NAMES = { reach: 'one hand up', hide: 'hands over face', mantis: 'arms crossed', stretch: 'both hands up' };

function poseWanted() { return SERVER && !!settings.poseReact && A.stage >= 1 && A.stage <= 3; }

function poseTrack(now) {              // body tracking runs only while it's wanted; hand tracking pauses if three trackers are too slow
  const want = poseWanted();
  if (want && !POSE.model && !POSE.loading) {
    POSE.loading = true;
    try {
      POSE.model = ml5.bodyPose('MoveNet', { modelType: 'SINGLEPOSE_LIGHTNING', flipped: true }, () => {
        POSE.loading = false; POSE.ready = true;
        try { POSE.links = POSE.model.getConnections(); } catch (e) { POSE.links = []; }
      });
      if (POSE.model && POSE.model.ready && POSE.model.ready.catch) POSE.model.ready.catch(e => { POSE.loading = false; POSE.err = 'body tracking failed to load: ' + e; });
    } catch (e) { POSE.loading = false; POSE.err = 'body tracking failed to load: ' + e; }
  }
  if (want && POSE.ready && !POSE.running) { POSE.model.detectStart(video, r => { POSE.bodies = r; POSE.bodyT = clock(); }); POSE.running = true; }
  if (!want && POSE.running) { POSE.model.detectStop(); POSE.running = false; POSE.bodies = []; }
  POSE.fps = POSE.fps * 0.95 + frameRate() * 0.05;
  if (POSE.running && POSE.fps < POSE_SLOW_FPS) {
    if (POSE.slowSince < 0) POSE.slowSince = now;
    else if (now - POSE.slowSince > 5 && !POSE.handsPaused) { handPose.detectStop(); hands = []; POSE.handsPaused = true; }
  } else POSE.slowSince = -1;
  if (!want && POSE.handsPaused) { handPose.detectStart(video, r => { hands = r; }); POSE.handsPaused = false; }
}

function bodyPoint(b, name) { const p = b && b[name]; return p && p.confidence >= POSE_CONF ? p : null; }

function poseRead(now) {               // which pose you're in right now ('' = none), and the numbers behind it
  const b = POSE.running && now - POSE.bodyT < 1 && POSE.bodies.length ? POSE.bodies[0] : null;
  const ls = bodyPoint(b, 'left_shoulder'), rs = bodyPoint(b, 'right_shoulder');
  if (!ls || !rs) return { pose: '', seen: !!b, why: b ? 'shoulders not clear' : 'no body' };
  const sw = Math.hypot(ls.x - rs.x, ls.y - rs.y);
  if (sw < 20) return { pose: '', seen: true, why: 'too far away' };
  const cx = (ls.x + rs.x) / 2, cy = (ls.y + rs.y) / 2;
  const U = p => ({ x: (p.x - cx) / sw, y: (p.y - cy) / sw });             // shoulder-widths from the middle of the shoulders, + = down
  const nose = bodyPoint(b, 'nose');
  const head = nose ? U(nose) : { x: 0, y: -0.6 };                         // hands over your face can hide the nose: estimate it
  const side = (s, sh) => {
    const el = bodyPoint(b, s + '_elbow'), wr = bodyPoint(b, s + '_wrist');
    return { sh: U(sh), el: el && U(el), wr: wr && U(wr), at: wr || el };   // at: where the hand is, in video pixels
  };
  const L = side('left', ls), R = side('right', rs);
  const k = name => (name === POSE.active || name === POSE.cand ? 1 : 0);   // 1: the looser "stay" limits
  const up = (S, i) => S.wr ? head.y - S.wr.y > POSE_UP[i] : !!S.el && S.sh.y - S.el.y > POSE_ELBOW_UP[i];
  const low = S => !up(S, 1) && (!S.wr || S.wr.y > -0.1);
  const near = (p, i) => !!p && Math.hypot(p.x - head.x, p.y - head.y) < POSE_FACE[i];
  const handsAtFace = i => hands.filter(h => {                           // the hand tracker as a second opinion: two hands at your face
    const n = h.keypoints.length; let x = 0, y = 0;
    for (const p of h.keypoints) { x += p.x; y += p.y; }
    return Math.hypot((x / n - cx) / sw - head.x, (y / n - cy) / sw - head.y) < POSE_FACE[i] + 0.15;
  }).length >= 2;
  const crossed = (S, i) => !!S.wr && S.wr.x * Math.sign(S.sh.x) < -POSE_CROSS[i] && S.wr.y > (i ? 0 : 0.15) && S.wr.y < 2.2
                            && (i || !S.el || Math.abs(S.el.x) > Math.abs(S.wr.x));
  const out = { seen: true, sw, head, L, R, face: faces.length > 0 };
  let pose = '';
  if ((near(L.wr, k('hide')) && near(R.wr, k('hide'))) || handsAtFace(k('hide'))) pose = 'hide';
  else if (up(L, k('stretch')) && up(R, k('stretch'))) pose = 'stretch';
  else if (up(L, k('reach')) && low(R)) { pose = 'reach'; out.hand = L.at; }
  else if (up(R, k('reach')) && low(L)) { pose = 'reach'; out.hand = R.at; }
  else if (crossed(L, k('mantis')) && crossed(R, k('mantis'))) pose = 'mantis';
  out.pose = pose;
  return out;
}

function poseReachQ1(hand) {           // the base angle that points toward your raised hand: at least 30° from facing you
  const base = A.track[0];
  if (!hand) return constrain(base + 30, -J1_RANGE, J1_RANGE);
  const fx = hand.x / video.width * 1000, fy = hand.y / video.height * 1000;
  const [ah] = bearing(A, M.mirror ? 1000 - fx : fx, fy);
  const at = (ah - A.cal[0]) * FOLLOW, dir = Math.sign(at - base) || 1;
  return constrain(base + dir * Math.max(30, Math.abs(at - base)), -J1_RANGE, J1_RANGE);
}

function poseTick(now) {               // a pose held 0.4 s starts a reaction; 1 s without it lets go
  poseTrack(now);
  if (!poseWanted()) { if (POSE.active) poseLetGo('React to poses is off here'); POSE.cand = ''; POSE.raw = { pose: '' }; return; }
  let r;
  if (now < POSE.fakeUntil) {          // a pretend pose (keys 6-9)
    const f = face ? { x: face.x, y: face.y } : { x: video.width / 2, y: video.height / 3 };
    r = { pose: POSE.fake, seen: true, fake: true, hand: POSE.fake === 'reach' ? { x: f.x + 0.15 * video.width, y: f.y - 0.1 * video.height } : null };
  } else r = poseRead(now);
  POSE.raw = r;
  if (r.pose !== POSE.cand) { POSE.cand = r.pose; POSE.since = now; }
  if (POSE.active) {
    if (r.pose === POSE.active) {
      POSE.seenT = now;
      if (r.pose === 'reach' && r.hand) POSE.reachQ1 += (poseReachQ1(r.hand) - POSE.reachQ1) * 0.15;   // follows your hand, smoothly
    } else if (r.pose && now - POSE.since >= POSE_HOLD) poseStart(r.pose, r, now);          // straight into another pose
    else if (now - POSE.seenT > POSE_LET_GO) poseLetGo('pose dropped');
  } else if (r.pose && now - POSE.since >= POSE_HOLD && now - POSE.endT >= POSE_PAUSE) poseStart(r.pose, r, now);
}

function poseCanMove() {               // why the arm can't react right now ('' = it can)
  if (!ARM.on) return 'watch only: press "Start following" to make the arm react';
  if (!ARM.reply || ARM.reply.msg !== 'Following') return 'the arm is still getting ready';
  if (![2, 3, 4].every(signed)) return 'the arm needs the direction check for J2–J4 to react';
  if (DEMO.phase === 'exit') return 'the arm is leaving the fold first';
  if (DEMO.phase && DEMO.phase !== 'react' && DEMO.phase !== 'unreact') return 'not during the demo or a pose check';
  return '';
}

function poseStart(name, r, now) {
  POSE.active = name; POSE.seenT = now;
  const why = poseCanMove();
  demoLog(`pose: ${POSE_NAMES[name]}${r.fake ? ' (pretend)' : ''}${why ? ' (' + why + ')' : ''}`);
  if (!why) reactStart(name, r);
}

function poseLetGo(why) {
  const was = POSE.active;
  POSE.active = ''; POSE.endT = clock();
  if (DEMO.phase === 'react') reactEnd(`${POSE_NAMES[was]}: ${why}`);
}

function poseStatus(now) {             // the line under the video
  if (!poseWanted()) return '';
  if (POSE.err) return 'pose: ' + POSE.err;
  if (!POSE.ready && now >= POSE.fakeUntil) return 'pose: loading body tracking…';
  const r = POSE.raw, paused = POSE.handsPaused ? '   (hand tracking paused to keep up)' : '';
  if (POSE.active) {
    const why = DEMO.phase === 'react' ? '' : poseCanMove();
    return `pose: ${POSE_NAMES[POSE.active]}${why ? '   (' + why + ')' : ' → ' + REACT_DOING[POSE.active]}${paused}`;
  }
  if (r.pose) return `pose: ${POSE_NAMES[r.pose]}   (${Math.max(0, POSE_HOLD - (now - POSE.since)).toFixed(1)} s more)${paused}`;
  return `pose: none${r.seen === false ? '   (no body in view)' : r.why ? '   (' + r.why + ')' : ''}${paused}`;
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
  // stage 4: the head follows your hand (inverse kinematics), upright
  const pose = A.stage === 3 ? (M.mood === 'asleep' ? NAP : BUNNY) : UPRIGHT, since = now - M.since;
  const tilt = (A.stage === 2 || A.stage === 3) && M.mood !== 'asleep' ? A.track[1] : 0;
  let g = { q1: A.track[0] + A.face, q2: pose.q2, q3: pose.q3, q4: pose.q4 - tilt };
  if (A.stage === 4) { const [sr, sz] = safeToward(IK.w0, [IK.r, IK.z]); const k = solveIK(sr, sz); g = { q1: IK.yaw + A.face, q2: k.q2, q3: k.q3, q4: -(k.q2 + k.q3) }; }   // A.face: "Where it faces"
  if (A.stage >= 2 && M.mood === 'surprised' && since < 0.8) g.q4 -= 6;                 // head pops up
  if (A.stage >= 2 && M.mood === 'sleepy') g.q4 += 10;                                  // drooping
  if (A.stage !== 3 && M.mood === 'asleep') g.q4 += 15;                                 // a small bow (stage 3 naps)
  A.dancing = (M.mood === 'happy' && since < HAPPY_MOVE) || (M.mood === 'angry' && since < ANGRY_SHAKE);
  if (A.dancing) {                                            // happy move (thumbs up, or a wave)
    g.q1 += 10 * tri(since / 0.6);                            // side to side twice, about 67 deg/s
    g.q4 += 6 * (0.5 - 0.5 * Math.cos(TWO_PI * since / 0.4)); // three quick nods
  }
  if (M.mood === 'angry') {                                   // angry move (middle finger, or sitting too long)
    if (since < ANGRY_SHAKE) { g.q4 -= 20; g.q1 += 10 * tri(since / 0.6); }     // head snaps back, shakes "no" twice
    else { g.q4 += 10; g.q1 += (A.stage === 4 ? IK.yaw : A.track[0]) >= 0 ? -25 : 25; }   // then sulks: turned away, head down
  }
  if (A.stage === 5) { const k = solveIK(MAN.r, MAN.z); g = { q1: MAN.yaw, q2: k.q2, q3: k.q3, q4: -(k.q2 + k.q3) }; A.dancing = false; }
  const dm = demoGoal();                                      // the demo or a pose check has the arm: moods, signs and your face don't move it
  if (dm) { g = dm.g; A.dancing = dm.fast; }
  g.q1 = constrain(g.q1, -J1_RANGE - 5, J1_RANGE + 5);
  const pace = dm ? demoPace() : 1;                           // the demo's ½ speed slows the limits too
  for (const [k, spd] of [['q1', SPEED_J1], ['q4', SPEED_J4], ['q2', SPEED_POSE], ['q3', SPEED_POSE]]) {
    const step = spd * dt * pace * (A.dancing && (k === 'q1' || k === 'q4') ? 2.5 : 1);   // the dance (and the demo's wave and snaps) may go faster
    A.q[k] += constrain(g[k] - A.q[k], -step, step);
  }
}

function armLine(sv) {                                        // the status line about the real arm
  if (!SERVER) return `servos 1-4 would get   ${sv.q1}   ${sv.q2}   ${sv.q3}   ${sv.q4}     (arm not connected: dry run)`;
  const d = ARM.reply, nums = o => [1, 2, 3, 4].map(i => (o && o[i] != null ? o[i] : '–')).join('  ');
  if (clock() - DEMO.noteT < 8) return 'arm: ' + DEMO.note;    // why the demo or a pose check didn't start
  if (ARM.on && d) {
    const hot = Object.values(d.temp || {}), t = hot.length ? `   ${Math.max(...hot)} °C` : '';
    const ref = d.refused ? `   (${d.refused} jumps refused)` : '';
    const msg = d.msg || 'starting…';
    if (DEMO.phase) return `arm: ${msg === 'Following' ? demoLabel() : msg + '   ' + demoLabel()}   sent ${nums(d.sent)}   now ${nums(d.pos)}${t}${ref}`;
    const held = A.stage >= 3 && !(signed(2) && signed(3)) ? '   (shoulder + elbow stay upright until the direction check)' : '';
    const ik = A.stage === 4 ? `   hand target: ${Math.round(IK.r)} mm out, ${Math.round(IK.z)} mm up, ${IK.yaw.toFixed(0)}°  (×${IK.gain})`
             : A.stage === 5 ? `   dragged to: ${Math.round(MAN.r)} mm out, ${Math.round(MAN.z)} mm up, base ${MAN.yaw.toFixed(0)}°` : '';
    return `arm: ${msg}   sent ${nums(d.sent)}   now ${nums(d.pos)}${t}${ref}${held}${ik}`;
  }
  if (ARM.on) return 'arm: starting…';
  if (ARM.err) return 'arm: ' + ARM.err;
  return `arm: not following. Press "Start following"   [mode ${A.stage}: ${STAGES[A.stage]}]`;
}

function solveIK(r, z) {          // wrist point (mm out, mm up) -> shoulder q2 and elbow q3 (deg), elbow bent toward the front
  const dx = r - J2_AT[0], dz = z - J2_AT[1];
  const D = constrain(Math.hypot(dx, dz), Math.abs(L1 - L2) + 20, L1 + L2 - 15);   // never fully stretched or folded
  const q3 = Math.acos(constrain((D * D - L1 * L1 - L2 * L2) / (2 * L1 * L2), -1, 1));
  const q2 = Math.atan2(dx, dz) - Math.acos(constrain((L1 * L1 + D * D - L2 * L2) / (2 * L1 * D), -1, 1));
  return { q2: q2 * 180 / Math.PI, q3: q3 * 180 / Math.PI };
}

function jointsSafe(k) {          // IK angles -> inside every servo's safe range, elbow and wrist well above the desk
  const q = { 2: k.q2, 3: k.q3, 4: -(k.q2 + k.q3) }, rad = Math.PI / 180;
  const ez = J2_AT[1] + L1 * Math.cos(k.q2 * rad), wz = ez + L2 * Math.cos((k.q2 + k.q3) * rad);
  if (ez < 170 || wz < 190 || k.q3 > 125) return false;      // elbow folded at most 125 deg, wrist at least 19 cm up
  for (const i of [2, 3, 4]) {
    const p = 2048 + (signed(i) ? ARM.sign[i] : 1) * q[i] * 4096 / 360, L = ARM.limits[i];
    if (L && (p < L[0] + 80 || p > L[1] - 80)) return false;  // and 80 steps (7 deg) inside every safe range
  }
  return true;
}

function ikSafe(r, z) {           // a wrist point you may drag to: in reach (not fully stretched) and jointsSafe
  return Math.hypot(r - J2_AT[0], z - J2_AT[1]) <= L1 + L2 - 15 && jointsSafe(solveIK(r, z));
}

function safeToward(from, to) {  // the farthest safe point on the way from 'from' (safe) to 'to'
  if (ikSafe(to[0], to[1])) return to;
  if (!ikSafe(from[0], from[1])) return from;
  let lo = 0, hi = 1;
  for (let i = 0; i < 12; i++) { const t = (lo + hi) / 2; if (ikSafe(from[0] + (to[0] - from[0]) * t, from[1] + (to[1] - from[1]) * t)) lo = t; else hi = t; }
  return [from[0] + (to[0] - from[0]) * lo, from[1] + (to[1] - from[1]) * lo];
}

function boxSafe(w0) {            // the whole Moves 4 box around w0 stays safe
  for (const dr of [-IK_BOX, 0, IK_BOX]) for (const dz of [-IK_BOX, 0, IK_BOX_UP]) if (!jointsSafe(solveIK(w0[0] + dr, w0[1] + dz))) return false;
  return true;
}

function realQ() {                // the arm's real joint angles (deg), from the servos' own readings
  const pos = ARM.on && ARM.reply ? ARM.reply.pos : ARM.idle;
  if (!pos) return null;
  const zero = { 1: ARM.front, 2: 2048, 3: 2048, 4: 2048 }, q = {};
  for (const i of [1, 2, 3, 4]) { if (pos[i] == null) return null; q['q' + i] = (pos[i] - zero[i]) / (4096 / 360) * (signed(i) ? ARM.sign[i] : 1); }
  return q;
}

async function pollIdle() {       // read the servos (no movement) while not following
  if (ARM.polling) return;
  ARM.polling = true;
  try {
    if (await armPort()) {
      const d = await api('status');
      if (d.rows) { const p = {}; for (const [k, v] of Object.entries(d.rows)) if (v) p[k] = v.pos; ARM.idle = p; }
    }
  } catch (e) { }
  ARM.polling = false;
}

// Moves 5: drag the blue dot in the side view (up / down, toward you / away) or in the top view (turn the base)
const inBox = (b, x, y) => x >= b.x0 && x <= b.x0 + b.w && y >= b.y0 && y <= b.y0 + b.h;
function mousePressed() {
  if (!SERVER || A.stage !== 5) return;
  if (inBox(SIDE, mouseX, mouseY)) MAN.drag = 'side'; else if (inBox(TOP, mouseX, mouseY)) MAN.drag = 'top'; else return;
  manualDrag(); return false;
}
function mouseDragged() { if (MAN.drag) { manualDrag(); return false; } }
function mouseReleased() { MAN.drag = ''; }
function manualDrag() {
  if (MAN.drag === 'side') {
    const s = 0.66, ox = SIDE.x0 + SIDE.w / 2 + 20, oy = SIDE.y0 + SIDE.h - 34;
    const r = constrain((mouseX - ox) / s, 20, 175), z = constrain((oy - mouseY) / s, 190, 320);
    if (ikSafe(r, z)) { MAN.r = r; MAN.z = z; }                // outside the safe area the dot stays at its last safe spot
  } else if (MAN.drag === 'top') {
    const cx = TOP.x0 + TOP.w / 2, cy = TOP.y0 + 72;
    MAN.yaw = constrain(Math.atan2(mouseX - cx, mouseY - cy) * 180 / Math.PI, -60, 60);
  }
}

function useAsDefault(msg) {     // Moves 5's pose becomes the middle of Moves 4's box
  const w0 = [Math.round(MAN.r), Math.round(MAN.z)];
  if (!boxSafe(w0)) { msg.html('Not saved: the mode 4 box around this pose would leave the safe range. Try a pose nearer the middle.'); return; }
  IK.w0 = w0; settings.ikW0 = w0; saveSettings();
  msg.html(`Mode 4 starting pose set: ${w0[0]} mm out, ${w0[1]} mm up.`);
}

function handBox(h) {             // a hand's centre (0..1 of the picture) and size (px)
  const xs = h.keypoints.map(p => p.x), ys = h.keypoints.map(p => p.y);
  return { cx: (Math.min(...xs) + Math.max(...xs)) / 2 / video.width, cy: (Math.min(...ys) + Math.max(...ys)) / 2 / video.height,
           size: Math.hypot(Math.max(...xs) - Math.min(...xs), Math.max(...ys) - Math.min(...ys)) };
}

function pickHand(now) {          // two hands in view: keep following the same one
  const all = hands.filter(h => h.keypoints && h.keypoints.length === 21).map(h => ({ h, ...handBox(h) }));
  if (!all.length) return null;
  let pick = null;
  if (IK.lock && now - IK.seen < 0.5) {                     // the hand nearest where the followed one just was
    pick = all.reduce((a, b) => Math.hypot(a.cx - IK.lock[0], a.cy - IK.lock[1]) <= Math.hypot(b.cx - IK.lock[0], b.cy - IK.lock[1]) ? a : b);
    if (Math.hypot(pick.cx - IK.lock[0], pick.cy - IK.lock[1]) > 0.25) pick = null;   // jumped too far: not the same hand
  }
  if (!pick) {                                              // first sight, or lost it: the biggest (closest) hand
    if (IK.lock && now - IK.seen < 0.5) return null;        // the followed hand blinked out: wait for it a moment
    pick = all.reduce((a, b) => (a.size >= b.size ? a : b));
    IK.size0 = 0;                                           // a new hand: its distance now is the middle
  }
  IK.lock = [pick.cx, pick.cy];
  return pick;
}

function handTarget(now) {        // your hand -> where the arm's head should go (inside the small box)
  const ph = pickHand(now);
  IK.lockHand = ph ? ph.h : null;
  let want = null;
  if (ph) {
    const { cx, cy, size } = ph;
    if (!IK.size0 || now - IK.seen > 3) IK.size0 = size;     // first sight (or back after a while): this is the middle distance
    IK.seen = now;
    const fx = M.mirror ? 1000 - cx * 1000 : cx * 1000;
    const G = IK.gain, maxYaw = Math.min(IK_YAW * G, 60);
    const yaw = constrain((bearing(A, fx, cy * 1000)[0] - A.cal[0]) * G, -maxYaw, maxYaw);   // same way as the face follow
    const up = constrain((0.5 - cy) * IK_UP, -1, 1);                               // high in the picture = up
    const near = constrain(Math.log(size / IK.size0) / Math.log(IK_NEAR), -1, 1);   // bigger = closer = reach toward you
    want = { yaw, r: IK.w0[0] + near * IK_BOX * G, z: IK.w0[1] + up * (up > 0 ? IK_BOX_UP : IK_BOX) * G };
  } else if (now - IK.seen > 1) want = { yaw: 0, r: IK.w0[0], z: IK.w0[1] };      // no hand for 1 s: back to the middle
  if (!want) return;
  const k = 0.2;                                                                     // smooth out the jitter
  IK.yaw += (want.yaw - IK.yaw) * k; IK.r += (want.r - IK.r) * k; IK.z += (want.z - IK.z) * k;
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

async function loadPoses() {            // poses taught in Arm Doctor's Poses tab replace the built-in ones here too (Fold, Bunny…)
  try {
    const d = await api('poses'), P = d.poses || {};
    for (const [name, target] of [['upright', UPRIGHT], ['bunny', BUNNY], ['nap', NAP]])
      if (P[name] && P[name].q) Object.assign(target, P[name].q);
    for (const name of Object.keys(DEMO_POSES)) if (P[name] && P[name].q) Object.assign(DEMO_POSES[name], P[name].q);
  } catch (e) { }
}

async function loadSigns() {
  try {
    const d = await api('follow_settings');
    ARM.sign = d.sign || {};
    ARM.front = d.front || 3091; ARM.limits = d.limits || {};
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

async function stopFollow() {          // Stop: from the fold (demo or pose check), out through Bunny first; then Arm Doctor glides it upright
  if (DEMO.phase && DEMO.phase !== 'wait' && foldish(A.q)) { demoExit(stopFollowNow, 'Stop button'); return; }
  if (DEMO.phase) demoEnd('Stop button');
  return stopFollowNow();
}

async function stopFollowNow() {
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
  if (DEMO.phase) demoEnd('Torque OFF');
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
  api('follow_frame', { q, mood: M.mood, fast: !!A.dancing })
    .then(d => {
      ARM.reply = d;
      if (!d.following && clock() - ARM.startedAt > 1.5) { ARM.on = false; ARM.err = d.error || d.msg || 'Stopped'; }
    })
    .catch(() => { ARM.err = "Arm Doctor isn't answering"; })
    .finally(() => { ARM.busy = false; });
}

// =====================================================================
//  the demo: Noam's showcase from the 3D model (hardware/viewer/vb11.html), played on the real arm and head.
//  Arm Doctor still does every move, with the same rules as following; the page only changes where it asks the arm to go.
// =====================================================================
const DEMO_POSES = {                                   // his poses, without J5 (the head roll stays straight)
  upright: { q1: 0, q2: 0, q3: 0, q4: 0 },
  bunny:   { q1: 0, q2: -80, q3: 105, q4: -26 },
  fold:    { q1: 0, q2: -45, q3: 138, q4: 0 },         // his Fold with the elbow 2° more open (99 steps inside J3's limit instead of 76) and the
                                                       // wrist straight (0°) instead of bent down 60°: at 60° the real head went into the arm
  mantis:  { q1: -20, q2: -25, q3: 40, q4: 75 },
};
const POSE_LABEL = { upright: 'Upright', bunny: 'Bunny', fold: 'Fold', mantis: 'Mantis',
                     reachL: 'Reach (its right)', reachR: 'Reach (its left)', hide: 'Hide', angry: 'Mantis, facing you', stretch: 'Stretch up' };
const DEMO_PEAK = 30;     // deg/s at 1×: the fastest any joint goes in a demo move (the servos manage about 35 at Arm Doctor's speed 400)
const DEMO_RAMP = 0.2;    // each move speeds up over its first 20% and slows down over its last 20%
const SNAP = 0.6;         // s for one mantis snap
const QK = ['q1', 'q2', 'q3', 'q4'];
const bump = u => (u <= 0 || u >= 1 ? 0 : Math.sin(Math.PI * u));                                    // 0 -> 1 -> 0
const nods = (n, len, deg) => t => ({ q4: t < n * len ? deg * Math.sin(Math.PI * t / len) ** 2 : 0 });  // the head dips n times
const breathe = t => ({ q4: -4 * Math.sin(Math.PI * t / 4) ** 2 });                                  // asleep: the head lifts 4° and back every 4 s (never bends further down than Fold)
const earsDown = t0 => [[t0, 'EARS 6'], [t0 + 0.4, 'EARS 4'], [t0 + 0.8, 'EARS 2'], [t0 + 1.2, 'EARS 0']];   // ears close slowly
const snapEars = n => Array.from({ length: n }, (_, i) => [[i * SNAP, 'EARS 18'], [i * SNAP + SNAP / 2, 'EARS 4']]).flat();

// a beat = moves ("to": a pose, or a change to the current one) and holds ("hold": seconds, "wig": small moves on top),
// "say": lines for the head when that part starts ([s, line] = that many seconds later). Times are at 1× speed.
const DEMO_WAKE = [
  { hold: 0.6, say: ['FACE idle', 'EARS 8', 'EMOTE surprised still', 'LOOK 0 -0.6'] },    // ears pop, eyes up
  { to: 'bunny' },
  { hold: 0.5, say: ['LOOK 0 0'] },
];
const DEMO_STEPS = [
  { name: 'Settles to sleep', segs: [
    { to: 'upright', say: ['LOOK 0 0', 'FACE idle', 'EARS 8'] },
    { to: 'bunny', say: ['FACE sleepy'] },
    { to: 'fold', say: earsDown(0) }] },
  { name: 'Asleep', segs: [{ hold: 4, wig: breathe }] },
  { name: 'Wakes up', segs: DEMO_WAKE },
  { name: 'Hello', segs: [{ hold: 3, fast: true, say: ['FACE hello', 'EMOTE hello still'],          // a nod, then a small wave of the base
    wig: t => ({ q4: t < 0.8 ? 6 * Math.sin(Math.PI * t / 0.8) ** 2 : 0, q1: t > 0.8 && t < 2.8 ? 8 * Math.sin(TWO_PI * (t - 0.8)) : 0 }) }] },
  { name: 'Expressive', segs: [
    { hold: 3, say: ['FACE happy', 'EMOTE happy still'], wig: nods(2, 0.8, 6) },
    { hold: 3, say: ['FACE curious', 'EMOTE curious still', 'LOOK 0.4 -0.3'], wig: t => ({ q4: -8 * bump(t / 3), q1: 6 * bump(t / 3) }) },
    { hold: 3, say: ['FACE love', 'EMOTE love still', 'LOOK 0 0'], wig: nods(2, 1.5, 5) }] },
  { name: 'Looks around', segs: [                                                                   // the eyes lead each turn
    { hold: 0.3, say: ['FACE idle', 'LOOK -0.9 0'] }, { to: { q1: -25 } }, { hold: 0.5 },
    { hold: 0.3, say: ['LOOK 0.9 0.1'] }, { to: { q1: 25 } }, { hold: 0.5 },
    { hold: 0.3, say: ['LOOK 0 -0.3'] }, { to: { q1: 0 } }, { hold: 0.5 }] },
  { name: 'Mantis (gentle)', segs: [                                                                // rears up, then 5 small snaps
    { to: 'mantis', say: ['FACE angry', 'EARS 18', 'LOOK 0 0'] },
    { hold: 5 * SNAP, fast: true, say: snapEars(5),
      wig: t => { const i = Math.floor(t / SNAP), u = t / SNAP - i; return { q4: -5 * Math.sin(TWO_PI * u), q1: (i % 2 ? 5 : -5) * bump(u) }; } },
    { hold: 0.6, say: ['EARS 10'] }] },
  { name: 'Buddy again', segs: [
    { to: 'bunny', say: ['FACE idle', 'EARS 8'] },
    { hold: 2.6, say: ['FACE happy', 'EMOTE happy still'], wig: nods(2, 0.8, 6) },
    { hold: 1.3, say: ['FACE wink'] },
    { hold: 2, say: ['FACE idle', 'EMOTE surprised still'], wig: t => ({ q4: -6 * bump(t / 0.8) }) },
    { hold: 3.4, say: ['FACE sad', 'EMOTE sad still', 'LOOK 0 0.5'], wig: t => ({ q4: 12 * bump(t / 3.4) }) }] },     // head dips
  { name: 'Bedtime', segs: [
    { to: 'fold', say: ['FACE sleepy', 'LOOK 0 0', ...earsDown(0.6)] },
    { hold: Infinity, wig: breathe, sleep: true }] },                                               // stays asleep until Wake up
];
const DEMO = { phase: '', prog: null, t: 0, say: 0, out: [], after: null, waitT: 0, starting: false, speed: 0.5, pose: '', note: '', noteT: -99, ui: {},
               beat: -1, log: [] };   // log: what the demo did and why it ended (also in Chrome's console as [demo] lines)
// phase: '' off · 'wait' Arm Doctor is still gliding the arm up · 'play' the beats, then asleep · 'wake' · 'exit' out through Bunny · 'pose' a pose check

function demoEase(u) {                 // 0..1 -> 0..1: speeds up, steady, slows down
  const f = DEMO_RAMP;
  if (u <= 0) return 0;
  if (u >= 1) return 1;
  if (u < f) return u * u / (2 * f * (1 - f));
  if (u > 1 - f) return 1 - (1 - u) * (1 - u) / (2 * f * (1 - f));
  return (u - f / 2) / (1 - f);
}
function moveTime(a, b) { return Math.max(0.4, ...QK.map(k => Math.abs(b[k] - a[k]) / (DEMO_PEAK * (1 - DEMO_RAMP)))); }
function foldish(q) { return q.q3 > 110 && q.q4 > -24; }    // in the fold or on the way into it (Bunny: elbow 105, wrist -26; Fold: 138, 0)
function nearBunny(q) { const B = DEMO_POSES.bunny; return Math.abs(q.q2 - B.q2) + Math.abs(q.q3 - B.q3) <= 20 && Math.abs(q.q4 - B.q4) <= 30; }
function demoRoute(from, to) {        // into and out of the fold only through Bunny, like the 3D model (its fold route is collision-checked)
  const via = foldish(to) ? !foldish(from) && !nearBunny(from) : foldish(from) && !nearBunny(to);
  return via ? [{ ...DEMO_POSES.bunny, q1: foldish(to) ? to.q1 : from.q1 }, to] : [to];   // the base stays where it is on the way
}

function demoBuild(steps, q0) {        // the beats -> moves and holds on one clock (s at 1×), and the head's lines on the same clock
  const segs = [], says = [];
  let t = 0, cur = { ...q0 }, sleepAt = null;
  steps.forEach((b, bi) => {
    for (const s of b.segs) {
      for (const x of s.say || []) { const [dt, line] = typeof x === 'string' ? [0, x] : x; says.push({ t: t + dt, line }); }
      if (s.to) {
        const tgt = typeof s.to === 'string' ? { ...DEMO_POSES[s.to] } : { ...cur, ...s.to };
        for (const wp of demoRoute(cur, tgt)) {
          const T = moveTime(cur, wp);
          segs.push({ t0: t, t1: t + T, from: cur, to: wp, beat: bi, name: b.name });
          t += T; cur = wp;
        }
      } else {
        if (s.sleep) sleepAt = t;
        segs.push({ t0: t, t1: t + s.hold, from: cur, to: cur, hold: true, wig: s.wig, fast: !!s.fast, beat: bi, name: b.name });
        t += s.hold;
      }
    }
  });
  says.sort((a, b) => a.t - b.t);
  return { segs, says, T: t, sleepAt, beats: steps.length };
}

function demoAt(P, t) {               // where the program wants the arm at time t (the base before "Where it faces"), and which part it's in
  const s = P.segs.find(x => t < x.t1) || P.segs[P.segs.length - 1];
  const e = s.hold ? 1 : demoEase((t - s.t0) / (s.t1 - s.t0)), g = {};
  for (const k of QK) g[k] = s.from[k] + (s.to[k] - s.from[k]) * e;
  if (s.wig) { const o = s.wig(t - s.t0); for (const k in o) g[k] += o[k]; }
  return { g, s };
}

function demoGoal() {                  // null: following moves the arm as usual
  if (!DEMO.phase) return null;
  if (DEMO.phase === 'wait' || !DEMO.prog || !DEMO.prog.segs.length) return { g: { ...A.q }, fast: false };
  const { g, s } = demoAt(DEMO.prog, DEMO.t);
  g.q1 += A.face;                                              // the base angles count from "Where it faces"
  return { g, fast: s.fast };
}

function demoRun(phase, steps, after = null) {   // start a program from where the arm is now
  const prog = demoBuild(steps, { q1: A.q.q1 - A.face, q2: A.q.q2, q3: A.q.q3, q4: A.q.q4 });
  Object.assign(DEMO, { phase, prog, t: 0, say: 0, out: [], after });
  DEMO.beat = -1;
  if (!prog.segs.length) { demoEnd(phase === 'exit' ? 'not folded: straight back to following' : 'nothing to do'); if (after) after(); }
}
function demoEnd(why) { if (why) demoLog('ended: ' + why); Object.assign(DEMO, { phase: '', prog: null, after: null, out: [], pose: '' }); }
function demoLog(text) {
  DEMO.log.push(`${clock().toFixed(1)} s  ${text}`);
  if (DEMO.log.length > 60) DEMO.log.shift();
  console.log('[demo] ' + text);
}
function demoNote(text) { DEMO.note = text; DEMO.noteT = clock(); }
function demoAsleep() { return DEMO.phase === 'play' && DEMO.prog.sleepAt != null && DEMO.t >= DEMO.prog.sleepAt; }
function demoHead() { return ['play', 'wake', 'react', 'unreact'].includes(DEMO.phase); }   // the demo or a pose reaction has the head (no camera lines)
function demoPace() { return DEMO.phase === 'react' || DEMO.phase === 'unreact' ? 1 : DEMO.speed; }   // pose reactions always go at 1×
function demoReady(what) {
  if ([2, 3, 4].every(signed)) return true;
  demoNote(`${what} needs the direction check for J2, J3 and J4 first: open "Setup and testing" below.`);
  return false;
}

function demoTick(dt) {
  if (!DEMO.phase) return;
  if (!ARM.on) {                                               // following stopped (an error, the watchdog, a hidden tab): so does the demo
    const why = ARM.err || (ARM.reply && (ARM.reply.error || ARM.reply.msg)) || 'following stopped';
    const what = DEMO.phase === 'react' || DEMO.phase === 'unreact' ? 'The pose reaction' : 'The demo';
    demoEnd('following stopped: ' + why); demoNote(`${what} stopped because following stopped: ${why}`); return;
  }
  if (DEMO.phase === 'wait') {                                 // Arm Doctor glides the arm up first; the demo starts once it follows
    if (ARM.reply && ARM.reply.following && ARM.reply.msg === 'Following') { demoLog(`playing at ${DEMO.speed === 1 ? '1×' : '½×'}`); demoRun('play', DEMO_STEPS); }
    else if (clock() - DEMO.waitT > 30) { demoEnd('the arm never got to following'); demoNote("The demo didn't start: the arm never got to following. Try again."); }
    return;
  }
  DEMO.t += dt * demoPace();
  const P = DEMO.prog;
  while (DEMO.say < P.says.length && P.says[DEMO.say].t <= DEMO.t) demoSay(P.says[DEMO.say++].line);
  if (DEMO.phase === 'play' || DEMO.phase === 'wake' || DEMO.phase === 'exit') {   // note each new beat
    const s = demoAt(P, DEMO.t).s, b = demoAsleep() ? 99 : s.beat;
    if (b !== DEMO.beat) { DEMO.beat = b; demoLog(b === 99 ? 'asleep at the end: waiting for Wake up' : DEMO.phase === 'play' ? `beat ${b + 1}/${P.beats}: ${s.name}` : s.name); }
  }
  if (DEMO.t >= P.T) { const after = DEMO.after, ph = DEMO.phase; demoEnd(ph === 'exit' ? 'out of the fold' + (after ? ', now stopping' : ', back to following') : ph === 'unreact' ? 'pose reaction over, back to following' : 'awake, back to following'); if (after) after(); }   // wake and exit end; play and pose end in a hold
}

function demoSay(line) {               // a line for the head, if it's connected (without it, the arm plays alone)
  if (!HEAD.on) return;
  const m = /^LOOK (\S+) (\S+)$/.exec(line);
  if (m) line = `LOOK ${(HEAD.flipX ? -1 : 1) * m[1]} ${(HEAD.flipY ? -1 : 1) * m[2]}`;   // the same eye flips as the camera's
  if (DEMO.out.length < 20) DEMO.out.push(line);
}

async function demoPlay() {
  if (DEMO.phase || DEMO.starting || !demoReady('The demo')) return;
  demoLog('Play demo pressed' + (ARM.on ? '' : ': starting to follow first'));
  DEMO.starting = true;
  try { if (!ARM.on) await startFollow(); }                    // the usual start: Arm Doctor glides the arm up first
  finally { DEMO.starting = false; }
  if (!ARM.on) { demoLog("didn't start: following didn't start" + (ARM.err ? ' (' + ARM.err + ')' : '')); return; }
  DEMO.waitT = clock(); DEMO.phase = 'wait';
}
function demoWake() { demoLog('Wake up pressed'); demoRun('wake', [{ name: 'Wakes up', segs: DEMO_WAKE }]); }
function demoExit(after = null, why = '') {   // Stop demo / End pose check: out of the fold through Bunny, then back to following (or on to after)
  if (DEMO.phase === 'exit') { if (after) { DEMO.after = after; demoLog(why + ' pressed while leaving: will stop once out of the fold'); } return; }
  if (!DEMO.phase || DEMO.phase === 'wait') { demoEnd(why + ' pressed'); if (after) after(); return; }
  demoLog(`${why} pressed during ${demoLabel().replace('  (½ speed)', '')}: ${foldish(A.q) ? 'out of the fold through Bunny' : 'not folded'}, then ${after ? 'stop' : 'back to following'}`);
  demoRun('exit', foldish(A.q) ? [{ name: 'Leaving the fold', segs: [{ to: { ...DEMO_POSES.bunny, q1: A.q.q1 - A.face } }] }] : [], after);
}
function demoButton() {                // the button on the control row
  const p = DEMO.phase;
  if (p === 'react' || p === 'unreact') { POSE.active = ''; POSE.endT = clock(); demoExit(() => demoPlay(), 'Play demo'); return; }   // a pose reaction gives way to the demo
  if (!p) demoPlay();
  else if (p === 'wait') demoEnd('cancelled while starting');
  else if (demoAsleep()) demoWake();
  else if (p !== 'exit') demoExit(null, p === 'pose' ? 'End pose check' : 'Stop demo');
}
function demoPose(name) {              // Setup and testing → Pose check: move to one pose and hold it
  if (!ARM.on) { demoNote('Pose check: press "Start following" first.'); return; }
  if (!ARM.reply || ARM.reply.msg !== 'Following') { demoNote('Pose check: wait until the arm has finished standing up.'); return; }
  if (!demoReady('Pose check') || DEMO.phase === 'wait' || DEMO.phase === 'exit') return;
  demoLog('Pose check: ' + POSE_LABEL[name]);
  demoRun('pose', [{ name: 'Pose check', segs: [{ to: DEMO_POSES[name] ? name : reactPose(name, A.track[0]) }, { hold: Infinity }] }]);
  DEMO.pose = POSE_LABEL[name];
}
function demoSpeed(s) { DEMO.speed = s; settings.demoSpeed = s; saveSettings(); }

// =====================================================================
//  pose reactions: the arm goes all the way into its own pose while you hold yours (the demo's engine, at 1×)
// =====================================================================
const REACT_DOING = { reach: 'reaching toward your hand', hide: 'hiding', mantis: 'angry mantis', stretch: 'stretching all the way up' };
const MANTIS_CYCLE = 5 * SNAP + 1.5;   // s: 5 snaps, then a short rest, again and again while you keep your arms crossed

function reactPose(name, base) {       // the arm's pose for a reaction; base = the base angle facing you (before "Where it faces")
  switch (name) {
    case 'reach':   return { q1: POSE.reachQ1, q2: 10, q3: 0, q4: -25 };            // toward your hand, leaning 10°, looking up
    case 'reachL':  return { q1: constrain(base - 35, -J1_RANGE, J1_RANGE), q2: 10, q3: 0, q4: -25 };
    case 'reachR':  return { q1: constrain(base + 35, -J1_RANGE, J1_RANGE), q2: 10, q3: 0, q4: -25 };
    case 'hide':    return { ...DEMO_POSES.fold, q1: base };                           // through Bunny, wrist 0°
    case 'mantis': case 'angry': return { ...DEMO_POSES.mantis, q1: base };          // facing you
    case 'stretch': return { q1: base, q2: 0, q3: 0, q4: -25 };                      // straight up, looking up
  }
  return { ...UPRIGHT, q1: base };
}

function reactStart(name, r) {
  const base = A.track[0];
  let segs;
  if (name === 'reach') {
    POSE.reachQ1 = POSE.reach0 = poseReachQ1(r.hand);
    const dir = Math.sign(POSE.reach0 - base) || 1;
    segs = [{ to: reactPose('reach', base), say: ['FACE curious', 'EARS 18', 'EMOTE curious still', `LOOK ${0.6 * dir} -0.6`] },
            { hold: Infinity, wig: t => ({ q1: POSE.reachQ1 - POSE.reach0, q4: -3 * Math.sin(Math.PI * t / 1.2) ** 2 }) }];   // follows your hand, a little bob
  } else if (name === 'hide') {
    segs = [{ to: reactPose('hide', base), say: ['FACE sleepy', 'LOOK 0 0', ...earsDown(0.3)] }, { hold: Infinity }];
  } else if (name === 'mantis') {
    const ears = [];
    for (let c = 0; c < 40; c++) {                                 // about 3 minutes of snapping ears
      for (const [t, line] of snapEars(5)) ears.push([c * MANTIS_CYCLE + t, line]);
      ears.push([c * MANTIS_CYCLE + 5 * SNAP, 'EARS 12']);
    }
    segs = [{ to: reactPose('mantis', base), say: ['FACE angry', 'EARS 18', 'LOOK 0 0'] },
            { hold: Infinity, fast: true, say: ears, wig: t => {
              const c = t % MANTIS_CYCLE;
              if (c >= 5 * SNAP) return {};
              const i = Math.floor(c / SNAP), u = c / SNAP - i;
              return { q4: -5 * Math.sin(TWO_PI * u), q1: (i % 2 ? 5 : -5) * bump(u) };
            } }];
  } else {
    segs = [{ to: reactPose('stretch', base), say: ['FACE happy', 'EARS 20', 'EMOTE happy still', 'LOOK 0 -0.7'] },
            { hold: Infinity, wig: t => ({ q4: -3 * Math.sin(Math.PI * t / 1.5) ** 2 }) }];
  }
  demoRun('react', [{ name: POSE_NAMES[name], segs }]);
  DEMO.react = name;
}

function reactEnd(why) {               // back to the mode's own stance (upright, or Bunny in mode 3), then following takes over
  const name = DEMO.react, base = A.track[0];
  const stance = A.stage === 3 ? { ...BUNNY, q1: base } : { ...UPRIGHT, q1: base };
  const segs = name === 'hide'                                    // peekaboo! (out of the fold through Bunny, if it got there)
    ? [{ hold: 0.3, say: ['FACE idle', 'EARS 8', 'EMOTE surprised still', 'LOOK 0 -0.6', [1.2, 'LOOK 0 0']] }, { to: stance }]
    : [{ to: stance, say: ['FACE idle', 'EARS 8', 'LOOK 0 0'] }];
  demoLog('let go: ' + why);
  demoRun('unreact', [{ name: 'back to following', segs }]);
  DEMO.react = name;
}

function demoLabel() {
  const P = DEMO.prog, sp = DEMO.speed === 1 ? '' : '  (½ speed)';
  switch (DEMO.phase) {
    case 'wait': return 'demo: starts once the arm is up and following…';
    case 'play': {
      if (demoAsleep()) return 'demo: asleep. "Wake up" unfolds it through Bunny and goes back to following';
      const s = demoAt(P, DEMO.t).s;
      return `demo ${s.beat + 1}/${P.beats}: ${s.name}${sp}`;
    }
    case 'wake': return `demo: waking up, then back to following${sp}`;
    case 'exit': return `demo: out of the fold through Bunny, then ${DEMO.after ? 'stopping' : 'back to following'}${sp}`;
    case 'pose': {
      const s = demoAt(P, DEMO.t).s;
      return `pose check: ${DEMO.pose}, ${s.hold ? 'holding' : P.segs.length > 2 && s === P.segs[0] ? 'moving through Bunny' : 'moving'}${sp}`;
    }
    case 'react': return `pose: ${POSE_NAMES[DEMO.react]} → ${REACT_DOING[DEMO.react]}`;
    case 'unreact': return `pose: ${POSE_NAMES[DEMO.react]} dropped → ${DEMO.react === 'hide' ? 'peekaboo, then ' : ''}back to following`;
  }
  return '';
}

function poseUi(now) {                 // the switch and the Setup numbers, a few times a second
  const u = POSE.ui;
  if (!u.sw || now - (u.t || 0) < 0.25) return;
  u.t = now;
  const on = !!settings.poseReact, label = `React to poses: ${on ? 'on' : 'off'}`;
  if (u.sw.html() !== label) u.sw.html(label);
  u.sw.elt.classList.toggle('pick', on);
  const txt = 'Hold one hand up, hands over your face, arms crossed, or both hands up, and the arm goes all the way into its own pose; ' +
              'about 1 s after you drop it, it comes back.' + (A.stage < 3 ? ' In this mode a reaction also moves the shoulder and elbow.' : '') +
              ' Needs the direction check. Works with following stopped too, to watch what it sees.';
  if (u.swTxt.html() !== txt) u.swTxt.html(txt);
  if (u.dbg) {
    const r = POSE.raw, f = v => v.toFixed(2);
    const hand = S => !S ? '' : S.wr ? `wrist ${f(r.head.y - S.wr.y)} above nose, ${f(S.wr.x)} across` : S.el ? `elbow ${f(S.sh.y - S.el.y)} above shoulder` : 'out of view';
    const d = !poseWanted() ? '(turn on React to poses in mode 1, 2 or 3)' : !r.sw ? (r.why || '') :
      `shoulders ${Math.round(r.sw)} px apart · left: ${hand(r.L)} · right: ${hand(r.R)} · face ${r.face ? 'seen' : 'hidden'} · ${Math.round(POSE.fps)} fps`;
    if (u.dbg.html() !== d) u.dbg.html(d);
  }
}

function demoBeatShort() {             // e.g. "2/9 Asleep", for the button
  const s = demoAt(DEMO.prog, DEMO.t).s;
  return `${s.beat + 1}/${DEMO.prog.beats} ${s.name}`;
}

function demoUi(now) {                 // the button and the Setup row, a few times a second
  const u = DEMO.ui;
  if (!u.btn || now - (u.t || 0) < 0.25) return;
  u.t = now;
  const p = DEMO.phase === 'react' || DEMO.phase === 'unreact' ? '' : DEMO.phase;   // a pose reaction isn't the demo
  const label = !p ? '✦ Play demo' : p === 'wait' ? '✦ Starting… (click to cancel)' : demoAsleep() ? '☀ Wake up'
              : p === 'play' ? `■ Stop demo  ·  ${demoBeatShort()}` : p === 'wake' ? '☀ Waking up…' : p === 'exit' ? 'Leaving the demo…' : '■ End pose check';
  if (u.btn.html() !== label) u.btn.html(label);
  u.btn.elt.classList.toggle('on', !!p);
  for (const b of u.sp || []) b.elt.classList.toggle('pick', b.speed === DEMO.speed);
  if (u.row) {
    const s = p ? demoLabel() : now - DEMO.noteT < 8 ? DEMO.note : '';
    if (u.row.html() !== s) u.row.html(s);
  }
}

// buttons under the window, and the one-time direction check
const DIR = { rows: {}, refresh() {} };
const DIR_Q = {
  4: ['J4 wrist', 'Which way did the head tip?', 'Toward the front (face down)', 'Toward the back (face up)'],
  3: ['J3 elbow', 'Which way did the forearm tip?', 'Toward the front', 'Toward the back'],
  2: ['J2 shoulder', 'Which way did the upper arm tip?', 'Toward the front', 'Toward the back'],
  1: ['J1 base', 'Which way did the base turn?', "To the arm's own left", "To the arm's own right"],
};

// what each mode does, for the mode cards (the moves themselves are in armUpdate)
const MODE_INFO = [null,
  { group: 'face', name: 'Base only', desc: 'The base turns to keep facing you. The rest of the arm stays upright.' },
  { group: 'face', name: '+ Head tilt', desc: 'Also tilts the head up and down to look at you.' },
  { group: 'face', name: '+ Mood poses', desc: 'Also stands in the bunny pose, and the nap pose when it falls asleep. Needs the direction check.' },
  { group: 'hand', name: 'Follow my hand', desc: 'The head goes where your hand goes: left, right, up, down, closer, farther.' },
  { group: 'drag', name: 'Drag the arm', desc: "The camera doesn't move it. You drag it in the side and top views." },
];
const MODE_GROUPS = [['face', 'Follows your face', [1, 2, 3]], ['hand', 'Follows your hand', [4]], ['drag', 'You move it', [5]]];

function armControls() {
  const el = (tag, cls, parent, html) => { const e = createElement(tag, html || ''); if (cls) e.class(cls); if (parent) e.parent(parent); return e; };
  const btn = (label, parent, fn, cls) => { const b = createButton(label); b.parent(parent); if (cls) b.class(cls); b.mousePressed(() => { b.elt.blur(); fn(); }); return b; };

  // 1. start / stop
  const bar = el('div', 'bar main');
  btn('▶ Start following', bar, startFollow, 'go');
  DEMO.ui.btn = btn('✦ Play demo', bar, demoButton, 'demo');
  btn('Stop (back to facing you)', bar, stopFollow);
  btn('■ Torque OFF (space)', bar, torqueOff, 'stop');
  HEAD.ui.btn = SERVER ? el('span', 'muted', bar, 'Head: …')           // Arm Doctor holds the head: connect it in Connections, top right of Arm Doctor
    : btn('Connect head (Bluetooth)', bar, connectHead, 'head');

  // 2. mode: five cards in three groups, then the settings for the chosen mode
  const box = el('section', 'box');
  const head = el('div', 'boxhead', box);
  el('h2', '', head, 'Mode');
  el('span', 'muted', head, "What moves the arm. You can switch while it's following.");
  const grid = el('div', 'modes', box);
  const cards = {};
  for (const [g, title, ns] of MODE_GROUPS) {
    const col = el('div', 'group ' + g, grid);
    el('div', 'glabel', col, title);
    const row = el('div', 'cards', col);
    for (const n of ns) {
      const c = el('button', 'card', row,
        `<span class="num">${n}</span><span class="name">${MODE_INFO[n].name}</span><span class="desc">${MODE_INFO[n].desc}</span>`);
      c.mousePressed(() => { c.elt.blur(); pickMode(n); });
      cards[n] = c;
    }
  }
  const opts = el('div', 'opts', box);
  const optHead = el('h3', '', opts);
  const optRow = (label, modes) => { const r = el('div', 'opt', opts); el('b', '', r, label); r.modes = modes; return r; };   // shown only in these modes
  const rows = [];

  // where the base faces: shifts the direction it treats as "facing you" (live while it follows; remembered)
  const fbar = optRow('Where it faces', [1, 2, 3, 4]); rows.push(fbar);
  const faceTxt = createSpan('');
  const showFace = () => faceTxt.html(A.face === 0 ? 'centre' : `${Math.abs(A.face)}° to your ${A.face > 0 ? 'right' : 'left'}`);
  const nudge = d => { A.face = constrain(A.face + d, -60, 60); settings.faceOffset = A.face; saveSettings(); showFace(); };
  for (const [label, d] of [['◀ 10°', -10], ['◀ 2°', -2]]) btn(label, fbar, () => nudge(d));
  faceTxt.parent(fbar); faceTxt.class('val');
  for (const [label, d] of [['2° ▶', 2], ['10° ▶', 10]]) btn(label, fbar, () => nudge(d));
  btn('Reset', fbar, () => nudge(-A.face));
  el('span', 'muted', fbar, 'Your left / right as you face the arm. Nudge while it follows until it points at you.');
  showFace();

  const pbar = optRow('Poses', [1, 2, 3]); rows.push(pbar);       // React to poses: a held body pose sends the arm into its own pose
  POSE.ui.sw = btn('React to poses: off', pbar, () => { settings.poseReact = !settings.poseReact; saveSettings(); demoLog('React to poses ' + (settings.poseReact ? 'on' : 'off')); }, 'posesw');
  POSE.ui.swTxt = el('span', 'muted', pbar, '');

  const gbar = optRow('Hand follow ×', [4]); rows.push(gbar);
  const gsel = createSelect(); gsel.parent(gbar);
  for (const g of IK_GAINS) gsel.option(`${g}: ${IK_BOX * g / 10} cm, base ${Math.min(IK_YAW * g, 60)}°`, g);
  gsel.selected(String(IK.gain));
  gsel.changed(() => { IK.gain = Number(gsel.value()); settings.ikGain = IK.gain; saveSettings(); });
  el('span', 'muted', gbar, 'How far the arm moves for the same hand movement. It still stops at the edge of the safe area.');

  const sbar = optRow('Starting pose', [4]); rows.push(sbar);
  const startTxt = el('span', '', sbar);
  const showStart = () => startTxt.html(`${IK.w0[0]} mm out, ${IK.w0[1]} mm up. <span class="muted">To change it, drag the arm in mode 5 and save it there. Press h to make your hand's distance now the middle.</span>`);

  const hbar = optRow('How', [5]); rows.push(hbar);
  el('span', '', hbar, 'Drag the <b class="blue">blue dots</b> in the side view (up, down, toward you, away) and the top view (turn the base). <b class="green">Green</b> is where the arm really is.');
  const mbar = optRow('Starting pose', [5]); rows.push(mbar);
  const mmsg = createSpan('');
  btn('Use this pose as the mode 4 starting pose', mbar, () => { useAsDefault(mmsg); showStart(); });
  btn('Reset mode 4 starting pose', mbar, () => { IK.w0 = [...IK_W0_DEFAULT]; delete settings.ikW0; saveSettings(); showStart(); mmsg.html(`Mode 4 starting pose back to ${IK.w0[0]} mm out, ${IK.w0[1]} mm up.`); });
  mmsg.class('muted'); mmsg.parent(mbar);

  const dbar = optRow('Direction check', [3]); rows.push(dbar);
  const dTxt = el('span', '', dbar);

  el('p', 'muted foot', box, 'Hand signs in modes 1–4: a thumbs-up plays the happy move, a middle finger the angry move. Mode 5 ignores the camera.');

  function render() {
    const n = A.stage;
    for (const k in cards) cards[k].elt.classList.toggle('on', +k === n);
    optHead.html(`Mode ${n} settings: ${MODE_INFO[n].name}`);
    for (const r of rows) r.style('display', r.modes.includes(n) ? '' : 'none');
    showStart();
    dTxt.html(signed(2) && signed(3) ? 'done ✓ The shoulder and elbow can move.'
      : 'not done yet. The shoulder and elbow stay upright until it is: open <b>Setup and testing</b> below.');
  }
  function pickMode(n) {
    A.stage = n; settings.stage = n; saveSettings();
    if (n === 5) Object.assign(MAN, { r: IK.w0[0], z: IK.w0[1], yaw: 0 });
    render();
  }

  // 3. setup and testing: only needed once, or when something goes the wrong way
  const setup = el('details', 'box setup');
  const sum = el('summary', '', setup);
  const sumTxt = el('span', 'muted', sum);
  sum.elt.prepend('Setup and testing ');
  const fl = el('div', 'opt', setup);
  el('b', '', fl, 'Wrong way?');
  btn('Base turns away from you: Flip base', fl, () => flip(1));
  btn('Head nods the wrong way: Flip head', fl, () => flip(4));
  el('span', 'muted', fl, 'Takes effect right away, even while it follows.');

  const hd = el('div', 'opt', setup);
  el('b', '', hd, 'Head');
  HEAD.ui.status = el('span', '', hd, 'not connected');
  const flipEyes = (k, key) => { HEAD[k] = !HEAD[k]; settings[key] = HEAD[k]; saveSettings(); };
  btn('Eyes look the wrong way left/right: Flip', hd, () => flipEyes('flipX', 'headFlipX'));
  btn('… up/down: Flip', hd, () => flipEyes('flipY', 'headFlipY'));
  const ht = el('div', 'opt', setup);
  el('b', '', ht, 'Head test');
  for (const [label, cmds] of [['Happy', ['EMOTE happy']], ['Surprised', ['EMOTE surprised']], ['Sleepy', ['FACE sleepy', 'EARS 3']], ['Centre', ['CENTER']]])
    btn(label, ht, () => cmds.forEach(headCmd));
  el('span', 'muted', ht, 'Ears:');
  for (const d of [0, 5, 10, 15]) btn(String(d), ht, () => headCmd('EARS ' + d));
  el('span', 'muted', ht, 'The camera lets go of the head for 6 s. The ears only move when the head gets power from the arm.');

  const dm = el('div', 'opt', setup);
  el('b', '', dm, 'Demo');
  el('span', 'muted', dm, 'Speed');
  DEMO.ui.sp = [[0.5, '½×'], [1, '1×']].map(([s, label]) => { const b = btn(label, dm, () => demoSpeed(s)); b.speed = s; return b; });
  el('span', 'muted', dm, '  Pose check');
  for (const k of ['upright', 'bunny', 'fold', 'mantis']) btn(POSE_LABEL[k], dm, () => demoPose(k));
  DEMO.ui.row = el('span', '', dm, '');
  const pr = el('div', 'opt', setup);
  el('b', '', pr, 'Poses');
  el('span', 'muted', pr, 'Arm pose');
  for (const k of ['reachL', 'reachR', 'hide', 'angry', 'stretch']) btn(POSE_LABEL[k], pr, () => demoPose(k));
  POSE.ui.dbg = el('span', 'muted', pr, '');
  const pr2 = el('div', 'opt', setup);
  el('b', '', pr2, '');
  el('span', 'muted', pr2, 'Arm pose moves to one reaction pose and holds it, like Pose check (■ End pose check goes back). ' +
                           'Keys 6–9 pretend you hold a pose for 8 s (the same key again ends it): 6 one hand up, 7 hands over face, 8 arms crossed, 9 both hands up (React to poses must be on).');

  const dm2 = el('div', 'opt', setup);
  el('b', '', dm2, '');
  el('span', 'muted', dm2, 'Pose check moves to one pose and holds it, while following. "■ End pose check" at the top goes back to following. ' +
                          'Into and out of Fold always goes through Bunny. The demo plays at ½ speed until you pick 1×. Space = Torque OFF.');

  const p = el('div', 'panel', setup);
  el('h3', '', p, 'Direction check (once): needed for mode 3, and for the shoulder and elbow in modes 4 and 5');
  el('div', 'muted', p, "Modes 1 and 2 and the hand-sign moves work without it: if the base or head goes the wrong way, use Flip above. " +
            "To check a joint: arm roughly upright, hands clear, " +
            "click Test; it moves to its middle, then about 13° one way at 40% strength, and back when you answer. " +
            "Answer from the arm's point of view: its front is the way it faces.");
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
  DIR.tools = el('div', 'opt', setup);
  el('b', '', DIR.tools, 'Camera and eyes');
  DIR.refresh = () => {
    for (const i of [1, 2, 3, 4]) {
      const r = DIR.rows[i];
      if (r && !r.busy) r.msg.html(ARM.sign[i] === 1 || ARM.sign[i] === -1 ? 'set ✓' : 'not set yet');
    }
    const k = [1, 2, 3, 4].filter(signed).length;
    sumTxt.html(`· direction check ${k === 4 ? 'done ✓' : `${k} of 4 joints set`} · flip buttons · head tests · camera and eyes`);
    render();
  };
  render(); DIR.refresh();
  loadSigns(); loadPoses();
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

// =====================================================================
//  the head (BunnyHead) over Bluetooth: the eyes look at what the arm follows, the face and ears follow the mood
// =====================================================================
// From Arm Doctor (SERVER): Arm Doctor holds the head's one Bluetooth link (software/head_link.py). This page never connects
// anything: it sends its lines to Arm Doctor, so a reload or a second page changes nothing. Opened on its own (no Arm Doctor),
// the page still connects the head itself with Web Bluetooth, as before.
async function connectHead() {          // the button: with Arm Doctor, "connect again"; alone, Chrome lists the heads it can see
  if (SERVER) { HEAD.err = ''; try { headFromServer(await api('head_reconnect')); } catch (e) { HEAD.err = "Arm Doctor isn't answering"; } return; }
  if (!navigator.bluetooth) { HEAD.err = 'No Web Bluetooth here: open this in Chrome'; return; }
  try { headUse(await navigator.bluetooth.requestDevice({ filters: [{ name: HEAD_NAME }], optionalServices: [NUS] })); }
  catch (e) { HEAD.err = /cancel/i.test(e.message) ? '' : e.message; }
}

async function headAuto() {            // after a reload: a head Chrome already let this page use, if Chrome allows that
  if (SERVER) { HEAD.dev = 'arm-doctor'; HEAD.want = true; return; }   // Arm Doctor has the head: nothing to connect here
  try {
    if (!navigator.bluetooth || !navigator.bluetooth.getDevices) return;
    const d = (await navigator.bluetooth.getDevices()).find(d => d.name === HEAD_NAME);
    if (d) headUse(d);
  } catch (e) { }
}

function headUse(dev) {
  if (HEAD.dev === dev && (HEAD.on || HEAD.opening)) return;
  HEAD.dev = dev; HEAD.want = true; HEAD.on = false;
  if (!dev._bunny) { dev._bunny = true; dev.addEventListener('gattserverdisconnected', () => { if (HEAD.dev === dev) { HEAD.on = false; HEAD.rx = null; HEAD.busy = false; } }); }
  headOpen();
}

async function headOpen() {
  const dev = HEAD.dev;
  if (!dev || HEAD.opening) return;
  HEAD.opening = true; HEAD.retryT = clock();
  try {
    const svc = await (await dev.gatt.connect()).getPrimaryService(NUS);
    const rx = await svc.getCharacteristic(NUS_RX), tx = await svc.getCharacteristic(NUS_TX);
    await tx.startNotifications();
    tx.addEventListener('characteristicvaluechanged', e => headHear(new TextDecoder().decode(e.target.value)));
    if (HEAD.dev !== dev) return;
    HEAD.rx = rx; HEAD.on = true; HEAD.err = ''; HEAD.busy = false; HEAD.buf = '';
    HEAD.queue.push('PING');
  } catch (e) { HEAD.on = false; HEAD.err = e.message; }
  finally { HEAD.opening = false; }
}

function headHear(text) {              // the head's answers ("pong ...", "ok ...") arrive in pieces; whole lines only
  HEAD.buf += text;
  let i;
  while ((i = HEAD.buf.indexOf('\n')) >= 0) {
    const line = HEAD.buf.slice(0, i).trim(); HEAD.buf = HEAD.buf.slice(i + 1);
    if (line) { HEAD.reply = line; HEAD.replyT = clock(); }
  }
  if (HEAD.buf.length > 300) HEAD.buf = '';
}

function headFromServer(d) {           // Arm Doctor's answer: is the head connected, and its last answer
  if (!d || d.head === undefined) return;
  HEAD.on = !!d.connected; HEAD.opening = d.head === 'connecting';
  HEAD.err = d.connected ? '' : (d.head_error || '');
  if (d.reply && d.reply_age !== null && d.reply_age !== undefined) { HEAD.reply = d.reply; HEAD.replyT = clock() - d.reply_age; }
  HEAD.polled = clock();
}

async function headServer(name, body) { // one call to Arm Doctor about the head, never two at once
  HEAD.busy = true;
  try { headFromServer(await api(name, body)); }
  catch (e) { HEAD.on = false; HEAD.err = "Arm Doctor isn't answering"; }
  finally { HEAD.busy = false; }
}

async function headWrite(line) {       // one line, in 20-byte pieces (fits any Bluetooth connection), never two at once
  if (SERVER) { if (HEAD.on && !HEAD.busy) await headServer('head_send', { line }); return; }
  if (!HEAD.on || !HEAD.rx || HEAD.busy) return;
  HEAD.busy = true;
  const rx = HEAD.rx;
  try {
    const b = new TextEncoder().encode(line + '\n');
    for (let i = 0; i < b.length; i += 20) {
      const part = b.slice(i, i + 20);
      if (rx.writeValueWithoutResponse) await rx.writeValueWithoutResponse(part); else await rx.writeValue(part);
    }
  } catch (e) { HEAD.err = e.message; }
  finally { HEAD.busy = false; }
}

function headCmd(line) {               // a test button: the camera lets go of the head for 6 s so you can watch it
  HEAD.queue.push(line); HEAD.pauseUntil = clock() + 6;
}

function headTick(now) {
  if (!HEAD.dev) return;
  if (SERVER && !HEAD.busy && (!HEAD.on || now - (HEAD.polled || -9) > 1)) {   // Arm Doctor's head status: often while it's looking, else once a second
    if (now - (HEAD.polled || -9) > (HEAD.on ? 1 : 0.7)) { HEAD.polled = now; headServer('head_status', {}); }
    headUi(now); if (!HEAD.on) return;
  }
  if (!HEAD.on) { if (!SERVER && HEAD.want && !HEAD.opening && now - HEAD.retryT > 2) headOpen(); headUi(now); return; }   // dropped: try again every 2 s
  headUi(now);
  if (HEAD.busy) return;
  if (HEAD.queue.length) { headWrite(HEAD.queue.shift()); return; }
  if (!SERVER && now - HEAD.pingT > 2) { HEAD.pingT = now; headWrite('PING'); return; }   // with Arm Doctor, it pings the head itself
  if (demoHead()) { if (DEMO.out.length) headWrite(DEMO.out.shift()); return; }   // the demo has the head: its lines instead of the camera's
  if (now < HEAD.pauseUntil || now - HEAD.last < 0.9 / HEAD_HZ) return;
  HEAD.last = now;
  const g = HEAD.gaze = headGaze(now);
  headWrite(`E ${M.mood} ${g[0].toFixed(2)} ${g[1].toFixed(2)}`);
}

function headGaze(now) {               // where the head's eyes should look (-1..1), from where the head points now
  let tgt = null;                                               // the target, seen from the camera (deg): your hand in mode 4, else your face
  if (A.stage === 4 && IK.lockHand && IK.lockHand.keypoints) {
    const b = handBox(IK.lockHand);
    tgt = bearing(A, M.mirror ? 1000 - b.cx * 1000 : b.cx * 1000, b.cy * 1000);
  } else if (reading && reading.fx >= 0 && M.mood !== 'asleep') tgt = bearing(A, M.mirror ? 1000 - reading.fx : reading.fx, reading.fy);
  if (!tgt) return now - HEAD.seenT < 1 ? HEAD.gaze             // nobody for a moment: hold;
    : [constrain(M.want[0] - M.seen[0], -1, 1), constrain(M.want[1] - M.seen[1], -1, 1)];   // then the page's little glances, around the middle
  HEAD.seenT = now;
  const q = realQ() || A.q;                                     // where the head really points (the arm's own readings when there are some)
  const yaw = (tgt[0] - A.cal[0]) - (q.q1 - A.face);            // + = the target is to the arm's left of where the head points
  const pitch = (tgt[1] - A.cal[1]) + (q.q2 + q.q3 + q.q4);     // + = the target is above it (q2+q3+q4 + = head tipped down)
  let gx = constrain(yaw / EYE_RANGE, -1, 1), gy = constrain(-pitch / EYE_RANGE, -1, 1);   // the arm's left is your right on its screen; up is -y
  if (HEAD.flipX) gx = -gx;
  if (HEAD.flipY) gy = -gy;
  return [gx, gy];
}

function headStatus(now) {
  if (SERVER && !HEAD.on) return `head: Arm Doctor is ${HEAD.opening ? 'connecting to' : 'looking for'} ${HEAD_NAME}…` + (HEAD.err ? '  (' + HEAD.err + ')' : '');
  if (!HEAD.dev) return HEAD.err ? 'head: ' + HEAD.err : 'head: not connected. Click "Connect head" at the top';
  if (!HEAD.on) return `head: ${HEAD.opening ? 'connecting' : 'reconnecting'} to ${HEAD_NAME}…` + (HEAD.err ? '  (' + HEAD.err + ')' : '');
  const quiet = now - HEAD.replyT > 5 ? '   (no answer for a while)' : '';
  const paused = now < HEAD.pauseUntil ? `   test: camera back in ${Math.ceil(HEAD.pauseUntil - now)} s` : '';
  const m = /face (\w+)/.exec(HEAD.reply);
  if (demoHead()) return `head: connected (Bluetooth)${m ? '  ·  face ' + m[1] : ''}   the demo has the head${quiet}`;
  return `head: connected (Bluetooth)${m ? '  ·  face ' + m[1] : ''}   eyes ${HEAD.gaze[0].toFixed(2)} ${HEAD.gaze[1].toFixed(2)}${paused}${quiet}`;
}

function headUi(now) {                 // the button and the Setup row, a few times a second
  if (!HEAD.ui.btn || now - (HEAD.ui.t || 0) < 0.3) return;
  HEAD.ui.t = now;
  const label = SERVER ? (HEAD.on ? 'Head connected ✓' : 'Head: not connected (Connections, top right of Arm Doctor)')
    : HEAD.on ? 'Head connected ✓' : HEAD.dev ? 'Head: reconnecting…' : 'Connect head (Bluetooth)';
  if (HEAD.ui.btn.html() !== label) HEAD.ui.btn.html(label);
  HEAD.ui.btn.elt.classList.toggle('on', HEAD.on);
  if (HEAD.ui.status) HEAD.ui.status.html(headStatus(now).replace(/^head: /, ''));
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
  if (k === 'h') IK.size0 = 0;                                   // Moves 4: your hand's distance now = the middle
  if (k === '1' || k === '2') { SIGN.fake = k === '1' ? 'thumbs up' : 'middle finger'; SIGN.fakeUntil = now + 1.5; }
  if ('6789'.includes(k) && k) {                               // pretend poses, 8 s each; the same key again ends it
    const p = { 6: 'reach', 7: 'hide', 8: 'mantis', 9: 'stretch' }[k];
    if (POSE.fake === p && now < POSE.fakeUntil) POSE.fakeUntil = 0; else { POSE.fake = p; POSE.fakeUntil = now + 8; }
  }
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
    const ik = A.stage === 4, led = ik && h === IK.lockHand;    // Moves 4: the hand the arm follows; any other hand is greyed out
    stroke(lit ? color(...RED) : led ? color(60, 210, 60) : ik ? color(150) : color(90, 170, 255)); strokeWeight(lit || led ? 4 : 2);
    for (const [a, b] of handLinks) line(...p[a], ...p[b]);
    if (led && !lit) { noStroke(); fill(60, 210, 60); textSize(16); textStyle(BOLD); text('following', p[0][0] - 35, Math.min(p[0][1] + 28, 484)); textStyle(NORMAL); }
    if (lit) { noStroke(); fill(...RED); textSize(20); textStyle(BOLD); text(lit, p[0][0] - 40, Math.min(p[0][1] + 30, 484)); textStyle(NORMAL); }
  }
  drawBody(now);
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
  if (SERVER) { fill(HEAD.on ? color(31, 111, 63) : SOFT); text(headStatus(now), 14, 590); fill(SOFT); }
  const ty = SERVER ? 612 : 590;
  text(S.ok ? 'T-Display: connected' + (M.mirror ? '     left/right flipped' : '') : 'T-Display: ' + (S.err || (SERVER ? 'not connected (optional): "Connect T-Display" in Setup and testing' : 'not connected: click "Connect T-Display" below')), 14, ty);
  text(SERVER ? `keys:  c calibrate   m flip   w wave   1 thumbs up   2 middle finger   h hand distance${poseWanted() ? '   6–9 pretend poses' : ''}   space TORQUE OFF`
              : 'keys:  c calibrate   m flip   w wave   s sat 45 min   z skip 30 s   1 thumbs up   2 middle finger', 14, ty + 22);
}

const fmt = v => (v >= 0 ? '+' : '') + v.toFixed(0);

function drawBody(now) {               // React to poses: your skeleton (upper body) and which pose it sees
  if (!poseWanted()) return;
  const b = POSE.running && now - POSE.bodyT < 1 && POSE.bodies.length ? POSE.bodies[0] : null;
  const lit = POSE.active || (POSE.raw.pose && POSE.raw.pose === POSE.cand);
  if (b && b.keypoints) {
    const P = b.keypoints.map(q => [10 + constrain(q.x / video.width * 640, 0, 640), 10 + constrain(q.y / video.height * 480, 0, 480), q.confidence]);
    stroke(POSE.active ? color(150, 70, 210) : lit ? color(190, 140, 235) : color(255, 255, 255, 190)); strokeWeight(POSE.active ? 5 : 3);
    for (const [a, c] of POSE.links) if (a <= 12 && c <= 12 && P[a] && P[c] && P[a][2] >= POSE_CONF && P[c][2] >= POSE_CONF) line(P[a][0], P[a][1], P[c][0], P[c][1]);
    noStroke(); fill(POSE.active ? color(150, 70, 210) : color(255));
    for (let i = 0; i <= 12; i++) if (P[i] && P[i][2] >= POSE_CONF) circle(P[i][0], P[i][1], i === 0 ? 10 : 8);
  }
  const t = poseStatus(now);
  if (t) {
    textSize(16); textStyle(BOLD);
    const w = textWidth(t) + 20;
    noStroke(); fill(POSE.active ? color(150, 70, 210, 225) : color(20, 20, 20, 170)); rect(18, 452, Math.min(w, 624), 30, 8);
    fill(255); text(t, 28, 473); textStyle(NORMAL);
  }
}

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
  if (A.stage === 4) {                                                            // Moves 4: the box and the hand target
    noFill(); stroke(90, 170, 255); strokeWeight(1);
    const G = IK.gain, [sr, sz] = safeToward(IK.w0, [IK.r, IK.z]);
    rect(ox + (IK.w0[0] - IK_BOX * G) * s, oy - (IK.w0[1] + IK_BOX_UP * G) * s, 2 * IK_BOX * G * s, (IK_BOX + IK_BOX_UP) * G * s);
    noStroke(); fill(90, 170, 255, 90); circle(ox + IK.r * s, oy - IK.z * s, 9);     // where your hand points
    fill(90, 170, 255); circle(ox + sr * s, oy - sz * s, 11);                          // where the arm goes (kept safe)
  }
  // the head: 57 tall, 43 deep, on the end of the wrist, screen facing forward (right).
  // Worked out by hand rather than with translate/rotate: the p5 editor's text output crashes on shapes drawn that way.
  const T = (px, py) => [Q[3][0] + px * Math.cos(a4) - py * Math.sin(a4), Q[3][1] + px * Math.sin(a4) + py * Math.cos(a4)];
  stroke(120); strokeWeight(8); line(...T(0, 0), ...T(0, -L_HEAD * s));          // the wrist roll, up to the head
  const hy = -(L_HEAD + 28) * s, hw = 21.5 * s, hh = 28.5 * s;
  stroke(INK); strokeWeight(2); fill(252);
  beginShape(); for (const [px, py] of [[-hw, hy - hh], [hw, hy - hh], [hw, hy + hh], [-hw, hy + hh]]) vertex(...T(px, py)); endShape(CLOSE);
  stroke(...RED); strokeWeight(4); line(...T(21 * s, -(L_HEAD + 8) * s), ...T(21 * s, -(L_HEAD + 48) * s));
  noStroke(); fill(INK); textSize(14); text(M.mood, x0 + 14, y0 + h - 12);
  const f0 = v => (v >= 0 ? '+' : '') + v.toFixed(0);
  const rq = realQ();
  if (rq) {                                                                      // green: where the arm really is
    const b2 = radians(rq.q2), b3 = b2 + radians(rq.q3), b4 = b3 + radians(rq.q4);
    const R = [J2_AT, [J2_AT[0] + L1 * Math.sin(b2), J2_AT[1] + L1 * Math.cos(b2)]];
    R.push([R[1][0] + L2 * Math.sin(b3), R[1][1] + L2 * Math.cos(b3)]);
    R.push([R[2][0] + (L_HEAD + 56) * Math.sin(b4), R[2][1] + (L_HEAD + 56) * Math.cos(b4)]);   // up to the top of the head
    const RQ = R.map(p => [ox + p[0] * s, oy - p[1] * s]);
    stroke(40, 160, 70); strokeWeight(3); for (let i = 0; i < 3; i++) line(...RQ[i], ...RQ[i + 1]);
    noStroke(); fill(40, 160, 70); for (let i = 0; i < 3; i++) circle(...RQ[i], 7);
    textSize(11); text(`real: shoulder ${f0(rq.q2)}°  elbow ${f0(rq.q3)}°  wrist ${f0(rq.q4)}°`, x0 + 14, y0 + 40);
  } else { fill(SOFT); textSize(11); text('real position: no readings yet', x0 + 14, y0 + 40); }
  if (A.stage === 5) {                                                            // the handle you drag
    noStroke(); fill(90, 170, 255, MAN.drag === 'side' ? 255 : 190); circle(ox + MAN.r * s, oy - MAN.z * s, 20);
    fill(SOFT); textSize(11); text(`drag the blue dot: ${Math.round(MAN.r)} mm out, ${Math.round(MAN.z)} mm up`, x0 + 14, y0 + 56);
  }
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
  const rq = realQ();
  if (rq) { const b = radians(rq.q1); stroke(40, 160, 70); strokeWeight(3); line(cx, cy, cx + Math.sin(b) * 135, cy + Math.cos(b) * 135); noStroke(); }
  if (A.stage === 5) {
    const m = radians(MAN.yaw); fill(90, 170, 255, MAN.drag === 'top' ? 255 : 190); circle(cx + Math.sin(m) * 150, cy + Math.cos(m) * 150, 20);
    fill(SOFT); textSize(11); text(`drag the blue dot to turn the base: ${MAN.yaw.toFixed(0)}°`, x0 + 14, y0 + 40);
  }
  fill(SOFT); textSize(12); textAlign(CENTER); text('you and the laptop', cx, y0 + h - 12); textAlign(LEFT);
  if (r.fx >= 0) {
    const fx = M.mirror ? 1000 - r.fx : r.fx;
    const pa = radians(bearing(A, fx, r.fy)[0] - A.cal[0]);
    const pp = [cx + Math.sin(pa) * 170, cy + Math.cos(pa) * 170];
    fill(60, 170, 60); circle(...pp, 24); textSize(13); text('you', pp[0] + 16, pp[1] + 5);
  }
}
