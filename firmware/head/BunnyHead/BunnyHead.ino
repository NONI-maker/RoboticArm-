/*
  BunnyHead: the Bunny Arm head (XIAO ESP32S3 or XIAO ESP32-C5 + 2.0in GMT020-02 ST7789 screen + 2 MG90S).
  Same wiring on both boards: the pins are named by the XIAO pads (D0, D1 ...), so nothing changes when you swap boards.

  What it does
    - Draws the dot-matrix bunny face (same faces as the 3D viewer), with blinking and gaze.
    - Drives the ear/gripper servo (D4) and the J5 roll servo (D5), smoothly and inside limits.
    - Takes text commands over USB serial (115200), one per line, and the same lines over Bluetooth LE
      (name "BunnyHead", Nordic UART service). Optional: the same lines over Wi-Fi (UDP), off unless WIFI_SSID is set.
    - Camera control: the Follow page (Chrome, Web Bluetooth) sends "E <mood> <gx> <gy>" about 15 times a second.
      The eyes look where it says; when the mood changes, the face and the ears change with it (J5 roll never moves).
      No line for 2 s: the eyes wander on their own and the ears relax.

  Wiring (see the Head wiring page)
    Screen: SCL->D8  SDA->D10  RES->D3  DC->D0  CS->D1  VCC->3V3  GND->GND
    Ear servo yellow -> D4, roll servo yellow -> D5 (through the head lead). Servo red/brown -> LM2596 5 V / GND.

  Arduino IDE
    Board: "XIAO_ESP32S3" (PSRAM: OPI PSRAM) or "XIAO_ESP32C5" (PSRAM: Enabled if offered).  esp32 by Espressif 3.3.5 or newer.
    Tools > USB CDC On Boot: Enabled.
    Libraries (Library Manager): "Adafruit ST7735 and ST7789 Library", "Adafruit GFX Library". Servos use the built-in LEDC, no servo library.

  Commands (send with a newline)
    FACE <name>        idle happy hello curious sleepy surprised sad focus wink angry love
    EMOTE <name>       face + ears + roll together: hello happy curious surprised sad sleepy love
    EMOTE <name> still the same, face and ears only: J5 roll stays put (the Follow page's demo uses this)
    EARS <deg>         ear spread, 0 (closed) .. EAR_MAX
    ROLL <deg>         head roll inside its safe range (0 = straight)
    LOOK <gx> <gy>     where the eyes look, -1..1 each (LOOK off = wander on its own)
    CENTER             ears closed, roll straight, face idle
    STATUS             prints the current state
    PING               answers "pong ..." (the Follow page uses it to show the head is there)
    SERVO ROLL|EARS <servo deg>   step one servo to a raw angle (0..180), ignoring the safe range: for finding its ends
    RANGE              prints the head's safe range: "range roll <min> <straight> <max> ears <closed> <widest>" (servo deg)
    RANGE ROLL <min> <straight> <max>   saves J5's safe range on the head (servo deg; min and max on either side of straight)
    RANGE EARS <closed> <widest>        saves the ears' range on the head (servo deg)
    RANGE RESET        back to the defaults below
    Arm Doctor's Move tab has buttons for SERVO and RANGE (Head safe range). Saved ranges stay on the head through power-offs.
    E <mood> <gx> <gy>|...   the Follow page's line: mood awake/happy/surprised/sleepy/asleep/angry + gaze

  Bluetooth (Nordic UART service, so phone apps like nRF Connect can talk to it too)
    service 6E400001-B5A3-F393-E0A9-E50E24DCCA9E
    RX  6E400002-...  write lines here (newline-terminated; long lines may arrive in pieces)
    TX  6E400003-...  answers come back here as notifications, newline-terminated
*/
#include <SPI.h>
#include <Adafruit_GFX.h>
#include <Adafruit_ST7789.h>
#include <WiFi.h>
#include <WiFiUdp.h>
#include <BLEDevice.h>
#include <BLEServer.h>
#include <BLEUtils.h>
#if defined(CONFIG_BLUEDROID_ENABLED)
#include <BLE2902.h>
#endif
#include <math.h>
#include <Preferences.h>
#include <esp_system.h>

// ---------------- pins, by XIAO pad name (S3: GPIO 7 9 4 1 2 5 6 / C5: GPIO 8 10 7 1 0 23 24) ----------------
#define TFT_SCLK  D8
#define TFT_MOSI  D10
#define TFT_RST   D3
#define TFT_DC    D0
#define TFT_CS    D1
#define EAR_PIN   D4
#define ROLL_PIN  D5

// ---------------- screen ----------------
#define TFT_ROTATION 1        // 1 or 3: landscape. Use the other one if the face is upside down.
#define TFT_INVERT   true     // IPS panels usually need this; set false if colours look like a photo negative.

// ---------------- servo calibration: defaults. Set the real ones from Arm Doctor (Move > Head safe range);
//                  they're saved on the head (RANGE commands) and replace these at boot ----------------
const float DEF_EAR_ZERO = 90;  // servo angle (deg) with the ears/jaws closed
const float DEF_EAR_WIDE = 115; // servo angle at the widest spread (25 deg open)
const float DEF_ROLL_MIN = 30, DEF_ROLL_ZERO = 90, DEF_ROLL_MAX = 150;   // servo angles: one end, straight, the other end
const float ROLL_DIR   = 1;    // +1 or -1: which way positive roll turns
float EAR_ZERO, EAR_DIR, EAR_MAX, ROLL_ZERO, ROLL_MIN, ROLL_MAX;          // in use (from the saved range)
float rawEar = -1, rawRoll = -1;                                          // SERVO jog: where the servo is now (raw angle), or -1
float rawEarGoal = -1, rawRollGoal = -1;                                  // SERVO jog: where it's going (eased, not a jump)
const float JOG_SPEED = 60;                                               // deg per second for SERVO jogs: a jump pulls a current spike that can brown out the head
Preferences prefs;
String fmt(const char *f, ...);
const float EAR_SPEED  = 160;  // deg per second
const float ROLL_SPEED = 90;

