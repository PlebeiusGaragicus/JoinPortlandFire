import * as THREE from "three";

const FALLBACK_DISPATCH_TARGETS = [
  { name: "Hawthorne Fred Meyer Loading Dock", category: "Commercial Structure Fire", x: -64.0, z: -182.0, eta_min: 0.7, dist_km: 0.18 },
  { name: "3702 SE Hawthorne — Bagdad Theater", category: "2-Alarm Commercial Fire", x: -244.0, z: -145.0, eta_min: 1.1, dist_km: 0.28 },
  { name: "1705 SE 39th Ave — Chavez Residence", category: "Residential Structure Fire", x: -58.0, z: -16.0, eta_min: 0.3, dist_km: 0.05 },
  { name: "SE 39th & Hawthorne — Commercial Corner", category: "Electrical / Vehicle Fire", x: -24.0, z: -142.0, eta_min: 0.6, dist_km: 0.15 },
  { name: "Belmont Library & 39th Plaza", category: "Commercial Structure Fire", x: -42.0, z: -516.0, eta_min: 1.5, dist_km: 0.52 },
  { name: "Tom's Restaurant — 39th & Division", category: "Kitchen Grease Fire", x: -45.0, z: 623.0, eta_min: 1.5, dist_km: 0.63 },
];

/** Reading Smoke stages, in the order an untouched compartment fire goes through them. */
export const SMOKE_STAGE = Object.freeze({
  INCIPIENT: "INCIPIENT",
  PYROLYSIS_BROWN: "PYROLYSIS_BROWN",
  TURBULENT_BLACK: "TURBULENT_BLACK",
  PRE_BACKDRAFT: "PRE_BACKDRAFT",
  BACKDRAFT_BLAST: "BACKDRAFT_BLAST",
  FLASHOVER: "FLASHOVER",
  STEAM_KNOCKDOWN: "STEAM_KNOCKDOWN",
});

// rate: share of the full emission rate · rise/out: m/s at birth · r0/grow: puff radius m, m/s · ring/y: where it leaves the building
// flame: how much open flame shows · hot: glow the smoke still carries when it leaves the seat
const STAGE_LOOK = {
  INCIPIENT: { rate: 0.5, rise: 1.5, out: 0.15, r0: 0.55, grow: 0.34, life: 6.0, ring: 0.7, y: 1.2, rgb: [0.56, 0.57, 0.59], dens: 0.34, flame: 0.34, hot: 0.0 },
  PYROLYSIS_BROWN: { rate: 0.85, rise: 2.7, out: 1.5, r0: 0.95, grow: 0.66, life: 6.4, ring: 2.6, y: 2.9, rgb: [0.43, 0.27, 0.155], dens: 0.72, flame: 0.62, hot: 0.0 },
  TURBULENT_BLACK: { rate: 1.0, rise: 5.6, out: 0.9, r0: 1.5, grow: 0.92, life: 6.8, ring: 1.7, y: 3.2, rgb: [0.05, 0.047, 0.046], dens: 0.97, flame: 1.0, hot: 0.34 },
  PRE_BACKDRAFT: { rate: 0.95, rise: 1.9, out: 1.9, r0: 1.25, grow: 0.66, life: 6.6, ring: 2.6, y: 2.3, rgb: [0.44, 0.32, 0.18], dens: 0.93, flame: 0.26, hot: 0.0 },
  BACKDRAFT_BLAST: { rate: 1.0, rise: 7.5, out: 1.6, r0: 1.7, grow: 1.1, life: 6.4, ring: 2.0, y: 2.6, rgb: [0.045, 0.04, 0.038], dens: 0.97, flame: 1.6, hot: 0.7 },
  FLASHOVER: { rate: 1.0, rise: 7.0, out: 1.3, r0: 1.6, grow: 1.0, life: 6.4, ring: 1.9, y: 2.6, rgb: [0.05, 0.045, 0.042], dens: 0.97, flame: 1.5, hot: 0.65 },
  STEAM_KNOCKDOWN: { rate: 1.0, rise: 6.4, out: 1.5, r0: 1.35, grow: 1.12, life: 6.4, ring: 1.9, y: 1.1, rgb: [0.9, 0.92, 0.95], dens: 0.86, flame: 1.0, hot: 0.0 },
};
const STEAM_RGB = STAGE_LOOK.STEAM_KNOCKDOWN.rgb;

const WATER_SPEED = 26.5; // m/s at the tip
const WATER_LOFT = 2.1; // m/s of extra lift
const WATER_GRAVITY = 13.6; // drag folded into gravity, same arc as the old droplets
const WATER_FLIGHT_S = 1.4;
const KNOCKDOWN_PER_S = 0.561; // 165 droplets/s x 0.0034: the old hoseline's rate with every drop on target
const PATH_N = 32; // segments of the stream; the shader reads PATH_N + 1 points
const HIST_N = 256;
const P_STRIDE = 12; // floats per puff sent to the GPU
const TAU = Math.PI * 2;

const clamp01 = (v) => (v < 0 ? 0 : v > 1 ? 1 : v);
const smooth01 = (a, b, v) => {
  const t = clamp01((v - a) / (b - a));
  return t * t * (3 - 2 * t);
};

// ---- Shared GLSL ----
// One fetch per octave of true 3D value noise: G holds R shifted by (37, 17), so one bilinear tap reads two z-slices.
const GLSL_COMMON = /* glsl */ `
  uniform sampler2D uNoise;
  uniform float uTime;
  uniform vec3 uFogColor;
  uniform float uFogDensity;

  float n3(vec3 x) {
    vec3 p = floor(x);
    vec3 f = fract(x);
    f = f * f * (3.0 - 2.0 * f);
    vec2 uv = (p.xy + vec2(37.0, 17.0) * p.z + f.xy + 0.5) / 128.0;
    vec2 rg = textureLod(uNoise, uv, 0.0).xy;
    return mix(rg.x, rg.y, f.z);
  }

  // Blackbody look, t = 0 (about 650 C, deep crimson) .. 1 (about 1400 C, yellow-white), as linear HDR radiance
  vec3 blackbody(float t) {
    t = clamp(t, 0.0, 1.0);
    vec3 c = mix(vec3(0.34, 0.016, 0.002), vec3(1.0, 0.17, 0.014), smoothstep(0.0, 0.38, t));
    c = mix(c, vec3(1.0, 0.40, 0.065), smoothstep(0.32, 0.68, t));
    c = mix(c, vec3(1.0, 0.74, 0.34), smoothstep(0.66, 1.0, t));
    return c * mix(0.45, 3.3, t * t);
  }

  float fogAmount(float depth) {
    float d = uFogDensity * depth;
    return 1.0 - exp(-d * d);
  }
`;

// Colours leave premultiplied, so one blend mode covers both soot (covers) and flame (glows)
const GLSL_OUTPUT = /* glsl */ `
    #include <tonemapping_fragment>
    #include <colorspace_fragment>
    gl_FragColor.rgb *= gl_FragColor.a;
    gl_FragColor.a *= COVER;
`;

const SMOKE_VERT = /* glsl */ `
  attribute vec4 aPos;   // xyz relative to the fire, radius
  attribute vec4 aColor; // albedo, alpha
  attribute vec4 aMisc;  // seed, rotation, heat, age
  uniform vec3 uSunDir;
  uniform vec4 uGlow; // xyz of the fire seat, strength
  varying vec2 vUv;
  varying vec4 vColor;
  varying vec4 vMisc;
  varying vec3 vSun;
  varying vec3 vUp;
  varying vec4 vGlow;
  varying float vDepth;
  varying float vHeight;

  void main() {
    vec4 mv = viewMatrix * (modelMatrix * vec4(aPos.xyz, 1.0));
    float r = aPos.w;
    vUv = position.xy;
    vColor = aColor;
    vMisc = aMisc;
    vSun = (viewMatrix * vec4(uSunDir, 0.0)).xyz;
    vUp = (viewMatrix * vec4(0.0, 1.0, 0.0, 0.0)).xyz;
    vec3 toFire = uGlow.xyz - aPos.xyz;
    float d = length(toFire);
    vGlow.xyz = (viewMatrix * vec4(toFire / max(d, 0.001), 0.0)).xyz;
    vGlow.w = uGlow.w / (1.0 + d * d * 0.022);
    mv.xyz += vec3(position.xy * r, 0.0);
    vDepth = -mv.z;
    vHeight = aPos.y + (vUp.y * position.y + vUp.x * position.x) * r;
    // Smoke right at the lens would fill the whole screen for nothing
    vColor.a *= smoothstep(0.6, 1.5 + r * 0.55, vDepth);
    gl_Position = vColor.a < 0.004 ? vec4(2.0, 2.0, 2.0, 1.0) : projectionMatrix * mv;
  }
`;

