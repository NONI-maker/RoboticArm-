/*
  TrackEyes - the desk arm's eyes, on the LilyGO T-Display-S3 (standing in for the head's screen).
  The computer (the Follow page, software/follow/) does the thinking: it finds your face, decides the mood,
  moves the arm, and tells this screen how to look, about 15 times a second over the USB cable:

      E <mood> <gx> <gy>|<left caption>|<right caption>
      mood: awake happy surprised sleepy asleep angry      gx, gy: where to look, -1..1 (0 0 = straight ahead)

  This sketch only draws: the tomato's eyes, blinking, gliding to where they're told, z z z while asleep.
  The head's own screen will get the same line over Wi-Fi later.

  Board:   Tools > Board > esp32 > LilyGo T-Display-S3 (or ESP32S3 Dev Module), USB CDC On Boot: Enabled
  Library: TFT_eSPI, set up for the T-Display-S3 (User_Setup_Select.h: Setup206_LilyGo_T_Display_S3.h)
  Buttons: BOOT and KEY send "btn A" / "btn B" to the computer (flip left/right, pretend wave).
*/
#include <TFT_eSPI.h>
#include <math.h>

// ---------------- the board ----------------
#define PIN_POWER 15            // must be HIGH for the screen to work on battery
#define BTN_A      0            // BOOT
#define BTN_B     14            // KEY
const int W = 320, H = 170;
TFT_eSPI tft;
TFT_eSprite spr(&tft);          // the whole screen in memory, sent in one go: no flicker
uint16_t *fb = nullptr;
#define SW(c) ((uint16_t)(((c) >> 8) | ((c) << 8)))   // sprite memory holds colours byte-swapped

// ---------------- colours (RGB565) ----------------
const uint16_t C_BG = 0xF79D, C_INK = 0x18E3, C_SHINE = 0xFFFF, C_GLOW = 0x424D, C_DIM = 0x9CB1, C_TOMATO = 0xEA25;

// ---------------- the eye, in the tomato's 240 x 240 units ----------------
const int EYE_PX = (H < W / 2) ? H : W / 2;     // each eye gets a square this big: 120 on the T-Display, 160 on the S3
const int EYE_X0 = W / 2 - EYE_PX, EYE_Y0 = (H - EYE_PX) / 2;
const int MID = 120, EYE_CY = 108;
const float LOOK_X = 58, LOOK_Y = 34;
const int INWARD = 5, LID_T = 5, ARC_R = 48;
const int SLIT_LEN = 108, SLIT_W = 28;
const float SLIT_TILT = 0.45f;
const int BROW_HALF = 54, BROW_T = 6;
const float BROW_TILT = 0.64f;
const int VEIN_X = 64, VEIN_Y = 62;
const int CAP_Y = 196;
const int Z_LEFT = 148, Z_BOTTOM = 80;

enum Shape { S_PUPIL, S_HAPPY, S_ASLEEP, S_CROSS };
struct Face { float lookX, lookY, pa, pb, cut; };
Face cur, tgt;
Shape shape = S_PUPIL;
struct EyeP {
  uint8_t shape;
  int16_t cx, cy, a, b, cutY, lidL, lidR, lineL, lineR, hx, hy;
  int32_t hA2, hB2, hAB;
  int16_t h2x, h2y; int32_t h2R2;
  int16_t gx, gy; int32_t gA2, gB2, gAB;
  int32_t rIn2, rOut2;
  int16_t acy, yLim, e1x, e1y, e2x, e2y;
  int16_t c1x, c1y, c2x, c2y; int32_t sR2;
  int16_t bx, by, bux, buy, bHalf;
  bool lid, closedLine;
};
struct VeinP { int16_t vx, vy, vd; int32_t rIn2, rOut2; bool on; };

// ---------------- what the computer says ----------------
enum Mood { AWAKE, HAPPY, SURPRISED, SLEEPY, ASLEEP, MAD };
const char *moodName[] = { "awake", "happy", "surprised", "sleepy", "asleep", "angry" };
Mood mood = AWAKE;
unsigned long moodSince = 0, lastLine = 0, nextBlink = 2500, blinkStart = 0;
bool blinking = false, problem = true;
float gazeX = 0, gazeY = 0;                       // -1..1, from the computer
char capL[16] = "", capR[16] = "";
char rxBuf[96];
uint8_t rxLen = 0;