// ---------------- camera control: ears for each mood (deg, 0 closed .. EAR_MAX) ----------------
const float EAR_REST      = 8;     // awake: relaxed
const float EAR_HAPPY     = 18;    // happy: up (after the happy wiggle)
const float EAR_SLEEPY    = 3;     // sleepy: drooping
const float EAR_SLOW      = 40;    // deg per second when drooping to sleep
const unsigned long LINK_TIMEOUT = 2000;   // ms without an E line: eyes wander, ears rest
const char *BLE_NAME = "BunnyHead";

// ---------------- optional Wi-Fi: leave empty to stay USB-only. Don't commit a real password to git. ----------------
const char *WIFI_SSID = "";
const char *WIFI_PASS = "";
const uint16_t UDP_PORT = 4210;

// =====================================================================================
Adafruit_ST7789 tft(&SPI, TFT_CS, TFT_DC, TFT_RST);
GFXcanvas16 *cv = nullptr;
WiFiUDP udp;
bool wifiOn = false;


const int SW = 320, SH = 240, NW = 48, NH = 36;
const float CELL = 320.0f / NW;            // 6.67 px per dot
#if defined(CONFIG_IDF_TARGET_ESP32S3)
const int SS_N = 3;                        // 3x3 samples per dot (the S3 has a hardware FPU)
#else
const int SS_N = 2;                        // 2x2 on the C5: same look, much less floating-point work
#endif
const uint16_t C_WHITE = 0xFFFF, C_PINK = 0xFBF3, C_RED = 0xF9C6, C_BLACK = 0x0000, C_DIM = 0x18C3;

// ---------------- the face scene: simple shapes in the viewer's 48 x 36 grid units ----------------
enum PT : uint8_t { P_ELL, P_CAP, P_TRI, P_HEART };
struct Prim { PT t; float a, b, c, d, e, f; uint16_t col; float x0, y0, x1, y1; };   // x0..y1: bounding box, to skip far shapes fast
Prim prims[96]; int np = 0;
void box(float x0, float y0, float x1, float y1) { Prim &q = prims[np - 1]; q.x0 = x0; q.y0 = y0; q.x1 = x1; q.y1 = y1; }

void ell(float x, float y, float rx, float ry, uint16_t col) { if (ry > 0.2f && rx > 0.2f && np < 96) { prims[np++] = {P_ELL, x, y, rx, ry, 0, 0, col}; box(x - rx, y - ry, x + rx, y + ry); } }
void cap(float x1, float y1, float x2, float y2, float w, uint16_t col) { if (np < 96) { float r = w * 0.5f; prims[np++] = {P_CAP, x1, y1, x2, y2, r, 0, col};
  box(fminf(x1, x2) - r, fminf(y1, y2) - r, fmaxf(x1, x2) + r, fmaxf(y1, y2) + r); } }
void tri(float x1, float y1, float x2, float y2, float x3, float y3, uint16_t col) { if (np < 96) { prims[np++] = {P_TRI, x1, y1, x2, y2, x3, y3, col};
  box(fminf(x1, fminf(x2, x3)), fminf(y1, fminf(y2, y3)), fmaxf(x1, fmaxf(x2, x3)), fmaxf(y1, fmaxf(y2, y3))); } }
void heart(float x, float y, float s, uint16_t col) { if (np < 96) { prims[np++] = {P_HEART, x, y, s, 0, 0, 0, col}; box(x - 1.6f * s, y - 1.8f * s, x + 1.6f * s, y + 1.6f * s); } }
void quad(float x0, float y0, float cx, float cy, float x1, float y1, float w, uint16_t col) {   // quadratic curve as 8 strokes
  float px = x0, py = y0;
  for (int i = 1; i <= 8; i++) { float t = i / 8.0f, u = 1 - t;
    float qx = u * u * x0 + 2 * u * t * cx + t * t * x1, qy = u * u * y0 + 2 * u * t * cy + t * t * y1;
    cap(px, py, qx, qy, w, col); px = qx; py = qy; }
}
void poly(const float *p, int n, float w, uint16_t col) { for (int i = 0; i < n - 1; i++) cap(p[2*i], p[2*i+1], p[2*i+2], p[2*i+3], w, col); }

static float segDist2(float px, float py, float ax, float ay, float bx, float by) {
  float vx = bx - ax, vy = by - ay, wx = px - ax, wy = py - ay, l = vx * vx + vy * vy;
  float t = l > 0 ? (wx * vx + wy * vy) / l : 0; t = t < 0 ? 0 : (t > 1 ? 1 : t);
  float dx = wx - t * vx, dy = wy - t * vy; return dx * dx + dy * dy;
}
static bool inTri(float px, float py, const Prim &q) {
  float d1 = (px - q.c) * (q.b - q.d) - (q.a - q.c) * (py - q.d);
  float d2 = (px - q.e) * (q.d - q.f) - (q.c - q.e) * (py - q.f);
  float d3 = (px - q.a) * (q.f - q.b) - (q.e - q.a) * (py - q.b);
  bool neg = d1 < 0 || d2 < 0 || d3 < 0, pos = d1 > 0 || d2 > 0 || d3 > 0; return !(neg && pos);
}
static bool hit(const Prim &q, float x, float y) {
  switch (q.t) {
    case P_ELL: { float u = (x - q.a) / q.c, v = (y - q.b) / q.d; return u * u + v * v <= 1; }
    case P_CAP: return segDist2(x, y, q.a, q.b, q.c, q.d) <= q.e * q.e;
    case P_TRI: return inTri(x, y, q);
    case P_HEART: { float u = (x - q.a) / (q.c * 1.25f), v = -(y - q.b + q.c * 0.15f) / (q.c * 1.25f);
                    float k = u * u + v * v - 1; return k * k * k - u * u * v * v * v <= 0; }
  }
  return false;
}