const SMOKE_FRAG = /* glsl */ `
  #define COVER 1.0
  ${GLSL_COMMON}
  uniform vec3 uSun;
  uniform vec3 uSky;
  uniform vec3 uGround;
  uniform float uHdr;
  varying vec2 vUv;
  varying vec4 vColor;
  varying vec4 vMisc;
  varying vec3 vSun;
  varying vec3 vUp;
  varying vec4 vGlow;
  varying float vDepth;
  varying float vHeight;

  // Cumulus lobes: round tops with sharp creases between them
  float billow(vec3 q) {
    float s = 0.56 * abs(2.0 * n3(q) - 1.0);
    s += 0.28 * abs(2.0 * n3(q * 2.03 + 7.1) - 1.0);
    #if OCTAVES > 2
    s += 0.15 * n3(q * 4.11 + 3.7);
    #endif
    #if OCTAVES > 3
    s += 0.09 * n3(q * 8.3 + 1.3);
    #endif
    return s * 1.85;
  }

  void main() {
    float r2 = dot(vUv, vUv);
    if (r2 > 1.0) discard;
    float z = sqrt(1.0 - r2);
    vec3 n = vec3(vUv, z);

    float cs = cos(vMisc.y), sn = sin(vMisc.y);
    mat2 rot = mat2(cs, sn, -sn, cs);
    vec3 q = vec3(rot * n.xy, n.z) * 1.75 + vec3(vMisc.x, vMisc.x * 1.7, vMisc.w * 0.34);

    // Domain warp, so the lobes roll over each other instead of sliding
    float w1 = n3(q * 0.9 + vec3(0.0, -vMisc.w * 0.25, 11.0));
    float w2 = n3(q * 0.9 + vec3(5.2, 1.3, vMisc.w * 0.2));
    q += (vec3(w1, w2, w1 * w2 * 2.0) - 0.5) * 0.62;

    float h = billow(q);
    float body = 1.0 - sqrt(r2);
    float dens = smoothstep(0.10, 0.46, body * 1.12 + (h - 0.60) * 0.95 + (w1 - 0.5) * 0.75);
    dens *= smoothstep(0.02, 0.24, body);
    float a = dens * vColor.a * smoothstep(-0.1, 1.3, vHeight);
    if (a < 0.006) discard;

    // Self-shadow: is there more smoke one step towards the sun?
    vec3 sunQ = vec3(rot * vSun.xy, vSun.z);
    float hs = billow(q + sunQ * 0.34);
    float ndl = dot(n, vSun);
    float sunLit = clamp(0.46 + ndl * 0.40 + (h - hs) * 0.72, 0.0, 1.25);
    float crease = mix(0.58, 1.0, smoothstep(0.08, 0.80, h));
    float upness = dot(n, vUp) * 0.5 + 0.5;

    vec3 col = vColor.rgb * (uSun * sunLit + mix(uGround, uSky, upness)) * crease;

    // Light leaking round the thin edges when the sun stands behind the plume
    float back = clamp(-vSun.z, 0.0, 1.0);
    col += uSun * (vColor.rgb * 0.5 + 0.05) * back * back * (1.0 - dens) * 0.7;

    // The fire below lights the underside orange, even in black soot
    float under = clamp(dot(n, vGlow.xyz) * 0.62 + 0.38, 0.0, 1.0);
    float glow = vGlow.w * under * (0.35 + 0.65 * crease) * mix(1.25, 0.75, dens);
    col += vec3(1.0, 0.27, 0.042) * glow * (0.22 + 0.78 * vColor.rgb);

    // Burning gas inside the puff shows through the creases first and last
    float heat = vMisc.z;
    if (heat > 0.01) {
      float open = smoothstep(1.02 - heat * 1.15, 1.34 - heat * 0.95, 1.0 - h * 0.62 + w2 * 0.35);
      float t = clamp(min(heat, 1.0) * (0.34 + 0.50 * z) + (w2 - 0.5) * 0.85 - h * 0.20, 0.0, 1.0);
      col = mix(col, blackbody(t) * uHdr, open);
    }

    col = mix(col, uFogColor, fogAmount(vDepth));
    gl_FragColor = vec4(col, a);
    ${GLSL_OUTPUT}
  }
`;

const FLAME_VERT = /* glsl */ `
  attribute vec4 aA; // x, z, seed, rank 0..1
  attribute vec4 aB; // width, height, speed, core 0..1
  uniform float uTime;
  uniform float uLevel;
  varying vec2 vUv;
  varying vec3 vSeed; // seed, speed, core
  varying float vAspect;
  varying float vFade;
  varying float vDepth;

  void main() {
    float s = aA.z;
    float on = smoothstep(aA.w - 0.12, aA.w + 0.16, uLevel * 1.1);
    float lick = 0.80 + 0.17 * sin(uTime * (3.1 + aB.z) + s * 9.0) + 0.11 * sin(uTime * 7.7 + s * 23.0);
    float w = aB.x * (0.62 + 0.42 * min(uLevel, 1.3)) * (0.5 + 0.5 * on);
    float h = aB.y * (0.34 + 0.72 * uLevel) * lick * (0.4 + 0.6 * on);
    vec3 base = (modelMatrix * vec4(aA.x * (0.55 + 0.45 * uLevel), 0.02, aA.y * (0.55 + 0.45 * uLevel), 1.0)).xyz;
    vec3 right = normalize(vec3(viewMatrix[0][0], 0.0, viewMatrix[2][0]) + vec3(1e-5, 0.0, 0.0));
    float y = position.y;
    vec3 wp = base + right * (position.x * w) + vec3(0.0, y * h, 0.0);
    wp.xz += vec2(0.9, 0.33) * y * y * h * 0.15;
    wp += right * sin(uTime * 2.3 + s * 5.0 + y * 2.6) * y * y * w * 0.20;
    vec4 mv = viewMatrix * vec4(wp, 1.0);
    vUv = vec2(position.x, y);
    vSeed = vec3(s, aB.z, aB.w);
    vAspect = h / max(w, 0.01);
    vDepth = -mv.z;
    vFade = on * smoothstep(0.35, 2.2, vDepth);
    gl_Position = vFade < 0.005 ? vec4(2.0, 2.0, 2.0, 1.0) : projectionMatrix * mv;
  }
`;

const FLAME_FRAG = /* glsl */ `
  #define COVER 0.82
  ${GLSL_COMMON}
  uniform float uTemp;
  uniform float uHdr;
  varying vec2 vUv;
  varying vec3 vSeed;
  varying float vAspect;
  varying float vFade;
  varying float vDepth;

  void main() {
    float y = vUv.y;
    float t = uTime * vSeed.y;
    vec3 q = vec3(vUv.x * 1.15, y * vAspect * 0.95 - t * 1.55, vSeed.x * 13.0 + uTime * 0.32);

    // Gas runs faster up the middle; the warp grows with height into separate licks
    float wx = n3(q * vec3(1.1, 0.8, 1.0) + 3.1) - 0.5;
    float wy = n3(q * vec3(1.3, 0.9, 1.0) + 9.7) - 0.5;
    float x = vUv.x + wx * (0.25 + 1.25 * y);
    q.xy += vec2(wx, wy) * 0.85;

    float f = 0.54 * n3(q * vec3(1.7, 1.0, 1.0)) + 0.28 * n3(q * vec3(3.5, 2.0, 2.0) + 1.7);
    f += 0.14 * n3(q * vec3(7.1, 4.1, 3.0) + 5.3);
    #if OCTAVES > 3
    f += 0.07 * n3(q * vec3(14.0, 8.3, 5.0) + 8.1);
    #endif

    float width = mix(0.78, 0.10, pow(y, 0.82)) * smoothstep(-0.07, 0.20, y);
    float shape = 1.0 - abs(x) / max(width, 0.02);
    float v = shape * 0.62 + (f - 0.50) * 1.9 - y * 0.34 + 0.12;
    v *= smoothstep(1.0, 0.80, abs(vUv.x)) * smoothstep(1.0, 0.78, y);

    float a = smoothstep(0.03, 0.34, v) * vFade;
    if (a < 0.008) discard;
    // Ragged, soft foot: flames lift off the fuel instead of standing on a line
    a *= smoothstep(0.0, 0.05 + 0.16 * f, y);

    float temp = clamp(smoothstep(0.05, 0.98, v) * (1.06 - y * 0.50) + vSeed.z * 0.16, 0.0, 1.0);
    vec3 col = blackbody(temp * uTemp) * uHdr;
    col = mix(col, uFogColor, fogAmount(vDepth) * 0.6);
    gl_FragColor = vec4(col, a);
    ${GLSL_OUTPUT}
  }
`;