static inline int imax(int a, int b) { return a > b ? a : b; }
static inline int rnd(float v) { return (int)lroundf(v); }

// ================================================================
//  drawing (the tomato's eye, sampled into each eye's square)
// ================================================================
void makeEye(EyeP &e, int side, float blink) {
  memset(&e, 0, sizeof e);
  e.shape = shape;
  int cx = rnd(MID + cur.lookX - side * INWARD), cy = rnd(EYE_CY + cur.lookY);
  e.cx = cx; e.cy = cy;
  if (shape == S_HAPPY || shape == S_ASLEEP) {
    e.cx = cx = rnd(MID + cur.lookX * 0.4f);
    e.cy = cy = EYE_CY + 4;
    const float span = 1.15f;
    float up = (shape == S_HAPPY) ? -1 : 1;
    e.acy = (int16_t)rnd(cy - up * ARC_R * 0.45f);
    e.rIn2 = (int32_t)(ARC_R - LID_T) * (ARC_R - LID_T);
    e.rOut2 = (int32_t)(ARC_R + LID_T) * (ARC_R + LID_T);
    e.yLim = (int16_t)rnd(e.acy + up * ARC_R * cosf(span));
    e.e1x = (int16_t)rnd(cx - ARC_R * sinf(span)); e.e2x = (int16_t)rnd(cx + ARC_R * sinf(span));
    e.e1y = e.e2y = e.yLim;
    return;
  }
  if (shape == S_CROSS) {
    e.cx = cx = rnd(MID + cur.lookX * 0.3f + side * 6);
    e.cy = cy = EYE_CY + 6;
    float ux = cosf(SLIT_TILT), uy = sinf(SLIT_TILT) * -side;
    float nx = -uy, ny = ux;
    float half = SLIT_LEN * 0.5f, t = SLIT_W * 0.5f;
    float R = (half * half + t * t) / (2 * t), d = R - t;
    e.c1x = (int16_t)rnd(cx + nx * d); e.c1y = (int16_t)rnd(cy + ny * d);
    e.c2x = (int16_t)rnd(cx - nx * d); e.c2y = (int16_t)rnd(cy - ny * d);
    e.sR2 = (int32_t)rnd(R * R);
    float bxu = cosf(BROW_TILT), byu = sinf(BROW_TILT) * -side;
    e.bx = (int16_t)(cx + side * 6); e.by = (int16_t)(cy - 41);
    e.bux = (int16_t)rnd(bxu * 256); e.buy = (int16_t)rnd(byu * 256); e.bHalf = BROW_HALF;
    return;
  }
  float a = cur.pa, b = cur.pb * (1.0f - blink);
  e.a = (int16_t)rnd(a); e.b = (int16_t)rnd(b);
  if (blink > 0.82f || e.b < 4) {
    e.closedLine = true;
    e.lineL = (int16_t)rnd(cx - a * 1.05f); e.lineR = (int16_t)rnd(cx + a * 1.05f);
    return;
  }
  e.cutY = (int16_t)rnd(cy - b + cur.cut * 2 * b);
  e.lid = cur.cut > 0.03f;
  e.lidL = (int16_t)rnd(cx - a * 1.18f); e.lidR = (int16_t)rnd(cx + a * 1.18f);
  if (b > 12) {
    int ha = imax(3, rnd(a * 0.30f)), hb = imax(3, rnd(b * 0.27f));
    e.hx = (int16_t)rnd(cx - a * 0.34f); e.hy = (int16_t)rnd(cy - b * 0.36f);
    e.hA2 = (int32_t)ha * ha; e.hB2 = (int32_t)hb * hb; e.hAB = e.hA2 * e.hB2;
    int r2 = imax(2, rnd(a * 0.12f));
    e.h2x = (int16_t)rnd(cx + a * 0.42f); e.h2y = (int16_t)rnd(cy + b * 0.14f);
    e.h2R2 = (int32_t)r2 * r2;
    int ga = imax(3, rnd(a * 0.54f)), gb = imax(2, rnd(b * 0.21f));
    e.gx = (int16_t)cx; e.gy = (int16_t)rnd(cy + b * 0.66f);
    e.gA2 = (int32_t)ga * ga; e.gB2 = (int32_t)gb * gb; e.gAB = e.gA2 * e.gB2;
  }
}