// ---------------- state ----------------
enum Face { F_IDLE, F_HAPPY, F_HELLO, F_CURIOUS, F_SLEEPY, F_SURPRISED, F_SAD, F_FOCUS, F_WINK, F_ANGRY, F_LOVE, F_COUNT };
const char *FACE_NAMES[F_COUNT] = {"idle", "happy", "hello", "curious", "sleepy", "surprised", "sad", "focus", "wink", "angry", "love"};
Face face = F_IDLE, baseFace = F_IDLE;
float lookX = 0, lookY = 0, lookTX = 0, lookTY = 0; bool lookFixed = false;
unsigned long nextBlink = 1500;

float earNow = 0, earGoal = 0, rollNow = 0, rollGoal = 0;      // in "joint" degrees (ear spread, roll offset)

struct Emote { const char *name; Face face; unsigned long dur, rin; };
const Emote EMOTES[] = { {"hello", F_HELLO, 2600, 380}, {"happy", F_HAPPY, 2600, 380}, {"curious", F_CURIOUS, 3000, 380},
  {"surprised", F_SURPRISED, 2000, 110}, {"sad", F_SAD, 3400, 380}, {"sleepy", F_SLEEPY, 4200, 900}, {"love", F_LOVE, 3400, 380} };
int emote = -1; unsigned long emoteT0 = 0; float emBaseEar = 0, emBaseRoll = 0;
bool emRoll = true;                    // false: this emote leaves J5 alone (the camera's emotes)
float earSpeed = EAR_SPEED;
String camMood = ""; unsigned long lastE = 0; bool camLink = false;   // the camera's last mood, and when its last line came

// ---------------- the faces (ported from the viewer's paint()) ----------------
void buildFace(unsigned long t) {
  np = 0;
  const float s = t / 1000.0f, L = 13.5f, R = 30.5f, EY = 18;
  if (t > nextBlink + 160) nextBlink = t + 2600 + random(2600);
  float blink = t > nextBlink ? 1 - fabsf((float)(t - nextBlink) / 80.0f - 1) : 0; if (blink < 0) blink = 0;
  const float lkx = lookX * 2.2f, lky = lookY * 1.6f;
  // whiskers + nose on every face
  const float wh[3][2] = {{-1.6f, -2.6f}, {0, 0}, {1.6f, 2.6f}};
  for (int d = -1; d <= 1; d += 2) for (auto &w : wh) cap(22 + d * 7.5f, 28 + w[0] * 0.6f, 22 + d * 16, 28 + w[1], 0.9f, C_WHITE);
  tri(19.6f, 25.2f, 24.4f, 25.2f, 22, 27.8f, C_PINK);
  auto omega = [&]() { quad(22, 28, 20.8f, 31, 19, 29.6f, 1, C_WHITE); quad(22, 28, 23.2f, 31, 25, 29.6f, 1, C_WHITE); };
  auto blush = [&]() { ell(L - 3, 25, 3, 1.4f, C_PINK); ell(R + 3, 25, 3, 1.4f, C_PINK); };
  auto happyEyes = [&]() { for (float x : {L, R}) quad(x - 4.5f, EY + 2, x, EY - 6, x + 4.5f, EY + 2, 2.2f, C_WHITE); };
  switch (face) {
    case F_HAPPY: case F_HELLO:
      happyEyes(); blush();
      { // open smile: filled by stacking strokes under the curve
        for (float k = 0; k <= 1.0f; k += 0.25f) quad(18.5f + k, 29.5f, 22, 36 - k * 5, 25.5f - k, 29.5f, 1.2f, C_PINK);
        cap(18.5f, 29.5f, 25.5f, 29.5f, 1.0f, C_PINK); }
      break;
    case F_CURIOUS: {
      ell(L, EY, 4.6f, 6.2f * (1 - blink), C_WHITE); ell(R, EY + 1, 3.6f, 3.2f * (1 - blink), C_WHITE);
      float px = sinf(s * 2.2f) * 2; ell(L + px, EY, 1.9f, 1.9f, C_BLACK); ell(R + px, EY + 1, 1.5f, 1.5f, C_BLACK);
      omega();
      float qy = sinf(s * 3);   // little question mark
      quad(33, 4 + qy, 35.5f, 1 + qy, 37, 4.5f + qy, 1.1f, C_WHITE); quad(37, 4.5f + qy, 36.5f, 6.5f + qy, 35, 7 + qy, 1.1f, C_WHITE);
      ell(35, 9.6f + qy, 0.7f, 0.7f, C_WHITE); break; }
    case F_SLEEPY:
      for (float x : {L, R}) quad(x - 4, EY, x, EY + 3.5f, x + 4, EY, 1.6f, C_WHITE);
      ell(22, 30.2f, 1.4f, 1 + 0.4f * sinf(s * 2), C_WHITE);
      for (int i = 0; i < 3; i++) { float k = fmodf(s * 0.5f + i / 3.0f, 1.0f); if (k > 0.8f) continue;
        float zx = 30 + k * 6, zy = 13 - k * 8, z = (5 + i) * 0.55f;
        const float zz[8] = {zx, zy - z, zx + z, zy - z, zx, zy, zx + z, zy}; poly(zz, 4, 0.8f, C_WHITE); }
      break;
    case F_SURPRISED:
      for (float x : {L, R}) { ell(x, EY, 5.6f, 5.6f, C_WHITE); ell(x, EY, 1.6f, 1.6f, C_BLACK); }
      ell(22, 31.2f, 2.4f, 2.9f, C_WHITE); ell(22, 31.2f, 1.2f, 1.7f, C_BLACK); break;
    case F_SAD:
      for (int i = 0; i < 2; i++) { float x = i ? R : L, d = i ? 1 : -1;
        ell(x, EY + 1, 4.2f, 5 * (1 - blink), C_WHITE); ell(x + lkx * 0.4f, EY + 2.5f, 1.7f, 1.7f, C_BLACK);
        tri(x - 6, EY - 6, x + 6, EY - 6, x + d * 6, EY - 1.5f, C_BLACK); }
      quad(19.5f, 31, 22, 28.6f, 24.5f, 31, 1, C_WHITE);
      { float k = fmodf(s * 0.7f, 1.0f); ell(L - 2, EY + 6 + k * 12, 1.1f, 1.6f, C_PINK); } break;
    case F_FOCUS:
      for (float x : {L, R}) { ell(x, EY + 1, 4.6f, 2.4f * (1 - blink) + 0.6f, C_WHITE); ell(x + lkx * 0.8f, EY + 1.4f, 1.3f, 1.3f, C_BLACK); }
      cap(22, 4, 22, 8, 0.8f, C_PINK); cap(20, 6, 24, 6, 0.8f, C_PINK); cap(20, 29.6f, 24, 29.6f, 1, C_WHITE); break;
    case F_WINK:
      quad(L - 4.5f, EY + 2, L, EY - 6, L + 4.5f, EY + 2, 2.2f, C_WHITE);
      ell(R, EY, 4.2f, 5.4f, C_WHITE); ell(R + lkx, EY + lky, 1.8f, 1.8f, C_BLACK); blush(); omega(); break;
    case F_ANGRY: {
      float sh = sinf(s * 60) * 0.5f;
      for (int i = 0; i < 2; i++) { float x = i ? R : L, d = i ? -1 : 1;
        ell(x + sh, EY + 1.5f, 4.4f, 4.6f, C_WHITE); ell(x + sh + lkx * 0.5f, EY + 2.2f, 1.9f, 1.9f, C_RED);
        tri(x - 6, EY - 6, x + 6, EY - 6, x + d * 6, EY + 0.5f, C_BLACK); tri(x - 6, EY - 6, x + d * 6, EY + 0.5f, x - d * 6, EY - 4, C_BLACK);
        cap(x - d * 5.5f + sh, EY - 4.5f, x + d * 5 + sh, EY - 0.8f, 1.8f, C_WHITE); }
      float zz[14]; for (int i = 0; i <= 6; i++) { zz[2*i] = 17.5f + i * 1.5f; zz[2*i+1] = (i % 2) ? 29.4f : 31; } poly(zz, 7, 1.2f, C_WHITE);
      if (sinf(s * 9) > -0.2f) { const float cx = 35, cy = 8;   // anger mark
        const float m1[6] = {cx-3,cy-1, cx-1,cy-1, cx-1,cy-3}, m2[6] = {cx+1,cy-3, cx+1,cy-1, cx+3,cy-1},
                    m3[6] = {cx-3,cy+1, cx-1,cy+1, cx-1,cy+3}, m4[6] = {cx+1,cy+3, cx+1,cy+1, cx+3,cy+1};
        poly(m1, 3, 1.3f, C_RED); poly(m2, 3, 1.3f, C_RED); poly(m3, 3, 1.3f, C_RED); poly(m4, 3, 1.3f, C_RED); }
      break; }
    case F_LOVE: { float p = 1 + 0.18f * sinf(s * 9); heart(L, EY, 4.2f * p, C_PINK); heart(R, EY, 4.2f * p, C_PINK); blush(); omega(); break; }
    default:
      for (float x : {L, R}) { float ry = 5.4f * (1 - blink); ell(x, EY, 4.2f, ry, C_WHITE); if (ry > 2) ell(x + lkx, EY + lky, 1.8f, 1.8f, C_BLACK); }
      omega();
  }
}