const EMBER_VERT = /* glsl */ `
  attribute vec4 aSeed; // four randoms
  attribute float aKind; // 0 drifts all the time, 1 flies only with the blast
  uniform float uTime;
  uniform float uLevel;
  uniform float uBurst; // seconds since the blast, negative when there is none
  uniform float uPxScale;
  varying vec2 vGlowT; // brightness, temperature

  void main() {
    vec3 p;
    float life;
    float size;
    if (aKind < 0.5) {
      life = fract(aSeed.x + uTime * (0.16 + aSeed.y * 0.26));
      float ang = aSeed.z * 6.2832 + uTime * (0.5 + aSeed.w) + life * 3.0;
      float r = (0.5 + aSeed.w * 2.8) * (0.55 + life * 1.5);
      p = vec3(cos(ang) * r + life * life * 7.5, 0.6 + life * (9.0 + aSeed.y * 13.0) * (0.35 + 0.65 * uLevel), sin(ang) * r + life * life * 2.8);
      p.x += sin(uTime * 3.1 + aSeed.x * 40.0) * 0.35 * life;
      size = 0.028 + 0.036 * aSeed.w;
      vGlowT.x = smoothstep(0.0, 0.06, life) * (1.0 - life) * step(aSeed.z, uLevel * 1.2);
    } else {
      float t = max(uBurst, 0.0);
      life = t / (1.5 + aSeed.y * 2.6);
      float ang = aSeed.z * 6.2832;
      float el = aSeed.w * 1.25;
      float reach = (7.0 + aSeed.x * 11.0) * (1.0 - exp(-t * 2.1));
      p = vec3(cos(ang) * cos(el) * reach, 1.9 + sin(el) * reach + t * 1.5 - t * t * 0.85, sin(ang) * cos(el) * reach);
      p.xz += vec2(sin(t * 5.0 + aSeed.x * 30.0), cos(t * 4.3 + aSeed.y * 30.0)) * 0.55 * min(t, 1.0);
      p.x += t * t * 0.5;
      p.y = max(p.y, 0.08);
      size = 0.036 + 0.055 * aSeed.y;
      vGlowT.x = uBurst < 0.0 ? 0.0 : clamp(1.0 - life, 0.0, 1.0) * 1.5;
    }
    vGlowT.x *= 0.65 + 0.35 * sin(uTime * 21.0 + aSeed.x * 60.0);
    vGlowT.y = 0.95 - life * 0.5;
    vec4 mv = viewMatrix * (modelMatrix * vec4(p, 1.0));
    gl_Position = vGlowT.x < 0.02 ? vec4(2.0, 2.0, 2.0, 1.0) : projectionMatrix * mv;
    gl_PointSize = clamp(size * 2.4 * uPxScale * projectionMatrix[1][1] / max(-mv.z, 0.1), 1.6, 22.0);
  }
`;

const EMBER_FRAG = /* glsl */ `
  #define COVER 0.25
  ${GLSL_COMMON}
  uniform float uHdr;
  varying vec2 vGlowT;

  void main() {
    vec2 d = gl_PointCoord * 2.0 - 1.0;
    float r2 = dot(d, d);
    if (r2 > 1.0) discard;
    float core = (1.0 - r2) * (1.0 - r2);
    gl_FragColor = vec4(blackbody(vGlowT.y) * uHdr * 1.25, clamp(core * vGlowT.x, 0.0, 1.0));
    ${GLSL_OUTPUT}
  }
`;

const WATER_LIGHT = /* glsl */ `
  uniform vec3 uSunDir;
  uniform vec3 uSun;
  uniform vec3 uSky;
  uniform float uFireLit;
  vec3 waterLight(float sunLit) {
    return uSky * 0.95 + uSun * sunLit + vec3(1.0, 0.36, 0.09) * uFireLit + 0.05;
  }
`;

const WATER_VERT = /* glsl */ `
  uniform vec4 uPath[${PATH_N + 1}]; // xyz relative to the nozzle, flight progress 0..1
  uniform float uTime;
  varying vec3 vN;
  varying vec3 vView;
  varying vec2 vUv;
  varying float vT;
  varying float vDepth;

  void main() {
    int i = int(position.z + 0.5);
    vec4 c = uPath[i];
    vec3 ahead = uPath[min(i + 1, ${PATH_N})].xyz - uPath[max(i - 1, 0)].xyz;
    vec3 T = normalize(ahead + vec3(1e-5, 0.0, 0.0));
    vec3 R = normalize(cross(T, vec3(0.0, 1.0, 0.0)) + vec3(0.0, 0.0, 1e-5));
    vec3 U = cross(R, T);
    vec3 n = R * position.x + U * position.y;
    float t = c.w;
    float ripple = sin(t * 46.0 - uTime * 31.0 + uv.x * 6.2832) * 0.14 * smoothstep(0.03, 0.5, t);
    float radius = (0.042 + 0.23 * pow(t, 1.2)) * (1.0 + ripple);
    vec4 mv = viewMatrix * (modelMatrix * vec4(c.xyz + n * radius, 1.0));
    vN = (viewMatrix * vec4(n, 0.0)).xyz;
    vView = -mv.xyz;
    vUv = uv;
    vT = t;
    vDepth = -mv.z;
    gl_Position = projectionMatrix * mv;
  }
`;

const WATER_FRAG = /* glsl */ `
  #define COVER 1.0
  ${GLSL_COMMON}
  ${WATER_LIGHT}
  uniform float uFlow;
  varying vec3 vN;
  varying vec3 vView;
  varying vec2 vUv;
  varying float vT;
  varying float vDepth;

  void main() {
    float t = vT;
    float run = t * 30.0 - uTime * 21.0; // pattern travels with the water
    float ang = vUv.x * 6.2832;
    vec2 ring = vec2(cos(ang), sin(ang));
    float streak = n3(vec3(ring * 2.1, run * 0.42));
    float fine = n3(vec3(ring * 4.6 + 3.0, run * 1.15 + 5.0));
    float foam = smoothstep(0.40, 0.80, streak * 0.62 + fine * 0.42 + t * 0.26);

    vec3 V = normalize(vView);
    vec3 N = normalize(vN + (vec3(streak, fine, streak * fine) - 0.5) * 0.55);
    float ndv = abs(dot(normalize(vN), V));
    vec3 L = (viewMatrix * vec4(uSunDir, 0.0)).xyz;
    float spec = pow(max(dot(N, normalize(L + V)), 0.0), 70.0);

    vec3 tint = mix(vec3(0.50, 0.66, 0.74), vec3(0.97, 0.99, 1.0), clamp(foam + t * 0.25, 0.0, 1.0));
    vec3 col = tint * waterLight(0.35 + 0.5 * max(dot(N, L), 0.0));
    col += uSun * spec * 1.9 + uSky * pow(1.0 - ndv, 3.0) * 0.5;

    // Solid and glossy at the tip, then torn open, then gone: the droplets carry on from there
    float torn = mix(1.0, smoothstep(0.34, 0.66, streak * 0.55 + fine * 0.5), smoothstep(0.10, 0.55, t));
    float edge = smoothstep(0.0, mix(0.35, 0.95, t), ndv);
    float a = uFlow * edge * torn * mix(0.90, 0.44, smoothstep(0.05, 0.9, t)) * (0.70 + 0.30 * foam);
    a *= 1.0 - smoothstep(0.90, 1.0, vUv.y) * 0.8;
    if (a < 0.006) discard;
    col = mix(col, uFogColor, fogAmount(vDepth));
    gl_FragColor = vec4(col, a);
    ${GLSL_OUTPUT}
  }
`;

const SPRAY_VERT = /* glsl */ `
  attribute vec4 aSeed;
  attribute float aKind; // 0 droplet torn off the stream, 1 splash at the impact, 2 mist
  uniform vec4 uPath[${PATH_N + 1}];
  uniform float uTime;
  uniform float uFlow;
  uniform float uHit;
  varying vec2 vUv;
  varying vec3 vInfo; // alpha, kind, seed
  varying float vDepth;

  void main() {
    vec3 rnd = aSeed.yzw * 2.0 - 1.0;
    vec3 p;
    vec3 dir;
    vec2 size;
    float a;
    if (aKind < 0.5) {
      float u = fract(aSeed.x + uTime * (0.62 + aSeed.y * 0.12));
      float f = u * float(${PATH_N});
      int i = int(min(floor(f), float(${PATH_N - 1})));
      vec4 c = mix(uPath[i], uPath[i + 1], f - float(i));
      dir = uPath[i + 1].xyz - uPath[i].xyz;
      float t = c.w;
      p = c.xyz + rnd * (0.03 + 0.46 * t * t + 0.10 * t);
      p.y -= aSeed.w * t * t * 0.55;
      size = vec2(0.012 + 0.018 * aSeed.z, 0.09 + 0.20 * aSeed.y) * (0.8 + 0.5 * t);
      a = 0.72 * smoothstep(0.10, 0.45, t);
    } else if (aKind < 1.5) {
      float c = fract(aSeed.x + uTime * (1.3 + aSeed.y));
      float s = c * 0.62;
      float ang = aSeed.z * 6.2832;
      vec3 v = vec3(cos(ang) * (1.2 + 3.4 * aSeed.w), 1.4 + 3.6 * aSeed.y, sin(ang) * (1.2 + 3.4 * aSeed.w));
      p = uPath[${PATH_N}].xyz + v * s - vec3(0.0, 4.9 * s * s, 0.0);
      dir = v - vec3(0.0, 9.8 * s, 0.0);
      size = vec2(0.014 + 0.016 * aSeed.w, 0.05 + 0.08 * aSeed.y);
      a = (1.0 - c) * 0.8 * uHit;
    } else {
      float c = fract(aSeed.x + uTime * (0.9 + aSeed.y * 0.7));
      dir = vec3(0.0, 1.0, 0.0);
      if (aSeed.w < 0.25) {
        vec3 T = normalize(uPath[1].xyz - uPath[0].xyz + vec3(1e-5, 0.0, 0.0));
        p = T * (0.05 + c * 0.9) + rnd * 0.10 * c;
        size = vec2(0.05 + 0.22 * c);
        a = (1.0 - c) * 0.30;
      } else {
        int i = int(mix(0.55, 1.0, aSeed.z) * float(${PATH_N}));
        p = uPath[i].xyz + rnd * 0.45 + vec3(0.5, 0.25 - aSeed.y * 0.5, 0.2) * c;
        size = vec2((0.35 + 0.95 * c) * (0.6 + uPath[i].w * 0.7));
        a = sin(c * 3.1416) * 0.20 * smoothstep(0.25, 0.7, uPath[i].w);
      }
    }
    vec4 mv = viewMatrix * (modelMatrix * vec4(p, 1.0));
    vec2 ax = (viewMatrix * vec4(dir, 0.0)).xy;
    float len = length(ax);
    ax = len > 1e-4 ? ax / len : vec2(0.0, 1.0);
    if (aKind > 1.5) ax = vec2(0.0, 1.0);
    mv.xy += vec2(ax.y, -ax.x) * position.x * size.x + ax * position.y * size.y;
    vUv = position.xy;
    vDepth = -mv.z;
    vInfo = vec3(a * uFlow * smoothstep(0.15, 0.6, vDepth), aKind, aSeed.x);
    gl_Position = vInfo.x < 0.004 ? vec4(2.0, 2.0, 2.0, 1.0) : projectionMatrix * mv;
  }
`;