void makeVein(VeinP &v, int side, unsigned long rt) {
  memset(&v, 0, sizeof v);
  if (shape != S_CROSS || side < 0) return;
  bool big = (rt / 320) % 2;
  v.on = true; v.vx = VEIN_X; v.vy = VEIN_Y; v.vd = big ? 15 : 13;
  int r = big ? 13 : 11;
  v.rIn2 = (int32_t)(r - 3) * (r - 3); v.rOut2 = (int32_t)(r + 2) * (r + 2);
}

static inline bool veinHit(const VeinP &v, int x, int y) {
  if (!v.on) return false;
  for (int qx = -1; qx <= 1; qx += 2)
    for (int qy = -1; qy <= 1; qy += 2) {
      int dx = x - (v.vx + qx * v.vd), dy = y - (v.vy + qy * v.vd);
      if (dx * qx > 0 || dy * qy > 0) continue;
      int32_t d2 = (int32_t)dx * dx + (int32_t)dy * dy;
      if (d2 >= v.rIn2 && d2 <= v.rOut2) return true;
    }
  return false;
}

static inline bool inkLine(int x, int y, int l, int r, int ly) {
  int dy = y - ly;
  if (dy < -LID_T || dy > LID_T) return false;
  if (x >= l && x <= r) return true;
  int dx = x < l ? x - l : x - r;
  return dx * dx + dy * dy <= LID_T * LID_T;
}

static inline uint16_t eyeShade(const EyeP &e, int x, int y) {
  int dx = x - e.cx, dy = y - e.cy;
  switch (e.shape) {
    case S_HAPPY: case S_ASLEEP: {
      int32_t ay = y - e.acy, d2 = (int32_t)dx * dx + ay * ay;
      bool inSpan = (e.shape == S_HAPPY) ? y <= e.yLim : y >= e.yLim;
      if (inSpan && d2 >= e.rIn2 && d2 <= e.rOut2) return C_INK;
      int32_t q1 = (int32_t)(x - e.e1x) * (x - e.e1x) + (int32_t)(y - e.e1y) * (y - e.e1y);
      int32_t q2 = (int32_t)(x - e.e2x) * (x - e.e2x) + (int32_t)(y - e.e2y) * (y - e.e2y);
      return (q1 <= LID_T * LID_T || q2 <= LID_T * LID_T) ? C_INK : C_BG;
    }
    case S_CROSS: {
      int32_t a1 = (int32_t)(x - e.c1x) * (x - e.c1x) + (int32_t)(y - e.c1y) * (y - e.c1y);
      int32_t a2 = (int32_t)(x - e.c2x) * (x - e.c2x) + (int32_t)(y - e.c2y) * (y - e.c2y);
      if (a1 <= e.sR2 && a2 <= e.sR2) return C_INK;
      int32_t bx = x - e.bx, by = y - e.by;
      int32_t along = (bx * e.bux + by * e.buy) / 256, across = (-bx * e.buy + by * e.bux) / 256;
      if (along > e.bHalf) along -= e.bHalf; else if (along < -e.bHalf) along += e.bHalf; else along = 0;
      return along * along + across * across <= BROW_T * BROW_T ? C_INK : C_BG;
    }
    default: break;
  }
  if (e.closedLine) return inkLine(x, y, e.lineL, e.lineR, e.cy) ? C_INK : C_BG;
  if (e.lid && inkLine(x, y, e.lidL, e.lidR, e.cutY)) return C_INK;
  if (y < e.cutY || dy < -e.b || dy > e.b) return C_BG;
  int32_t ar = e.a + (e.a * dy) / (9 * imax(e.b, 1));
  if (ar < 1) return C_BG;
  int32_t b2 = (int32_t)e.b * e.b;
  if ((int32_t)dx * dx * b2 + (int32_t)dy * dy * ar * ar > ar * ar * b2) return C_BG;
  if (e.hAB) {
    int32_t hx = x - e.hx, hy = y - e.hy;
    if (hx * hx * e.hB2 + hy * hy * e.hA2 <= e.hAB) return C_SHINE;
    int32_t sx = x - e.h2x, sy = y - e.h2y;
    if (sx * sx + sy * sy <= e.h2R2) return C_SHINE;
    int32_t gx = x - e.gx, gy = y - e.gy;
    if (gx * gx * e.gB2 + gy * gy * e.gA2 <= e.gAB) return C_GLOW;
  }
  return C_INK;
}