// ---------------- draw: sample each dot 3x3, last shape wins, dot size follows coverage ----------------
void drawFace() {
  cv->fillScreen(C_BLACK);
  float off[3]; for (int i = 0; i < SS_N; i++) off[i] = (i + 0.5f) / SS_N - 0.5f;
  const int NS = SS_N * SS_N, LIT_MIN = (NS + 2) / 3, LIT_BIG = (NS * 3 + 3) / 4;
  for (int gy = 0; gy < NH; gy++) for (int gx = 0; gx < NW; gx++) {
    int lit = 0; uint32_t rs = 0, gs = 0, bs = 0;
    for (int iy = 0; iy < SS_N; iy++) for (int ix = 0; ix < SS_N; ix++) {
      float x = gx + 0.5f + off[ix] - 2.0f, y = gy + 0.5f + off[iy] + 4.5f;   // the viewer draws with translate(2, -4.5)
      uint16_t c = C_BLACK;
      for (int i = 0; i < np; i++) { const Prim &q = prims[i]; if (x >= q.x0 && x <= q.x1 && y >= q.y0 && y <= q.y1 && hit(q, x, y)) c = q.col; }
      if (c != C_BLACK) { lit++; rs += c >> 11; gs += (c >> 5) & 63; bs += c & 31; }
    }
    int px = (int)((gx + 0.5f) * CELL), py = (int)((gy + 0.5f) * CELL);
    if (lit >= LIT_MIN) {
      uint16_t col = ((rs / lit) << 11) | ((gs / lit) << 5) | (bs / lit);
      cv->fillCircle(px, py, lit >= LIT_BIG ? 3 : 2, col);
    } else cv->fillCircle(px, py, 1, C_DIM);
  }
  tft.drawRGBBitmap(0, 0, cv->getBuffer(), SW, SH);
}