const SPRAY_FRAG = /* glsl */ `
  #define COVER 1.0
  ${GLSL_COMMON}
  ${WATER_LIGHT}
  varying vec2 vUv;
  varying vec3 vInfo;
  varying float vDepth;

  void main() {
    float r2 = dot(vUv, vUv);
    if (r2 > 1.0) discard;
    float soft = 1.0 - r2;
    float a = vInfo.x;
    if (vInfo.y > 1.5) {
      float n = n3(vec3(vUv * 1.9 + vInfo.z * 31.0, uTime * 1.6)) * 0.65 + n3(vec3(vUv * 4.3 - vInfo.z * 17.0, uTime * 2.2)) * 0.35;
      a *= soft * smoothstep(0.22, 0.72, n * 0.9 + soft * 0.32);
    } else {
      a *= smoothstep(0.0, 0.5, soft);
    }
    if (a < 0.004) discard;
    vec3 col = vec3(0.90, 0.96, 1.0) * waterLight(0.5);
    col = mix(col, uFogColor, fogAmount(vDepth));
    gl_FragColor = vec4(col, a);
    ${GLSL_OUTPUT}
  }
`;

const GROUND_VERT = /* glsl */ `
  varying vec2 vP;
  varying float vDepth;
  void main() {
    vP = position.xz;
    vec4 mv = modelViewMatrix * vec4(position, 1.0);
    vDepth = -mv.z;
    gl_Position = projectionMatrix * mv;
  }
`;

const GROUND_FRAG = /* glsl */ `
  #define COVER mix(0.15, 1.0, dust)
  ${GLSL_COMMON}
  uniform float uMarker; // dispatch ring strength, 0 inside 45 m
  uniform float uShock;  // blast progress 0..1, negative when there is none
  uniform vec3 uSun;
  uniform vec3 uSky;
  varying vec2 vP;
  varying float vDepth;

  void main() {
    float r = length(vP);
    float beat = fract(uTime * 0.55);
    float ring = exp(-pow((r - 3.6) / 0.16, 2.0)) * 0.55;
    ring += exp(-pow((r - mix(3.6, 6.2, beat)) / 0.28, 2.0)) * (1.0 - beat) * 0.40;
    float mark = ring * uMarker;

    float shock = 0.0;
    if (uShock >= 0.0) {
      float front = mix(1.5, 15.0, 1.0 - (1.0 - uShock) * (1.0 - uShock));
      float n = n3(vec3(vP * 0.9, uTime * 2.0)) * 0.6 + n3(vec3(vP * 2.3, uTime * 3.0)) * 0.4;
      float band = smoothstep(front - 3.4, front - 0.3, r) * (1.0 - smoothstep(front - 0.3, front + 0.15, r));
      shock = band * smoothstep(0.22, 0.75, n + band * 0.25) * (1.0 - uShock) * 0.85;
    }
    float a = clamp(mark + shock, 0.0, 1.0);
    if (a < 0.004) discard;
    float dust = shock / max(mark + shock, 1e-4);
    vec3 dusty = vec3(0.46, 0.38, 0.29) * (uSun * 0.7 + uSky) + vec3(1.6, 0.48, 0.09) * (1.0 - uShock) * (1.0 - uShock);
    vec3 col = mix(vec3(1.0, 0.20, 0.06), dusty, dust);
    col = mix(col, uFogColor, fogAmount(vDepth) * dust);
    gl_FragColor = vec4(col, a);
    ${GLSL_OUTPUT}
  }
`;

export class FireAndHoseSystem {
  constructor(scene, world, runtimeData, audio, onRadioMessage) {
    this.scene = scene;
    this.world = world;
    this.audio = audio;
    this.onRadioMessage = onRadioMessage || (() => {});
    this.isPhone = Boolean(world?.isPhone);

    this.targets = this._buildTargets(runtimeData);
    this.targetIndex = -1;
    this.knockdowns = 0;

    this.activeFire = null; // { target, pos, intensity (0..1), extinguished, radius }
    this.isSpraying = false;
    this.waterPressurePsi = 125;
    this.steamBoost = 0;
    this.smokeStage = SMOKE_STAGE.INCIPIENT;

    this._clock = 0;
    this._warmFrames = 3; // everything draws a few times at boot, so no shader compiles during play
    this._compartment = { heat: 0, vapor: 0, oxygen: 1, water: 0, vented: false, ventLimited: true, flashed: false, warned: false, preT: 0, fuse: 0, blastT: -1, blast: SMOKE_STAGE.BACKDRAFT_BLAST, outT: 0 };
    this._flameLevel = 0;
    this._breath = 0;

    this._buildSharedUniforms();
    this.fireGroup = new THREE.Group();
    this.fireGroup.name = "Pyrolysis_Fire_Rig";
    this.scene.add(this.fireGroup);
    // These share one position, so three.js draws them in creation order: smoke, then flames, then embers
    this._buildSmoke();
    this._buildFireVisuals();
    this._buildEmbers();
    this._buildHoseStream();
    this._buildGroundMarker();

    // Start with an active fire right near Station 9 / Hawthorne so [5] and fire combat work immediately!
    this.dispatchNextCall(true);
  }

  _buildTargets(runtimeData) {
    const out = [...FALLBACK_DISPATCH_TARGETS];
    const raw = Array.isArray(runtimeData?.dispatch_targets) ? runtimeData.dispatch_targets : [];
    for (const t of raw) {
      if (!t || !t.name) continue;
      const x = Number(t.x ?? 0);
      const z = Number(t.z ?? 0);
      if (Math.abs(x) > 1200 || Math.abs(z) > 1200) continue;
      out.push({
        name: String(t.name),
        category: String(t.category || "Structure Fire"),
        x,
        z,
        y: Number(t.y ?? this.world.sampleHeight(x, z)),
        eta_min: Number(t.eta_min ?? 1.2),
        dist_km: Number(t.dist_km ?? Math.hypot(x, z) / 1000),
      });
    }
    return out;
  }

  // ---- Shared resources ----
  _buildSharedUniforms() {
    const S = 128;
    const red = new Uint8Array(S * S);
    let s = 90210;
    for (let i = 0; i < red.length; i++) {
      s = (Math.imul(s, 1664525) + 1013904223) >>> 0;
      red[i] = s >>> 24;
    }
    const data = new Uint8Array(S * S * 4);
    for (let y = 0; y < S; y++) {
      for (let x = 0; x < S; x++) {
        const o = (y * S + x) * 4;
        data[o] = red[y * S + x];
        data[o + 1] = red[((y + 17) % S) * S + ((x + 37) % S)];
        data[o + 3] = 255;
      }
    }
    this.noiseTex = new THREE.DataTexture(data, S, S, THREE.RGBAFormat, THREE.UnsignedByteType);
    this.noiseTex.wrapS = this.noiseTex.wrapT = THREE.RepeatWrapping;
    this.noiseTex.minFilter = this.noiseTex.magFilter = THREE.LinearFilter;
    this.noiseTex.generateMipmaps = false;
    this.noiseTex.needsUpdate = true;

    // Materials hold these same objects, so setting a value once reaches all of them
    this._u = {
      uNoise: { value: this.noiseTex },
      uTime: { value: 0 },
      uFogColor: { value: new THREE.Color(0xb2cbe0) },
      uFogDensity: { value: 0.0004 },
      uSunDir: { value: new THREE.Vector3(0.4, 0.8, 0.3).normalize() },
      uSun: { value: new THREE.Color(0.75, 0.72, 0.66) },
      uSky: { value: new THREE.Color(0.3, 0.36, 0.44) },
      uGround: { value: new THREE.Color(0.1, 0.1, 0.09) },
      uHdr: { value: this.isPhone ? 0.62 : 1.0 }, // no bloom pass on the phone: keep flames under the tone mapper's white
      uLevel: { value: 0 },
      uTemp: { value: 1 },
      uGlow: { value: new THREE.Vector4(0, 2.2, 0, 0) },
      uBurst: { value: -1 },
      uPxScale: { value: 540 },
      uPath: { value: new Float32Array((PATH_N + 1) * 4) },
      uFlow: { value: 0 },
      uHit: { value: 0 },
      uFireLit: { value: 0 },
      uMarker: { value: 0 },
      uShock: { value: -1 },
    };
    this._bounds = new THREE.Sphere(new THREE.Vector3(), 60);
    this._camLocal = new THREE.Vector3(0, 6, 40);
    this._tmpV = new THREE.Vector3();
    this._tmpSize = new THREE.Vector2();
  }