void paintEye(int side, const EyeP &e, const VeinP &v) {
  int x0 = side < 0 ? EYE_X0 : EYE_X0 + EYE_PX;
  for (int py = 0; py < EYE_PX; py++) {
    uint16_t *row = fb + (EYE_Y0 + py) * W + x0;
    int ey = py * 240 / EYE_PX;
    for (int px = 0; px < EYE_PX; px++) {
      int ex = px * 240 / EYE_PX;
      row[px] = SW(veinHit(v, ex, ey) ? C_TOMATO : eyeShade(e, ex, ey));
    }
  }
}

void caption(int side, const char *t, uint16_t col) {
  if (!t || !t[0]) return;
  int cx = (side < 0 ? EYE_X0 : EYE_X0 + EYE_PX) + EYE_PX / 2, y = EYE_Y0 + CAP_Y * EYE_PX / 240;
  spr.setTextDatum(TC_DATUM);
  spr.setTextColor(col);
  spr.drawString(t, cx, y, 2);
}


void drawFace(float blink, unsigned long now) {
  EyeP e; VeinP v;
  for (int side = -1; side <= 1; side += 2) {
    makeEye(e, side, blink);
    makeVein(v, side, now);
    paintEye(side, e, v);
  }
  const char *l = capL, *r = capR;
  uint16_t col = C_INK;
  if (problem) { l = "waiting"; r = "for computer"; col = C_DIM; }
  caption(-1, l, col); caption(1, r, col);
  if (mood == ASLEEP && now - moodSince > 1500) {           // z z z over the right eye
    for (int i = 0; i < 3; i++) {
      float p = ((now / 40 + i * 33) % 100) / 100.0f;
      int sz = 1 + (p > 0.35f) + (p > 0.7f);
      int zx = EYE_X0 + EYE_PX + (Z_LEFT + rnd(p * 24)) * EYE_PX / 240;
      int zy = EYE_Y0 + rnd(Z_BOTTOM - 10 - p * 34) * EYE_PX / 240;
      spr.drawChar(zx, zy, 'z', C_DIM, C_DIM, sz);
    }
  }
  spr.pushSprite(0, 0);
}


void handleLine(char *s) {
  if (s[0] != 'E' || s[1] != ' ') return;
  char *bar1 = strchr(s, '|');
  char *bar2 = bar1 ? strchr(bar1 + 1, '|') : nullptr;
  if (!bar1 || !bar2) return;                      // a garbled line: skip it
  *bar1 = 0; *bar2 = 0;
  char name[12]; float gx, gy;
  if (sscanf(s + 2, "%11s %f %f", name, &gx, &gy) != 3) return;
  for (int i = 0; i < 6; i++)
    if (!strcmp(name, moodName[i])) { if (mood != (Mood)i) { mood = (Mood)i; moodSince = millis(); } break; }
  gazeX = constrain(gx, -1.0f, 1.0f); gazeY = constrain(gy, -1.0f, 1.0f);
  strncpy(capL, bar1 + 1, sizeof capL - 1); capL[sizeof capL - 1] = 0;
  strncpy(capR, bar2 + 1, sizeof capR - 1); capR[sizeof capR - 1] = 0;
  lastLine = millis();
}

void pollSerial() {
  while (Serial.available()) {
    char c = (char)Serial.read();
    if (c == '\n' || c == '\r') { if (rxLen) { rxBuf[rxLen] = 0; handleLine(rxBuf); rxLen = 0; } }
    else if (rxLen < sizeof(rxBuf) - 1) rxBuf[rxLen++] = c;
    else rxLen = 0;
  }
}

void pollButtons() {
  static bool aWas = false, bWas = false;
  bool a = digitalRead(BTN_A) == LOW, b = digitalRead(BTN_B) == LOW;
  if (a && !aWas) Serial.println("btn A");
  if (b && !bWas) Serial.println("btn B");
  aWas = a; bWas = b;
}