// ---------------- servos ----------------
float clampf(float v, float lo, float hi) { return v < lo ? lo : (v > hi ? hi : v); }
// 50 Hz servo pulses straight from the LEDC hardware: 0 deg = 500 us, 180 deg = 2400 us
const uint32_t SERVO_HZ = 50, SERVO_BITS = 14;
void servoAngle(int pin, float deg) {
  float us = 500 + clampf(deg, 0, 180) / 180.0f * 1900;
  ledcWrite(pin, (uint32_t)(us / 20000.0f * ((1 << SERVO_BITS) - 1)));
}
void writeServos() {
  servoAngle(EAR_PIN, rawEar >= 0 ? rawEar : EAR_ZERO + EAR_DIR * earNow);
  servoAngle(ROLL_PIN, rawRoll >= 0 ? rawRoll : ROLL_ZERO + ROLL_DIR * rollNow);
}
// leave SERVO jog: carry on smoothly from where the servo is
void endJog() {
  if (rawEar >= 0) { earNow = earGoal = clampf(EAR_DIR * (rawEar - EAR_ZERO), 0, EAR_MAX); rawEar = rawEarGoal = -1; }
  if (rawRoll >= 0) { rollNow = rollGoal = clampf(ROLL_DIR * (rawRoll - ROLL_ZERO), ROLL_MIN, ROLL_MAX); rawRoll = rawRollGoal = -1; }
}
// the saved safe range, as servo angles: roll min / straight / max, ears closed / widest
void setRange(float rMin, float rZero, float rMax, float eZero, float eWide) {
  ROLL_ZERO = rZero;
  float a = ROLL_DIR * (rMin - rZero), b = ROLL_DIR * (rMax - rZero);
  ROLL_MIN = fminf(a, b); ROLL_MAX = fmaxf(a, b);
  EAR_ZERO = eZero; EAR_DIR = eWide >= eZero ? 1 : -1; EAR_MAX = fabsf(eWide - eZero);
}
void loadRange() {
  prefs.begin("bunnyhead", true);
  setRange(prefs.getFloat("rmin", DEF_ROLL_MIN), prefs.getFloat("rzero", DEF_ROLL_ZERO), prefs.getFloat("rmax", DEF_ROLL_MAX),
           prefs.getFloat("ezero", DEF_EAR_ZERO), prefs.getFloat("ewide", DEF_EAR_WIDE));
  prefs.end();
}
void saveRange(float rMin, float rZero, float rMax, float eZero, float eWide) {
  prefs.begin("bunnyhead", false);
  prefs.putFloat("rmin", rMin); prefs.putFloat("rzero", rZero); prefs.putFloat("rmax", rMax); prefs.putFloat("ezero", eZero); prefs.putFloat("ewide", eWide);
  prefs.end();
  setRange(rMin, rZero, rMax, eZero, eWide);
}
String rangeText() {
  return fmt("range roll %.0f %.0f %.0f ears %.0f %.0f", ROLL_ZERO + ROLL_DIR * (ROLL_DIR > 0 ? ROLL_MIN : ROLL_MAX), ROLL_ZERO,
             ROLL_ZERO + ROLL_DIR * (ROLL_DIR > 0 ? ROLL_MAX : ROLL_MIN), EAR_ZERO, EAR_ZERO + EAR_DIR * EAR_MAX);
}
void stepServos(float dt) {
  if (rawEar >= 0 && rawEarGoal >= 0) rawEar += clampf(rawEarGoal - rawEar, -JOG_SPEED * dt, JOG_SPEED * dt);      // SERVO jogs, eased
  if (rawRoll >= 0 && rawRollGoal >= 0) rawRoll += clampf(rawRollGoal - rawRoll, -JOG_SPEED * dt, JOG_SPEED * dt);
  float de = clampf(earGoal - earNow, -earSpeed * dt, earSpeed * dt), dr = clampf(rollGoal - rollNow, -ROLL_SPEED * dt, ROLL_SPEED * dt);
  earNow += de; rollNow += dr; writeServos();
}
// the viewer's emotes: ear spread (qg, absolute) and roll (q5, added to where the head was)
void emoteTargets(int k, float s, float &ear, float &roll) {
  ear = emBaseEar; roll = 0;
  switch (k) {
    case 0: ear = 24; roll = 18 * sinf(s * 9); break;              // hello
    case 1: ear = 21 + 4 * sinf(s * 18); break;                    // happy
    case 2: ear = 15; roll = 28; break;                            // curious
    case 3: ear = 25; break;                                       // surprised
    case 4: ear = 2; roll = -10; break;                            // sad
    case 5: ear = 0; roll = -10 + 4 * sinf(s * 1.4f); break;       // sleepy
    case 6: ear = 18 + 7 * sinf(s * 11); roll = 12 * sinf(s * 3); break;  // love
  }
}
void runEmote(unsigned long now) {
  if (emote < 0) return;
  const Emote &E = EMOTES[emote]; unsigned long el = now - emoteT0;
  if (el >= E.dur) { emote = -1; face = baseFace; earGoal = emBaseEar; rollGoal = emBaseRoll; Serial.println("ok emote done"); return; }
  float e = fminf(1, fminf((float)el / E.rin, (float)(E.dur - el) / 500.0f)); e = e * e * (3 - 2 * e);
  float ear, roll; emoteTargets(emote, el / 1000.0f, ear, roll);
  earGoal = clampf(emBaseEar + (ear - emBaseEar) * e, 0, EAR_MAX);
  rollGoal = emRoll ? clampf(emBaseRoll + roll * e, ROLL_MIN, ROLL_MAX) : emBaseRoll;
}
void startEmote(int i, bool roll) {
  if (emote < 0) { emBaseEar = earGoal; emBaseRoll = rollGoal; }
  emote = i; emoteT0 = millis(); face = EMOTES[i].face; emRoll = roll; earSpeed = EAR_SPEED;
}
int findEmote(const char *n) { for (int i = 0; i < (int)(sizeof(EMOTES) / sizeof(EMOTES[0])); i++) if (!strcasecmp(n, EMOTES[i].name)) return i; return -1; }

// the camera's mood changed: new face, new ears (J5 stays where it is)
void moodChanged(const String &m, int f) {     // f: a Face
  emote = -1; face = baseFace = (Face)f; earSpeed = EAR_SPEED;
  float ear = EAR_REST;
  if (m == "happy") ear = EAR_HAPPY;
  else if (m == "sleepy") { ear = EAR_SLEEPY; earSpeed = EAR_SLOW; }
  else if (m == "asleep") { ear = 0; earSpeed = EAR_SLOW; }
  else if (m == "angry") ear = 0;
  ear = clampf(ear, 0, EAR_MAX);
  if (m == "happy" || m == "surprised") { startEmote(findEmote(m.c_str()), false); emBaseEar = ear; }   // wiggle / pop, then settle
  else earGoal = ear;
}