  _material(vertexShader, fragmentShader, uniformNames, extra = {}) {
    const uniforms = {};
    for (const k of ["uNoise", "uTime", "uFogColor", "uFogDensity", ...uniformNames]) uniforms[k] = this._u[k];
    return new THREE.ShaderMaterial({
      uniforms,
      vertexShader,
      fragmentShader,
      defines: { OCTAVES: this.isPhone ? 3 : 4 },
      transparent: true,
      depthWrite: false,
      side: THREE.DoubleSide,
      forceSinglePass: true,
      blending: THREE.CustomBlending,
      blendEquation: THREE.AddEquation,
      blendSrc: THREE.OneFactor,
      blendDst: THREE.OneMinusSrcAlphaFactor,
      ...extra,
    });
  }

  _addMesh(parent, mesh, name) {
    mesh.name = name;
    mesh.frustumCulled = false; // vertices move in the shader, three.js cannot know where they end up
    mesh.geometry.boundingSphere = this._bounds;
    mesh.castShadow = false;
    mesh.receiveShadow = false;
    parent.add(mesh);
    return mesh;
  }

  _quad(y0) {
    const g = new THREE.InstancedBufferGeometry();
    g.setAttribute("position", new THREE.BufferAttribute(new Float32Array([-1, y0, 0, 1, y0, 0, 1, 1, 0, -1, 1, 0]), 3));
    g.setIndex([0, 1, 2, 0, 2, 3]);
    return g;
  }

  // ---- Smoke: one pool of puffs, simulated on the CPU, sorted back to front, drawn in one call ----
  _buildSmoke() {
    const n = (this.smokeMax = this.isPhone ? 54 : 98);
    this._puffs = [];
    for (let i = 0; i < n; i++) {
      this._puffs.push({ alive: false, x: 0, y: 0, z: 0, vx: 0, vy: 0, vz: 0, r: 1, grow: 0, age: 0, life: 1, cr: 0, cg: 0, cb: 0, dens: 0, heat: 0, cool: 1, drag: 0.6, seed: 0, rot: 0, spin: 0, soot: false, depth: 0 });
    }
    this._order = this._puffs.slice();
    this._emitAcc = 0;
    this._steamAcc = 0;

    const g = this._quad(-1);
    this._puffData = new Float32Array(n * P_STRIDE);
    this._puffBuffer = new THREE.InstancedInterleavedBuffer(this._puffData, P_STRIDE, 1);
    this._puffBuffer.setUsage(THREE.DynamicDrawUsage);
    g.setAttribute("aPos", new THREE.InterleavedBufferAttribute(this._puffBuffer, 4, 0));
    g.setAttribute("aColor", new THREE.InterleavedBufferAttribute(this._puffBuffer, 4, 4));
    g.setAttribute("aMisc", new THREE.InterleavedBufferAttribute(this._puffBuffer, 4, 8));
    g.instanceCount = 0;

    const mat = this._material(SMOKE_VERT, SMOKE_FRAG, ["uSunDir", "uSun", "uSky", "uGround", "uGlow", "uHdr"]);
    this.smokeMesh = this._addMesh(this.fireGroup, new THREE.Mesh(g, mat), "Reading_Smoke_Plume");
    this.smokeMesh.onBeforeRender = (renderer, _scene, camera) => {
      this._camLocal.setFromMatrixPosition(camera.matrixWorld).sub(this.fireGroup.position);
      renderer.getDrawingBufferSize(this._tmpSize);
      this._u.uPxScale.value = this._tmpSize.y * 0.5;
    };
  }

  // ---- Flames + firelight ----
  _buildFireVisuals() {
    // These two stay in the scene for good: changing the number of lights would recompile every material in the city
    this.fireLight = new THREE.PointLight(0xff741c, 0, 58, 1.5);
    this.fireLight.position.set(0, 3.6, 0);
    this.fireGroup.add(this.fireLight);
    this.fireBounceLight = new THREE.PointLight(0xff420a, 0, 32, 1.8);
    this.fireBounceLight.position.set(0, 1.1, 0);
    this.fireGroup.add(this.fireBounceLight);

    const n = this.isPhone ? 15 : 27;
    const a = new Float32Array(n * 4);
    const b = new Float32Array(n * 4);
    for (let i = 0; i < n; i++) {
      const rank = i / n; // low ranks are the middle of the fire and light first
      const ang = i * 2.39996;
      const rad = Math.sqrt(rank) * 3.5;
      const core = 1 - rank;
      a.set([Math.cos(ang) * rad, Math.sin(ang) * rad, Math.random() * 7, rank], i * 4);
      b.set([(1.3 + Math.random() * 0.7) * (this.isPhone ? 1.25 : 1), (3.4 + core * 3.4) * (0.8 + Math.random() * 0.4), 1.25 + Math.random() * 0.7, core], i * 4);
    }
    const g = this._quad(0);
    g.setAttribute("aA", new THREE.InstancedBufferAttribute(a, 4));
    g.setAttribute("aB", new THREE.InstancedBufferAttribute(b, 4));
    g.instanceCount = n;
    this.flameMesh = this._addMesh(this.fireGroup, new THREE.Mesh(g, this._material(FLAME_VERT, FLAME_FRAG, ["uLevel", "uTemp", "uHdr"])), "Flames");
  }