void moodTargets() {
  tgt.pa = 50; tgt.pb = 56; tgt.cut = 0;
  shape = S_PUPIL;
  switch (mood) {
    case HAPPY:     shape = S_HAPPY; break;
    case SURPRISED: tgt.pa = 32; tgt.pb = 36; break;
    case SLEEPY:    tgt.cut = 0.5f; break;
    case ASLEEP:    shape = S_ASLEEP; break;
    case MAD:       shape = S_CROSS; break;
    default: break;
  }
  if (problem && mood != ASLEEP) { tgt.pa = 40; tgt.pb = 46; }      // no computer: smaller, unsure pupils
  tgt.lookX = gazeX * LOOK_X; tgt.lookY = gazeY * LOOK_Y;
  if (problem) tgt.lookY = fmaxf(tgt.lookY, 10);                     // a little downcast
  if (mood == MAD) { tgt.lookX += 4.0f * sinf(millis() / 45.0f); tgt.lookY += 1.5f * sinf(millis() / 33.0f); }   // huffing
  if (problem || capL[0] || capR[0]) tgt.lookY = fminf(tgt.lookY, 0);  // keep the pupils clear of the text
}

void tween(float dt) {
  float k = 1.0f - expf(-dt / 0.09f), kl = 1.0f - expf(-dt / 0.07f);
  float *c = &cur.pa, *g = &tgt.pa;
  for (int i = 0; i < 3; i++) { c[i] += (g[i] - c[i]) * k; if (fabsf(g[i] - c[i]) < 0.02f) c[i] = g[i]; }
  cur.lookX += (tgt.lookX - cur.lookX) * kl; cur.lookY += (tgt.lookY - cur.lookY) * kl;
  if (fabsf(tgt.lookX - cur.lookX) < 0.2f) cur.lookX = tgt.lookX;
  if (fabsf(tgt.lookY - cur.lookY) < 0.2f) cur.lookY = tgt.lookY;
}

float blinkAmount(unsigned long now) {
  bool canBlink = shape == S_PUPIL && (mood == AWAKE || mood == SURPRISED || mood == SLEEPY);
  if (!blinking && canBlink && now >= nextBlink) { blinking = true; blinkStart = now; }
  if (!blinking) return 0;
  unsigned long dur = (mood == SLEEPY) ? 600 : 220;
  float p = (now - blinkStart) / (float)dur;
  if (p >= 1) {
    blinking = false;
    if (mood == SLEEPY) nextBlink = now + random(1500, 3500);
    else if (random(5) == 0) nextBlink = now + 250;
    else nextBlink = now + random(1800, 5500);
    return 0;
  }
  return p < 0.5f ? p * 2 : (1 - p) * 2;
}

// ================================================================
void setup() {
  pinMode(PIN_POWER, OUTPUT); digitalWrite(PIN_POWER, HIGH);
  pinMode(BTN_A, INPUT_PULLUP);
  pinMode(BTN_B, INPUT_PULLUP);
  Serial.begin(115200);
  tft.init();
  tft.setRotation(1);                           // landscape, USB-C on the left
  tft.fillScreen(C_BG);
  spr.setColorDepth(16);
  fb = (uint16_t *)spr.createSprite(W, H);
  if (!fb) { tft.setTextColor(C_INK, C_BG); tft.drawString("out of memory", 10, 10, 4); while (true) delay(1000); }
  spr.fillSprite(C_BG);
  spr.setTextColor(C_INK);
  spr.setTextDatum(MC_DATUM);
  spr.drawString("hi", W / 4, H / 2, 4);
  spr.drawString("Jin!", 3 * W / 4, H / 2, 4);
  spr.pushSprite(0, 0);
  delay(1200);
  spr.fillSprite(C_BG);
  randomSeed(esp_random());
  moodTargets();
  cur = tgt;
  cur.pb = 2;                                   // the pupils start as a line and open by themselves
  Serial.println("hello from the T-Display");
}

void loop() {
  pollSerial();
  pollButtons();
  unsigned long now = millis();
  static unsigned long lastFrame = 0, lastHello = 0;
  if (now - lastHello > 3000) { lastHello = now; if (problem) Serial.println("hello from the T-Display"); }   // until the computer answers
  if (now - lastFrame < 33) return;             // about 30 frames a second
  float dt = fminf((now - lastFrame) / 1000.0f, 0.05f);
  lastFrame = now;
  problem = !lastLine || now - lastLine > 2000;
  moodTargets();
  tween(dt);
  drawFace(blinkAmount(now), now);
}