// ---------------- Bluetooth LE: the Follow page writes lines, answers go back as notifications ----------------
#define NUS_SERVICE "6E400001-B5A3-F393-E0A9-E50E24DCCA9E"
#define NUS_RX      "6E400002-B5A3-F393-E0A9-E50E24DCCA9E"
#define NUS_TX      "6E400003-B5A3-F393-E0A9-E50E24DCCA9E"
BLECharacteristic *bleTx = nullptr;
volatile bool bleOn = false;            // a central (the page) is connected
QueueHandle_t bleLines;                 // whole lines from Bluetooth, handed to the main loop
struct BleLine { char s[128]; };
bool fromBle = false;                   // the command being handled came over Bluetooth
volatile unsigned long bleLastRx = 0;   // when the last Bluetooth write arrived (Arm Doctor pings every 2 s)
const unsigned long BLE_QUIET = 9000;   // ms of silence on a link: drop it and advertise again (Arm Doctor gives up after 10 s)
const unsigned long BLE_STUCK = 30000;  // ms of silence after that with the link still "open": restart the head (clean Bluetooth)
BLEServer *bleSrv = nullptr;
unsigned long bleKickedAt = 0;          // when the watchdog last dropped a quiet link (0 = not since the last good line)

class RxCallbacks : public BLECharacteristicCallbacks {
  String buf;                           // a line can arrive in several writes
  void onWrite(BLECharacteristic *c) {
    String v = c->getValue();
    bleLastRx = millis(); bleKickedAt = 0;
    for (unsigned i = 0; i < v.length(); i++) {
      char ch = v[i];
      if (ch == '\n' || ch == '\r') {
        if (buf.length()) { BleLine l; strncpy(l.s, buf.c_str(), sizeof(l.s) - 1); l.s[sizeof(l.s) - 1] = 0; xQueueSend(bleLines, &l, 0); }
        buf = "";
      } else if (buf.length() < 120) buf += ch;
    }
  }
};
volatile int bleConns = 0;              // links open now. One at a time: Arm Doctor is the only program that should hold the head
volatile bool bleAdvertising = true;
class ServerCallbacks : public BLEServerCallbacks {
  void onConnect(BLEServer *s) { bleConns++; bleOn = true; bleLastRx = millis(); bleKickedAt = 0; BLEDevice::stopAdvertising(); bleAdvertising = false; }   // one link: nobody else can latch on
  void onDisconnect(BLEServer *s) {                                    // ready for Arm Doctor to come back
    if (bleConns > 0) bleConns--; bleOn = bleConns > 0;
    if (!bleOn) { BLEDevice::startAdvertising(); bleAdvertising = true; }
  }
};
// A link that went quiet (the laptop slept, Arm Doctor was killed, Windows kept a dead link): drop it from this side and
// advertise again, so Arm Doctor's new connection finds a free head instead of one still holding the dead link.
// If the stack still says "connected" 30 s later, restart the head: that always clears Bluetooth. Checked from the main loop.
void bleWatchdog(unsigned long now) {
  if (!bleOn) { bleKickedAt = 0; return; }
  if (now - bleLastRx <= BLE_QUIET) return;
  if (!bleKickedAt) {
    bleKickedAt = now;
#if defined(CONFIG_BLUEDROID_ENABLED)
    if (bleSrv && bleSrv->getConnectedCount() > 0) bleSrv->disconnect(bleSrv->getConnId());   // onDisconnect advertises again
#endif
    if (!bleAdvertising) { BLEDevice::startAdvertising(); bleAdvertising = true; }
    Serial.println("bluetooth link quiet: dropped it, advertising again");
  } else if (now - bleKickedAt > BLE_STUCK) {
    Serial.println("bluetooth link stuck: restarting the head");
    delay(50); ESP.restart();
  }
}
void bleStart() {
  bleLines = xQueueCreate(16, sizeof(BleLine));
  BLEDevice::init(BLE_NAME);
  BLEDevice::setMTU(185);
  BLEServer *srv = BLEDevice::createServer(); srv->setCallbacks(new ServerCallbacks()); bleSrv = srv;
  BLEService *svc = srv->createService(NUS_SERVICE);
  BLECharacteristic *rx = svc->createCharacteristic(NUS_RX, BLECharacteristic::PROPERTY_WRITE | BLECharacteristic::PROPERTY_WRITE_NR);
  rx->setCallbacks(new RxCallbacks());
  bleTx = svc->createCharacteristic(NUS_TX, BLECharacteristic::PROPERTY_NOTIFY);
#if defined(CONFIG_BLUEDROID_ENABLED)
  bleTx->addDescriptor(new BLE2902());
#endif
  svc->start();
  BLEAdvertising *adv = BLEDevice::getAdvertising();      // name only: a 128-bit UUID and the name don't both fit in one packet
  adv->setScanResponse(true);
  BLEDevice::startAdvertising();
}

// every answer goes to USB, and back over Bluetooth when the command came over Bluetooth
void reply(const String &s) {
  Serial.println(s);
  if (!fromBle || !bleOn || !bleTx) return;
  String t = s + "\n";
  for (unsigned i = 0; i < t.length(); i += 20) {           // 20 bytes fits any connection
    String part = t.substring(i, i + 20);
    bleTx->setValue((uint8_t *)part.c_str(), part.length()); bleTx->notify();
    delay(3);                                                // don't flood the Bluetooth stack
  }
}
// why the head last started: "brownout" means the servos pulled its power down
const char *resetName() {
  switch (esp_reset_reason()) {
    case ESP_RST_POWERON: return "power-on"; case ESP_RST_SW: return "software"; case ESP_RST_PANIC: return "crash";
    case ESP_RST_INT_WDT: case ESP_RST_TASK_WDT: case ESP_RST_WDT: return "watchdog"; case ESP_RST_BROWNOUT: return "brownout";
    case ESP_RST_USB: return "usb"; case ESP_RST_EXT: return "reset-pin"; default: return "other";
  }
}
String fmt(const char *f, ...) { char b[128]; va_list a; va_start(a, f); vsnprintf(b, sizeof(b), f, a); va_end(a); return String(b); }