  _buildEmbers() {
    const drift = this.isPhone ? 76 : 140;
    const burst = this.isPhone ? 150 : 190;
    const n = drift + burst;
    const seed = new Float32Array(n * 4);
    const kind = new Float32Array(n);
    for (let i = 0; i < seed.length; i++) seed[i] = Math.random();
    kind.fill(1, drift);
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.BufferAttribute(new Float32Array(n * 3), 3));
    g.setAttribute("aSeed", new THREE.BufferAttribute(seed, 4));
    g.setAttribute("aKind", new THREE.BufferAttribute(kind, 1));
    this._emberDrift = drift;
    this._emberTotal = n;
    const mat = this._material(EMBER_VERT, EMBER_FRAG, ["uLevel", "uBurst", "uPxScale", "uHdr"]);
    this.emberPoints = this._addMesh(this.fireGroup, new THREE.Points(g, mat), "Embers");
  }

  // ---- Dispatch marker and blast dust ring share one ground sheet that follows the terrain ----
  _buildGroundMarker() {
    this.beaconGroup = new THREE.Group();
    const g = new THREE.PlaneGeometry(32, 32, 14, 14).rotateX(-Math.PI / 2);
    const mat = this._material(GROUND_VERT, GROUND_FRAG, ["uMarker", "uShock", "uSun", "uSky"]);
    this.groundMesh = this._addMesh(this.beaconGroup, new THREE.Mesh(g, mat), "Incident_Ground_Ring");
    this.scene.add(this.beaconGroup);
  }

  _drapeGroundMarker(fp) {
    const pos = this.groundMesh.geometry.attributes.position;
    for (let i = 0; i < pos.count; i++) {
      pos.setY(i, this.world.sampleHeight(fp.x + pos.getX(i), fp.z + pos.getZ(i)) - fp.y + 0.28);
    }
    pos.needsUpdate = true;
  }

  // ---- Hose stream: a tube that reads its centre line from uniforms, plus one batch of droplets, splash and mist ----
  _buildHoseStream() {
    this.hoseGroup = new THREE.Group();
    this.hoseGroup.name = "Pressurized_Water_Stream";
    this.scene.add(this.hoseGroup);

    const sides = this.isPhone ? 7 : 12;
    const pos = [];
    const uv = [];
    const idx = [];
    for (let i = 0; i <= PATH_N; i++) {
      for (let k = 0; k <= sides; k++) {
        const ang = (k / sides) * TAU;
        pos.push(Math.cos(ang), Math.sin(ang), i);
        uv.push(k / sides, i / PATH_N);
        if (i < PATH_N && k < sides) {
          const o = i * (sides + 1) + k;
          idx.push(o, o + sides + 1, o + 1, o + 1, o + sides + 1, o + sides + 2);
        }
      }
    }
    const tube = new THREE.BufferGeometry();
    tube.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
    tube.setAttribute("uv", new THREE.Float32BufferAttribute(uv, 2));
    tube.setIndex(idx);
    const waterUniforms = ["uPath", "uFlow", "uSunDir", "uSun", "uSky", "uFireLit"];
    this.waterMesh = this._addMesh(this.hoseGroup, new THREE.Mesh(tube, this._material(WATER_VERT, WATER_FRAG, waterUniforms, { side: THREE.FrontSide })), "Water_Stream");

    const counts = this.isPhone ? [90, 34, 16] : [170, 64, 30];
    const n = counts[0] + counts[1] + counts[2];
    const seed = new Float32Array(n * 4);
    const kind = new Float32Array(n);
    for (let i = 0; i < seed.length; i++) seed[i] = Math.random();
    kind.fill(1, counts[0], counts[0] + counts[1]);
    kind.fill(2, counts[0] + counts[1]);
    const g = this._quad(-1);
    g.setAttribute("aSeed", new THREE.InstancedBufferAttribute(seed, 4));
    g.setAttribute("aKind", new THREE.InstancedBufferAttribute(kind, 1));
    g.instanceCount = n;
    this.sprayMesh = this._addMesh(this.hoseGroup, new THREE.Mesh(g, this._material(SPRAY_VERT, SPRAY_FRAG, [...waterUniforms, "uHit"])), "Water_Spray");

    // What left the nozzle and when (time, origin, velocity). Water keeps the aim it left with, so a sweep bends the stream
    this._hist = new Float32Array(HIST_N * 7);
    this._histHead = -1;
    this._histCount = 0;
    this._flowStart = -1;
    this._flowStop = -1;
    this._sample = new Float32Array(3);
  }

  dispatchNextCall(silent = false) {
    this.targetIndex = (this.targetIndex + 1) % this.targets.length;
    const t = this.targets[this.targetIndex];
    const y = this.world.sampleHeight(t.x, t.z);
    this.activeFire = {
      target: t,
      pos: new THREE.Vector3(t.x, y, t.z),
      intensity: 1.0,
      extinguished: false,
      radius: 5.8,
    };
    this.steamBoost = 0;
    this.fireGroup.position.copy(this.activeFire.pos);
    this.beaconGroup.position.copy(this.activeFire.pos);
    this._drapeGroundMarker(this.activeFire.pos);
    this._resetCompartment(t);

    if (!silent) {
      this.audio?.playDispatchTone();
      this.onRadioMessage(`BOEC Dispatch: Engine 9 respond Code 3 — ${t.name} (${t.category})`);
    }
    return this.activeFire;
  }

  getActiveFirePosition() {
    return this.activeFire ? this.activeFire.pos.clone() : null;
  }

  getSafeStagingPose() {
    if (!this.activeFire) return null;
    const fp = this.activeFire.pos;
    const dx = -36 - fp.x;
    const dz = -4 - fp.z;
    const len = Math.hypot(dx, dz) || 1;
    const sx = fp.x + (dx / len) * 19.0;
    const sz = fp.z + (dz / len) * 19.0;
    const sy = this.world.sampleDriveHeight(sx, sz);
    const yaw = Math.atan2(sx - fp.x, sz - fp.z);
    return { x: sx, y: sy, z: sz, yaw };
  }

  // ---- Compartment model: heat, unburned fuel vapour, oxygen and hose water decide what the smoke looks like ----
  _resetCompartment(target) {
    const c = this._compartment;
    c.heat = 0.04;
    c.vapor = 0;
    c.oxygen = 1;
    c.water = 0;
    c.vented = false;
    // A vehicle or a stove has air all round it: it flashes over. A closed building starves and waits for a door to open
    c.ventLimited = !/vehicle|electrical|grease/i.test(target.category);
    c.flashed = false;
    c.warned = false;
    c.preT = 0;
    c.fuse = 0;
    c.blastT = -1;
    c.outT = 0;
    this.smokeStage = SMOKE_STAGE.INCIPIENT;
    this._flameLevel = 0.2;
    this._emitAcc = 0;
    for (const p of this._puffs) p.alive = false;
  }

  _stepCompartment(dt, dist, hitFire) {
    const fire = this.activeFire;
    const c = this._compartment;
    c.water = hitFire ? Math.min(1, c.water + dt * 3.2) : Math.max(0, c.water - dt * 0.45);

    if (c.blastT >= 0) {
      c.blastT += dt;
      if (c.blastT > 3.4) c.blastT = -1;
    }
    if (fire.extinguished) {
      c.outT += dt;
      c.heat = Math.max(0, c.heat - dt * 0.12);
      this.smokeStage = c.outT < 5.5 ? SMOKE_STAGE.STEAM_KNOCKDOWN : SMOKE_STAGE.INCIPIENT;
      return;
    }

    const burn = 0.3 + 0.7 * c.oxygen;
    c.heat = clamp01(c.heat + dt * (0.1 * (0.3 + c.heat) * burn * (1.08 - c.heat) - 0.6 * c.water * c.heat));
    if (c.heat > 0.3) c.vapor = clamp01(c.vapor + dt * 0.075 * c.heat);
    if (c.vented || !c.ventLimited) {
      c.oxygen = Math.min(0.9, c.oxygen + dt * 0.5);
    } else {
      c.oxygen = Math.max(0.08, c.oxygen - dt * 0.062 * c.heat);
      if (dist > 90) c.oxygen = Math.max(c.oxygen, 0.34); // nobody near enough to see it: wait with the finale
    }

    if (c.blastT >= 0 && (c.blastT < 1.3 || c.water < 0.22)) {
      this.smokeStage = c.blast;
    } else if (c.water > 0.22) {
      this.smokeStage = SMOKE_STAGE.STEAM_KNOCKDOWN;
      c.preT = 0;
      c.fuse = 0;
    } else if (c.fuse > 0 || (!c.vented && c.ventLimited && c.oxygen < 0.24 && c.vapor > 0.5 && c.heat > 0.5 && fire.intensity > 0.6)) {
      this.smokeStage = SMOKE_STAGE.PRE_BACKDRAFT;
      c.preT += dt;
      if (!c.warned) {
        c.warned = true;
        this.onRadioMessage("Engine 9 — heavy yellow-grey pulsing smoke, backdraft conditions!");
      }
      // Someone at the door lets the air in; otherwise a window fails on its own
      const limit = c.fuse > 0 ? c.fuse : dist < 17 ? 4.0 : 11.0;
      if (c.preT >= limit) this._deflagrate(SMOKE_STAGE.BACKDRAFT_BLAST, dist);
    } else if (!c.ventLimited && !c.flashed && c.heat > 0.93 && c.vapor > 0.7 && dist < 90 && fire.intensity > 0.6) {
      this._deflagrate(SMOKE_STAGE.FLASHOVER, dist);
    } else if (c.heat < 0.24) {
      this.smokeStage = SMOKE_STAGE.INCIPIENT;
    } else if (c.heat < 0.56) {
      this.smokeStage = SMOKE_STAGE.PYROLYSIS_BROWN;
    } else {
      this.smokeStage = SMOKE_STAGE.TURBULENT_BLACK;
    }
  }

  /** Runs the whole finale on demand: about 2.5 s of breathing smoke, then the smoke explosion. */
  triggerBackdraftDemo() {
    if (!this.activeFire || this.activeFire.extinguished) this.dispatchNextCall(true);
    const c = this._compartment;
    this.activeFire.intensity = 1.0;
    c.heat = 0.9;
    c.vapor = 1;
    c.oxygen = 0.12;
    c.water = 0;
    c.vented = false;
    c.warned = false;
    c.blastT = -1;
    c.preT = 0;
    c.fuse = 2.5;
    return this.activeFire;
  }

  _deflagrate(kind, dist) {
    const c = this._compartment;
    const backdraft = kind === SMOKE_STAGE.BACKDRAFT_BLAST;
    c.blast = kind;
    c.blastT = 0;
    c.fuse = 0;
    c.preT = 0;
    c.vented = true;
    c.flashed = true;
    c.heat = 1;
    c.vapor = 0.4;
    c.oxygen = 0.9;
    this.smokeStage = kind;

    // Fireball: v0 / drag = reach, so 2.7/s of drag takes these 10-14 m out before they turn to soot
    const n = Math.round((this.isPhone ? 17 : 30) * (backdraft ? 1 : 0.75));
    for (let i = 0; i < n; i++) {
      const ang = (i / n) * TAU + Math.random() * 0.5;
      const el = Math.pow(Math.random(), 1.4) * 1.35;
      const v = (backdraft ? 21 : 16) + Math.random() * 9;
      const p = this._spawnPuff();
      p.x = Math.cos(ang) * 0.9;
      p.y = 1.8 + Math.random() * 1.6;
      p.z = Math.sin(ang) * 0.9;
      p.vx = Math.cos(ang) * Math.cos(el) * v;
      p.vy = Math.sin(el) * v * 0.85 + 1.5;
      p.vz = Math.sin(ang) * Math.cos(el) * v;
      p.drag = 2.7;
      p.r = 1.1 + Math.random() * 0.8;
      p.grow = 2.1 + Math.random() * 0.9;
      p.life = 2.6 + Math.random() * 1.6;
      p.cr = p.cg = p.cb = 0.045;
      p.dens = 1;
      p.heat = 1.25;
      p.cool = 0.62 + Math.random() * 0.45;
      p.soot = true;
    }
    this.onRadioMessage(
      backdraft
        ? "Engine 9 — BACKDRAFT! Smoke explosion, all crews back out of the collapse zone!"
        : "Engine 9 — FLASHOVER! Everything's lit off, hit it from outside!"
    );
    this._playBlast(dist);
  }

  _playBlast(dist) {
    const a = this.audio;
    if (!a?.unlocked || !a.ctx || !a.nodes?.master || !a._noiseBurst) return;
    const near = clamp01(1.1 - dist / 140);
    if (near <= 0.02) return;
    a._noiseBurst(2.4, "lowpass", 130, 0.7, 1.5 * near);
    a._noiseBurst(1.1, "lowpass", 620, 0.4, 0.6 * near);
  }

  // ---- Puff pool ----
  _spawnPuff() {
    let best = this._puffs[0];
    let bestScore = -1;
    for (const p of this._puffs) {
      if (!p.alive) {
        best = p;
        break;
      }
      const score = p.age / p.life;
      if (score > bestScore) {
        bestScore = score;
        best = p;
      }
    }
    best.alive = true;
    best.age = 0;
    best.heat = 0;
    best.cool = 1;
    best.drag = 0.55;
    best.soot = false;
    best.seed = Math.random() * 60;
    best.rot = Math.random() * TAU;
    best.spin = (Math.random() - 0.5) * 0.5;
    return best;
  }

  _emitStagePuff(look, strength) {
    const p = this._spawnPuff();
    const big = this.isPhone ? 1.22 : 1; // fewer puffs, so each covers more
    const ang = Math.random() * TAU;
    const rad = look.ring * (0.35 + 0.65 * Math.random());
    const jitter = 0.8 + Math.random() * 0.4;
    p.x = Math.cos(ang) * rad;
    p.z = Math.sin(ang) * rad;
    p.y = look.y * (0.75 + Math.random() * 0.5);
    p.vx = Math.cos(ang) * look.out * jitter;
    p.vz = Math.sin(ang) * look.out * jitter;
    p.vy = look.rise * jitter * (0.6 + 0.4 * strength);
    p.r = look.r0 * (0.8 + Math.random() * 0.45) * big;
    p.grow = look.grow * (0.8 + Math.random() * 0.4) * big;
    p.life = look.life * (0.85 + Math.random() * 0.3);
    const shade = 0.82 + Math.random() * 0.36;
    p.cr = look.rgb[0] * shade;
    p.cg = look.rgb[1] * shade;
    p.cb = look.rgb[2] * shade;
    p.dens = look.dens * (0.55 + 0.45 * strength);
    p.heat = look.hot * (0.6 + Math.random() * 0.8);
    p.cool = 1.0;
    p.soot = this.smokeStage !== SMOKE_STAGE.STEAM_KNOCKDOWN;
    if (this.smokeStage === SMOKE_STAGE.PRE_BACKDRAFT && Math.random() < 0.45) {
      p.cr = 0.11;
      p.cg = 0.1;
      p.cb = 0.085;
    }
    return p;
  }

  /** x, y, z in world metres. Steam where water meets fire, a short puff of spray where it meets the street. */
  _emitImpactPuff(x, y, z, steam) {
    const o = this.fireGroup.position;
    const p = this._spawnPuff();
    p.x = x - o.x + (Math.random() - 0.5) * 0.8;
    p.y = y - o.y + 0.2;
    p.z = z - o.z + (Math.random() - 0.5) * 0.8;
    p.vx = (Math.random() - 0.5) * 2.4;
    p.vz = (Math.random() - 0.5) * 2.4;
    p.vy = steam ? 4.2 + Math.random() * 2.4 : 0.7 + Math.random() * 0.6;
    p.r = steam ? 0.7 : 0.3;
    p.grow = steam ? 1.5 : 0.8;
    p.life = steam ? 2.6 + Math.random() : 0.8;
    p.cr = STEAM_RGB[0];
    p.cg = STEAM_RGB[1];
    p.cb = STEAM_RGB[2];
    p.dens = steam ? 0.85 : 0.22;
  }

  _stepSmoke(dt) {
    const c = this._compartment;
    const fire = this.activeFire;
    const look = STAGE_LOOK[this.smokeStage];
    const steam = this.smokeStage === SMOKE_STAGE.STEAM_KNOCKDOWN;
    const pre = this.smokeStage === SMOKE_STAGE.PRE_BACKDRAFT;

    // A starved compartment breathes: pushes smoke out, then pulls it back in
    this._breath = pre ? Math.sin(c.preT * 3.4) : 0;

    let strength = fire.extinguished ? (steam ? 1 - c.outT / 7 : Math.max(0, 0.9 - (c.outT - 5.5) / 16)) : steam ? 1 : 0.45 + 0.55 * fire.intensity;
    let rate = (this.isPhone ? 7.6 : 13.8) * look.rate * (fire.extinguished ? strength : 1);
    if (pre) rate *= Math.max(0, 0.45 + this._breath * 1.5);
    this._emitAcc = Math.min(this._emitAcc + dt * rate, 4);
    while (this._emitAcc >= 1) {
      this._emitAcc -= 1;
      if (strength > 0.03) this._emitStagePuff(look, clamp01(strength));
    }

    const whiten = steam && !fire.extinguished ? dt * 1.7 : 0;
    const damp = this._breath;
    for (const p of this._puffs) {
      if (!p.alive) continue;
      p.age += dt;
      if (p.age >= p.life) {
        p.alive = false;
        continue;
      }
      const k = Math.exp(-p.drag * dt);
      const lift = Math.max(p.y, 0);
      const windX = 0.3 + Math.min(lift, 34) * 0.085;
      p.vx = windX + (p.vx - windX) * k;
      p.vz = windX * 0.36 + (p.vz - windX * 0.36) * k;
      const rise = pre ? 1.5 : p.heat > 0.3 ? 5.5 : 3.1;
      p.vy = rise + (p.vy - rise) * k;
      if (pre && p.y < 8 && p.age < 3) {
        const d = Math.hypot(p.x, p.z) + 0.5;
        const pull = damp * 7.5 * dt;
        p.vx += (p.x / d) * pull;
        p.vz += (p.z / d) * pull;
        p.vy += damp * 2.4 * dt;
      }
      // Slow eddies, so neighbours do not rise in formation
      const e = 0.9 * dt;
      p.vx += Math.sin(p.y * 0.42 + p.seed + this._clock * 0.9) * e;
      p.vz += Math.cos(p.y * 0.37 + p.seed * 1.7 + this._clock * 0.8) * e;
      p.x += p.vx * dt;
      p.y += p.vy * dt;
      p.z += p.vz * dt;
      if (p.y < 0.3) p.y = 0.3;
      p.r += p.grow * dt;
      p.grow *= Math.exp(-0.12 * dt);
      p.rot += p.spin * dt;
      if (p.heat > 0) p.heat = Math.max(0, p.heat - p.cool * dt);
      if (whiten > 0 && p.soot && p.y < 16) {
        p.cr += (STEAM_RGB[0] - p.cr) * whiten;
        p.cg += (STEAM_RGB[1] - p.cg) * whiten;
        p.cb += (STEAM_RGB[2] - p.cb) * whiten;
      }
      const dx = p.x - this._camLocal.x;
      const dy = p.y - this._camLocal.y;
      const dz = p.z - this._camLocal.z;
      p.depth = dx * dx + dy * dy + dz * dz;
    }

    // Insertion sort, far to near: the order barely changes between frames, so this is close to one pass
    const o = this._order;
    for (let i = 1; i < o.length; i++) {
      const p = o[i];
      let j = i - 1;
      while (j >= 0 && o[j].depth < p.depth) {
        o[j + 1] = o[j];
        j--;
      }
      o[j + 1] = p;
    }
    const d = this._puffData;
    let n = 0;
    for (const p of o) {
      if (!p.alive) continue;
      const u = p.age / p.life;
      const i = n * P_STRIDE;
      d[i] = p.x;
      d[i + 1] = p.y;
      d[i + 2] = p.z;
      d[i + 3] = p.r;
      d[i + 4] = p.cr;
      d[i + 5] = p.cg;
      d[i + 6] = p.cb;
      d[i + 7] = p.dens * smooth01(0, 0.07, u + p.heat) * (1 - smooth01(0.5, 1, u));
      d[i + 8] = p.seed;
      d[i + 9] = p.rot;
      d[i + 10] = p.heat;
      d[i + 11] = p.age;
      n++;
    }
    this.smokeMesh.geometry.instanceCount = n;
    this.smokeMesh.visible = n > 0 || this._warmFrames > 0;
    if (n > 0) this._puffBuffer.needsUpdate = true;
  }

  // ---- Hose stream ----
  _recordNozzle(origin, aim) {
    const h = this._hist;
    const now = this._clock;
    // At very high frame rates keep overwriting the newest entry, so the buffer always spans a whole flight
    const prev = (this._histHead + HIST_N - 1) % HIST_N;
    if (this._histCount < 2 || now - h[prev * 7] > 1 / 130) {
      this._histHead = (this._histHead + 1) % HIST_N;
      this._histCount = Math.min(this._histCount + 1, HIST_N);
    }
    const i = this._histHead * 7;
    h[i] = now;
    h[i + 1] = origin.x;
    h[i + 2] = origin.y;
    h[i + 3] = origin.z;
    h[i + 4] = aim.x * WATER_SPEED;
    h[i + 5] = aim.y * WATER_SPEED + WATER_LOFT;
    h[i + 6] = aim.z * WATER_SPEED;
  }

  /** World position of the water that left the nozzle `age` seconds ago, into this._sample. */
  _streamAt(age) {
    const h = this._hist;
    const want = this._clock - age;
    let hi = this._histHead;
    let lo = hi;
    for (let n = 1; n < this._histCount && h[lo * 7] > want; n++) {
      hi = lo;
      lo = (lo + HIST_N - 1) % HIST_N;
    }
    const a = lo * 7;
    const b = hi * 7;
    const span = h[b] - h[a];
    const f = span > 1e-6 ? clamp01((want - h[a]) / span) : 0;
    const out = this._sample;
    for (let k = 0; k < 3; k++) {
      const o = h[a + 1 + k] + (h[b + 1 + k] - h[a + 1 + k]) * f;
      const v = h[a + 4 + k] + (h[b + 4 + k] - h[a + 4 + k]) * f;
      out[k] = o + v * age;
    }
    out[1] -= 0.5 * WATER_GRAVITY * age * age;
    return out;
  }

  /** Lays out the stream and reports whether it reaches the fire. */
  _stepStream(dt, spraying, origin, aim) {
    const u = this._u;
    if (spraying && origin && aim) {
      if (this._flowStart < 0 || this._flowStop >= 0) {
        this._flowStart = this._clock;
        this._flowStop = -1;
        this._histCount = 0;
      }
      this._recordNozzle(origin, aim);
      this.hoseGroup.position.copy(origin);
    } else if (this._flowStart >= 0 && this._flowStop < 0) {
      this._flowStop = this._clock;
    }

    const ageMin = this._flowStop >= 0 ? this._clock - this._flowStop : 0;
    const running = this._flowStart >= 0 && ageMin < WATER_FLIGHT_S;
    if (!running) {
      this._flowStart = -1;
      this._flowStop = -1;
      u.uFlow.value = 0;
      u.uHit.value = 0;
      this.hoseGroup.visible = this._warmFrames > 0;
      return false;
    }

    const fire = this.activeFire;
    const ageMax = Math.min(WATER_FLIGHT_S, this._clock - this._flowStart);
    const burning = fire && !fire.extinguished;
    const STEPS = 44;
    let end = ageMax;
    let landed = false;
    let hitFire = false;
    let prevAge = ageMin;
    let prevGap = 1;
    for (let k = 0; k <= STEPS; k++) {
      const age = ageMin + ((ageMax - ageMin) * k) / STEPS;
      const s = this._streamAt(age);
      if (burning) {
        const dx = s[0] - fire.pos.x;
        const dz = s[2] - fire.pos.z;
        const r2 = dx * dx + dz * dz;
        if (r2 < fire.radius * fire.radius && Math.abs(s[1] - fire.pos.y - 2.2) < 5.5) {
          hitFire = true;
          if (r2 < 3.2) {
            end = age; // soaks into the seat of the fire
            landed = true;
            break;
          }
        }
      }
      const gap = s[1] - this.world.sampleHeight(s[0], s[2]) - 0.06;
      if (gap <= 0) {
        end = k > 0 ? prevAge + (age - prevAge) * (prevGap / Math.max(prevGap - gap, 1e-4)) : age;
        landed = true;
        break;
      }
      prevAge = age;
      prevGap = gap;
    }

    const o = this.hoseGroup.position;
    const path = u.uPath.value;
    for (let i = 0; i <= PATH_N; i++) {
      const age = ageMin + ((end - ageMin) * i) / PATH_N;
      const s = this._streamAt(age);
      path[i * 4] = s[0] - o.x;
      path[i * 4 + 1] = s[1] - o.y;
      path[i * 4 + 2] = s[2] - o.z;
      path[i * 4 + 3] = age / WATER_FLIGHT_S;
    }
    u.uFlow.value = 1 - smooth01(0.7, 1, ageMin / WATER_FLIGHT_S);
    u.uHit.value = landed ? 1 : 0;
    this.hoseGroup.visible = true;

    if (landed) {
      this._steamAcc = Math.min(this._steamAcc + dt * (hitFire ? (this.isPhone ? 5 : 9) : 5), 3);
      while (this._steamAcc >= 1) {
        this._steamAcc -= 1;
        const s = this._streamAt(end);
        this._emitImpactPuff(s[0], s[1], s[2], hitFire);
      }
    }
    return hitFire;
  }

  // ---- Light the shaders with the world's own sun, sky and fog, whatever the weather ----
  _syncLighting() {
    const w = this.world;
    const u = this._u;
    if (w.sunDir) u.uSunDir.value.copy(w.sunDir);
    if (w.sunLight) u.uSun.value.copy(w.sunLight.color).multiplyScalar(w.sunLight.intensity / Math.PI);
    if (w.hemiLight) {
      const k = w.hemiLight.intensity / Math.PI + (this.scene.environmentIntensity ?? 0.7) * 0.34;
      u.uSky.value.copy(w.hemiLight.color).multiplyScalar(k);
      u.uGround.value.copy(w.hemiLight.groundColor).multiplyScalar(k);
      // Smoke scatters light many times over, which washes most of the blue out of its shadows
      const sky = u.uSky.value;
      const grey = (sky.r + sky.g + sky.b) / 3;
      sky.r += (grey - sky.r) * 0.6;
      sky.g += (grey - sky.g) * 0.6;
      sky.b += (grey - sky.b) * 0.6;
      u.uGround.value.lerp(sky, 0.45);
    }
    const fog = this.scene.fog;
    if (fog) {
      u.uFogColor.value.copy(fog.color);
      u.uFogDensity.value = fog.density ?? 0;
    }
  }

  update(dt, time, spraying, nozzleOrigin, aimDir, listenerPos) {
    this.isSpraying = spraying;
    this._clock += dt;
    if (this._warmFrames > 0) this._warmFrames--;
    this.steamBoost = Math.max(0, this.steamBoost - dt * 0.8);
    const u = this._u;
    u.uTime.value = this._clock;
    this._syncLighting();

    const fire = this.activeFire;
    const dist = fire && listenerPos ? listenerPos.distanceTo(fire.pos) : 999;

    // 1. Water
    const hitFire = this._stepStream(dt, spraying, nozzleOrigin, aimDir);

    // 2. Knockdown
    if (hitFire) {
      fire.intensity = Math.max(0, fire.intensity - KNOCKDOWN_PER_S * dt);
      this.steamBoost = Math.min(1.0, this.steamBoost + dt * 2.4);
      if (fire.intensity <= 0.02) {
        fire.intensity = 0;
        fire.extinguished = true;
        this.knockdowns++;
        this.steamBoost = 1.0;
        this.audio?.playKnockdownChime();
        this.onRadioMessage(`Engine 9 to Dispatch: Fire under control at ${fire.target.name}! Press [N] for next 911 call.`);
      }
    }

    // 3. Smoke, flames, embers, firelight
    if (fire) {
      this._stepCompartment(dt, dist, hitFire);
      this._stepSmoke(dt);

      const c = this._compartment;
      const inten = fire.intensity;
      const blastT = c.blastT;
      const flash = blastT >= 0 ? Math.exp(-blastT * 2.6) * Math.min(1, blastT * 14 + 0.3) : 0;
      let want = STAGE_LOOK[this.smokeStage].flame * inten;
      if (this.smokeStage === SMOKE_STAGE.PRE_BACKDRAFT) want *= 1 - this._breath * 0.45;
      this._flameLevel += (want - this._flameLevel) * Math.min(1, dt * (blastT >= 0 || hitFire ? 9 : 1.6));
      const level = inten > 0.01 ? this._flameLevel : 0;
      const t = this._clock;
      const flicker = 0.8 + Math.sin(t * 17.3) * 0.11 + Math.sin(t * 31.7) * 0.07 + Math.cos(t * 9.1) * 0.06;

      u.uLevel.value = level;
      u.uTemp.value = Math.min(1.1, 0.62 + 0.38 * level + flash * 0.2);
      u.uGlow.value.w = level * 1.15 * flicker + flash * 5.5;
      u.uGlow.value.y = 1.8 + level * 1.2;
      u.uFireLit.value = smooth01(45, 8, dist) * (level * 0.16 * flicker + flash * 1.2);
      u.uBurst.value = blastT;
      u.uShock.value = blastT >= 0 && blastT < 1.15 ? blastT / 1.15 : -1;

      this.fireLight.intensity = 74 * level * flicker + 620 * flash;
      this.fireBounceLight.intensity = 30 * level * (0.85 + Math.sin(t * 23.4) * 0.15) + 260 * flash;

      const warm = this._warmFrames > 0;
      this.flameMesh.visible = level > 0.01 || warm;
      this.emberPoints.visible = level > 0.04 || blastT >= 0 || warm;
      this.emberPoints.geometry.setDrawRange(0, blastT >= 0 || warm ? this._emberTotal : this._emberDrift);

      // Dispatch ring: only a guide from far off, gone by 45 m
      u.uMarker.value = fire.extinguished ? 0 : smooth01(45, 80, dist) * (0.55 + 0.25 * Math.sin(t * 2.6));
      this.beaconGroup.visible = u.uMarker.value > 0.004 || u.uShock.value >= 0 || warm;

      if (listenerPos && this.audio) {
        const near = Math.max(0, 1 - dist / 65);
        this.audio.setFireRoar(inten > 0.02 ? near * Math.min(1.8, Math.max(inten * Math.min(1, 0.35 + level * 0.65), flash * 1.8)) : 0);
      }
    }

    this.audio?.setHoseFlow(spraying ? 1.0 : 0.0);
  }

  getHudState(playerPos) {
    if (!this.activeFire) {
      return { name: "Standby — Press [N]", category: "FMA 09 Ready", distM: 0, intensityPct: 0, knockdowns: this.knockdowns };
    }
    const distM = playerPos ? Math.round(playerPos.distanceTo(this.activeFire.pos)) : 0;
    return {
      name: this.activeFire.target.name,
      category: this.activeFire.extinguished ? "UNDER CONTROL" : this.activeFire.target.category,
      distM,
      intensityPct: Math.round(this.activeFire.intensity * 100),
      knockdowns: this.knockdowns,
    };
  }
}