// ---------------- commands ----------------
int findFace(const String &n) { for (int i = 0; i < F_COUNT; i++) if (n.equalsIgnoreCase(FACE_NAMES[i])) return i; return -1; }
void handle(String line) {
  line.trim(); if (!line.length()) return;
  int bar = line.indexOf('|'); if (bar >= 0) line = line.substring(0, bar);
  int sp = line.indexOf(' '); String cmd = sp < 0 ? line : line.substring(0, sp), arg = sp < 0 ? "" : line.substring(sp + 1);
  cmd.toUpperCase(); arg.trim();
  if (cmd == "FACE" || cmd == "EMOTE" || cmd == "EARS" || cmd == "ROLL" || cmd == "LOOK" || cmd == "CENTER") { camLink = false; camMood = ""; }   // you're in charge until the camera's next line
  if (cmd == "EMOTE" || cmd == "EARS" || cmd == "ROLL" || cmd == "CENTER" || cmd == "E") endJog();   // a normal move ends a SERVO jog
  if (cmd == "FACE") { int f = findFace(arg); if (f < 0) { reply("err unknown face"); return; }
    emote = -1; face = baseFace = (Face)f; reply("ok face " + arg); }
  else if (cmd == "EMOTE") {                                         // EMOTE <name> [still]: still = face and ears only, J5 stays put
    bool still = false; int sp2 = arg.indexOf(' ');
    if (sp2 > 0) { still = arg.substring(sp2 + 1).equalsIgnoreCase("still"); arg = arg.substring(0, sp2); }
    int i = findEmote(arg.c_str()); if (i < 0) { reply("err unknown emote"); return; }
    startEmote(i, !still); reply("ok emote " + arg + (still ? " still" : "")); }
  else if (cmd == "EARS") { emote = -1; earSpeed = EAR_SPEED; earGoal = clampf(arg.toFloat(), 0, EAR_MAX); reply(fmt("ok ears %.1f", earGoal)); }
  else if (cmd == "ROLL") { emote = -1; rollGoal = clampf(arg.toFloat(), ROLL_MIN, ROLL_MAX); reply(fmt("ok roll %.1f", rollGoal)); }
  else if (cmd == "SERVO") {                                         // SERVO ROLL|EARS <servo deg>: raw jog for finding the ends
    char w[8] = ""; float d = -1; sscanf(arg.c_str(), "%7s %f", w, &d); String which(w); which.toUpperCase();
    if (d < 0 || d > 180 || (which != "ROLL" && which != "EARS")) { reply("err SERVO ROLL|EARS 0..180"); return; }
    emote = -1; camLink = false;
    if (which == "ROLL") { if (rawRoll < 0) rawRoll = ROLL_ZERO + ROLL_DIR * rollNow; rawRollGoal = d; }   // start from where it is, glide there
    else { if (rawEar < 0) rawEar = EAR_ZERO + EAR_DIR * earNow; rawEarGoal = d; }
    reply(fmt("ok servo %s %.0f", which == "ROLL" ? "roll" : "ears", d)); }
  else if (cmd == "RANGE") {                                         // RANGE | RANGE ROLL min straight max | RANGE EARS closed widest | RANGE RESET
    char w[8] = ""; float a = -1, b = -1, c = -1; int n = sscanf(arg.c_str(), "%7s %f %f %f", w, &a, &b, &c); String which(w); which.toUpperCase();
    float rMin = ROLL_ZERO + ROLL_DIR * (ROLL_DIR > 0 ? ROLL_MIN : ROLL_MAX), rMax = ROLL_ZERO + ROLL_DIR * (ROLL_DIR > 0 ? ROLL_MAX : ROLL_MIN);
    float eWide = EAR_ZERO + EAR_DIR * EAR_MAX;
    auto ok = [](float v) { return v >= 0 && v <= 180; };
    if (which == "ROLL") {
      if (n < 4 || !ok(a) || !ok(b) || !ok(c) || !((a < b && b < c) || (a > b && b > c))) { reply("err RANGE ROLL min straight max (servo deg, straight between the two ends)"); return; }
      saveRange(a, b, c, EAR_ZERO, eWide);
    } else if (which == "EARS") {
      if (n < 3 || !ok(a) || !ok(b) || fabsf(b - a) < 2) { reply("err RANGE EARS closed widest (servo deg)"); return; }
      saveRange(rMin, ROLL_ZERO, rMax, a, b);
    } else if (which == "RESET") saveRange(DEF_ROLL_MIN, DEF_ROLL_ZERO, DEF_ROLL_MAX, DEF_EAR_ZERO, DEF_EAR_WIDE);
    else if (n > 0) { reply("err RANGE | RANGE ROLL min straight max | RANGE EARS closed widest | RANGE RESET"); return; }
    if (n > 0) { endJog(); earGoal = clampf(earGoal, 0, EAR_MAX); rollGoal = clampf(rollGoal, ROLL_MIN, ROLL_MAX); }
    reply(rangeText()); }
  else if (cmd == "LOOK") { if (arg.equalsIgnoreCase("off")) { lookFixed = false; reply("ok look off"); return; }
    float gx, gy; if (sscanf(arg.c_str(), "%f %f", &gx, &gy) == 2) { lookTX = clampf(gx, -1, 1); lookTY = clampf(gy, -1, 1); lookFixed = true; reply("ok look"); }
    else reply("err LOOK gx gy"); }
  else if (cmd == "CENTER") { emote = -1; earSpeed = EAR_SPEED; earGoal = 0; rollGoal = 0; face = baseFace = F_IDLE; reply("ok center"); }
  else if (cmd == "STATUS") reply(fmt("face %s ears %.1f roll %.1f bluetooth %d camera %s wifi %s boot %s", FACE_NAMES[face], earNow, rollNow,
                                      (int)bleConns, camLink ? camMood.c_str() : "off", wifiOn ? WiFi.localIP().toString().c_str() : "off", resetName()));
  else if (cmd == "PING") reply(fmt("pong face %s ears %.1f mood %s", FACE_NAMES[face], earNow, camLink ? camMood.c_str() : "-"));
  else if (cmd == "E") {   // Follow page: E <mood> <gx> <gy>
    char m[16] = ""; float gx = 0, gy = 0; sscanf(arg.c_str(), "%15s %f %f", m, &gx, &gy);
    String mood(m); Face f = F_IDLE;
    if (mood == "happy") f = F_HAPPY; else if (mood == "surprised") f = F_SURPRISED; else if (mood == "sleepy" || mood == "asleep") f = F_SLEEPY;
    else if (mood == "angry") f = F_ANGRY;
    if (mood != camMood) { camMood = mood; moodChanged(mood, f); }      // a new mood: face + ears
    else if (emote < 0) face = baseFace = f; else baseFace = f;
    lookTX = clampf(gx, -1, 1); lookTY = clampf(gy, -1, 1); lookFixed = true;
    lastE = millis(); camLink = true;
  }
  else if (cmd == "HELP") reply("FACE name | EMOTE name [still] | EARS deg | ROLL deg | LOOK gx gy | LOOK off | CENTER | STATUS | PING | SERVO ROLL|EARS deg | RANGE ...");
  else reply("err unknown command (HELP)");
}

String serBuf;
void pollInput() {
  while (Serial.available()) { char c = Serial.read(); if (c == '\n' || c == '\r') { handle(serBuf); serBuf = ""; } else if (serBuf.length() < 120) serBuf += c; }
  if (wifiOn) { int n = udp.parsePacket(); if (n > 0) { char b[128]; int k = udp.read(b, sizeof(b) - 1); if (k > 0) { b[k] = 0; handle(String(b)); } } }
  BleLine l;
  for (int i = 0; i < 16 && xQueueReceive(bleLines, &l, 0) == pdTRUE; i++) { fromBle = true; handle(String(l.s)); fromBle = false; }
}

// the camera went quiet: eyes wander on their own, ears relax, plain face
void linkWatchdog(unsigned long now) {
  if (!camLink || now - lastE < LINK_TIMEOUT) return;
  camLink = false; camMood = ""; lookFixed = false;
  if (emote < 0) { face = baseFace = F_IDLE; earSpeed = EAR_SPEED; earGoal = EAR_REST; } else { baseFace = F_IDLE; emBaseEar = EAR_REST; }
}

// two lines of text on the screen (boot status)
void bootText(const char *a, const char *b) {
  tft.fillScreen(ST77XX_BLACK); tft.setTextColor(ST77XX_WHITE); tft.setTextSize(2);
  tft.setCursor(16, 90); tft.print(a); tft.setCursor(16, 120); tft.print(b);
}

// =====================================================================================
void setup() {
  Serial.begin(115200);
  loadRange();                                              // the safe range saved on the head (or the defaults)
  ledcAttach(EAR_PIN, SERVO_HZ, SERVO_BITS); ledcAttach(ROLL_PIN, SERVO_HZ, SERVO_BITS);
  ledcWrite(EAR_PIN, 0); ledcWrite(ROLL_PIN, 0);            // no pulses yet: both servos stay limp until the end of setup

  SPI.begin(TFT_SCLK, -1, TFT_MOSI, TFT_CS);
  tft.init(240, 320); tft.setSPISpeed(40000000); tft.setRotation(TFT_ROTATION); tft.invertDisplay(TFT_INVERT);
  tft.fillScreen(ST77XX_BLACK);
  cv = new GFXcanvas16(SW, SH);
  if (!cv || !cv->getBuffer()) { tft.setTextColor(ST77XX_RED); tft.setCursor(10, 10); tft.print("no memory for the frame (enable PSRAM)"); while (true) delay(1000); }

  if (strlen(WIFI_SSID)) {
    WiFi.mode(WIFI_STA); WiFi.begin(WIFI_SSID, WIFI_PASS);
    for (int i = 0; i < 40 && WiFi.status() != WL_CONNECTED; i++) delay(250);
    if (WiFi.status() == WL_CONNECTED) { udp.begin(UDP_PORT); wifiOn = true; Serial.printf("wifi %s udp %u\n", WiFi.localIP().toString().c_str(), UDP_PORT); }
    else Serial.println("wifi failed, USB only");
  }
  bleStart();
  bootText("Bluetooth: BunnyHead", "waiting for the Follow page");
  // Servos last, one at a time. Each one jumps to its start angle when its pulses begin; both at once, while Bluetooth
  // and the screen start, can pull the 5 V down far enough to restart the head (brownout).
  servoAngle(EAR_PIN, EAR_ZERO + EAR_DIR * earNow); delay(400);     // ears closed
  servoAngle(ROLL_PIN, ROLL_ZERO + ROLL_DIR * rollNow); delay(400);  // head straight
  delay(1200);
  randomSeed(esp_random());
  Serial.printf("BunnyHead ready (USB and Bluetooth \"BunnyHead\"), started by: %s. HELP for commands.\n", resetName());
}

void loop() {
  static unsigned long last = millis();
  unsigned long now = millis(); float dt = (now - last) / 1000.0f; last = now; if (dt > 0.1f) dt = 0.1f;
  pollInput();
  linkWatchdog(now);
  bleWatchdog(now);
  runEmote(now);
  stepServos(dt);
  if (!lookFixed) { lookTX = sinf(now / 2300.0f) * 0.6f; lookTY = sinf(now / 3100.0f) * 0.3f; }
  lookX += (lookTX - lookX) * 0.2f; lookY += (lookTY - lookY) * 0.2f;
  buildFace(now);
  drawFace();
  delay(1);                                                   // a breath for the Bluetooth stack (the C5 has one core)
}
