<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from "vue";

interface GalaxyParticle {
  radius: number;
  angle: number;
  arm: number;
  spread: number;
  depth: number;
  size: number;
  alpha: number;
  hue: number;
  phase: number;
}
interface BackgroundStar {
  x: number;
  y: number;
  size: number;
  alpha: number;
  phase: number;
}
interface OrbitingBody {
  orbit: number;
  phase: number;
  speed: number;
  size: number;
  tilt: number;
  hue: number;
  ring: boolean;
  kind: "gas" | "rocky" | "ocean";
}

const canvas = ref<HTMLCanvasElement | null>(null);
const host = ref<HTMLDivElement | null>(null);
const particleCount = 920;
const armCount = 4;
const particles: GalaxyParticle[] = [];
const stars: BackgroundStar[] = [];
const planets: OrbitingBody[] = [
  // Muted jewel tones are sampled from Feather Memory's rose / sage / plum palette.
  { orbit: 0.67, phase: 0.35, speed: 0.23, size: 6.2, tilt: 0.42, hue: 190, ring: true, kind: "gas" },
  { orbit: 0.83, phase: 2.55, speed: -0.16, size: 5.5, tilt: 0.58, hue: 337, ring: false, kind: "rocky" },
  { orbit: 0.52, phase: 4.5, speed: 0.31, size: 5.0, tilt: 0.34, hue: 146, ring: false, kind: "ocean" },
];
let frame = 0;
let observer: ResizeObserver | undefined;
let width = 224;
let height = 204;
let dpr = 1;
let lastFrame = 0;
let elapsed = 0;
let reducedMotion = false;
let pointerX = 0;
let pointerY = 0;
let targetX = 0;
let targetY = 0;

function random(seed: number): number {
  const value = Math.sin(seed * 127.1 + 311.7) * 43758.5453123;
  return value - Math.floor(value);
}

for (let i = 0; i < particleCount; i += 1) {
  const radius = Math.pow(random(i + 1), 0.72);
  const arm = i % armCount;
  const spread = (random(i + 71) - 0.5) * (0.1 + radius * 0.22);
  particles.push({
    radius,
    angle: (arm / armCount) * Math.PI * 2 + radius * 5.15 + spread,
    arm,
    spread,
    depth: random(i + 191) * 2 - 1,
    size: 0.35 + random(i + 313) * (radius < 0.25 ? 1.25 : 1.75),
    alpha: 0.22 + random(i + 419) * 0.68,
    hue: random(i + 523),
    phase: random(i + 631) * Math.PI * 2,
  });
}

const orderedParticles = particles.slice().sort((a, b) => a.depth - b.depth);

for (let i = 0; i < 92; i += 1) {
  stars.push({
    x: random(i + 811),
    y: random(i + 947),
    size: 0.35 + random(i + 1061) * 1.05,
    alpha: 0.18 + random(i + 1171) * 0.48,
    phase: random(i + 1283) * Math.PI * 2,
  });
}

function drawSphericalBody(
  context: CanvasRenderingContext2D,
  x: number,
  y: number,
  radius: number,
  hue: number,
  phase: number,
  ring = false,
  kind: OrbitingBody["kind"] = "gas",
): void {
  // Planet rings are split into rear and front arcs to establish actual depth.
  if (ring) {
    context.save();
    context.translate(x, y);
    context.rotate(-0.28);
    context.scale(1, 0.34);
    context.strokeStyle = `hsla(${hue}, 42%, 62%, 0.38)`;
    context.lineWidth = Math.max(1.1, radius * 0.32);
    context.beginPath();
    context.ellipse(0, 0, radius * 2.12, radius * 2.12, 0, Math.PI * 1.04, Math.PI * 1.96);
    context.stroke();
    context.strokeStyle = `hsla(${hue + 12}, 55%, 84%, 0.72)`;
    context.lineWidth = Math.max(0.65, radius * 0.13);
    context.beginPath();
    context.ellipse(0, 0, radius * 1.86, radius * 1.86, 0, Math.PI * 1.08, Math.PI * 1.92);
    context.stroke();
    context.restore();
  }

  // Soft atmospheric rim; deliberately diffuse rather than glass-like.
  context.save();
  context.shadowColor = `hsla(${hue}, 68%, 70%, 0.32)`;
  context.shadowBlur = radius * 1.45;
  const atmosphere = context.createRadialGradient(x, y, radius * 0.84, x, y, radius * 1.48);
  atmosphere.addColorStop(0, `hsla(${hue}, 58%, 76%, 0.13)`);
  atmosphere.addColorStop(0.55, `hsla(${hue}, 62%, 69%, 0.09)`);
  atmosphere.addColorStop(1, `hsla(${hue}, 62%, 69%, 0)`);
  context.fillStyle = atmosphere;
  context.beginPath();
  context.arc(x, y, radius * 1.48, 0, Math.PI * 2);
  context.fill();
  context.restore();

  // Matte, shaded base sphere: a broad terminator replaces the bright glass highlight.
  const sphere = context.createRadialGradient(
    x - radius * 0.38, y - radius * 0.42, radius * 0.08,
    x + radius * 0.30, y + radius * 0.18, radius * 1.28,
  );
  sphere.addColorStop(0, `hsl(${hue}, 48%, 82%)`);
  sphere.addColorStop(0.28, `hsl(${hue}, 48%, 64%)`);
  sphere.addColorStop(0.62, `hsl(${hue}, 48%, 43%)`);
  sphere.addColorStop(0.86, `hsl(${hue}, 43%, 25%)`);
  sphere.addColorStop(1, `hsl(${hue}, 38%, 13%)`);
  context.fillStyle = sphere;
  context.beginPath();
  context.arc(x, y, radius, 0, Math.PI * 2);
  context.fill();

  // Each world gets its own surface language, clipped to the spherical limb.
  context.save();
  context.beginPath();
  context.arc(x, y, radius * 0.985, 0, Math.PI * 2);
  context.clip();
  context.globalAlpha = 0.62;

  if (kind === "gas") {
    // Layered cloud belts and a small swirling storm, not uniform decorative stripes.
    for (let band = -2; band <= 2; band += 1) {
      const bandY = y + band * radius * 0.31 + Math.sin(phase + band) * radius * 0.035;
      context.strokeStyle = band % 2 === 0
        ? `hsla(${hue + 30}, 48%, 88%, 0.58)`
        : `hsla(${hue - 16}, 48%, 32%, 0.48)`;
      context.lineWidth = radius * (band === 0 ? 0.19 : 0.12);
      context.beginPath();
      context.ellipse(x - radius * 0.04, bandY, radius * 0.94, radius * 0.15, -0.12, 0.08, Math.PI * 1.92);
      context.stroke();
    }
    context.fillStyle = `hsla(${hue + 42}, 54%, 87%, 0.64)`;
    context.beginPath();
    context.ellipse(x + radius * 0.35, y + radius * 0.22, radius * 0.23, radius * 0.12, -0.38, 0, Math.PI * 2);
    context.fill();
    context.strokeStyle = `hsla(${hue - 10}, 52%, 35%, 0.62)`;
    context.lineWidth = Math.max(0.55, radius * 0.075);
    context.beginPath();
    context.ellipse(x + radius * 0.35, y + radius * 0.22, radius * 0.19, radius * 0.085, -0.38, 0, Math.PI * 2);
    context.stroke();
  } else if (kind === "rocky") {
    // Uneven continents, crater rims and small shadowed basins.
    const land = [
      [-0.42, -0.18, 0.27, 0.17, -0.4], [0.22, -0.38, 0.24, 0.13, 0.5],
      [0.38, 0.30, 0.30, 0.16, -0.2], [-0.28, 0.48, 0.19, 0.11, 0.7],
    ];
    context.fillStyle = `hsla(${hue + 24}, 48%, 83%, 0.58)`;
    for (const [lx, ly, rw, rh, rotation] of land) {
      context.beginPath();
      context.ellipse(x + lx * radius, y + ly * radius, rw * radius, rh * radius, rotation, 0, Math.PI * 2);
      context.fill();
    }
    const craters = [[-0.22, -0.42, 0.12], [0.42, -0.05, 0.10], [-0.48, 0.22, 0.075], [0.05, 0.48, 0.085]];
    for (const [cx, cy, cr] of craters) {
      context.fillStyle = `hsla(${hue - 8}, 40%, 25%, 0.48)`;
      context.beginPath();
      context.arc(x + cx * radius, y + cy * radius, cr * radius, 0, Math.PI * 2);
      context.fill();
      context.strokeStyle = `hsla(${hue + 28}, 54%, 91%, 0.62)`;
      context.lineWidth = Math.max(0.45, radius * 0.055);
      context.beginPath();
      context.arc(x + cx * radius - cr * radius * 0.12, y + cy * radius - cr * radius * 0.12, cr * radius * 0.82, Math.PI * 1.08, Math.PI * 1.88);
      context.stroke();
    }
  } else {
    // Ocean world: soft cloud swirls, shallow-water patches and a polar aurora.
    context.strokeStyle = `hsla(${hue + 28}, 58%, 90%, 0.72)`;
    context.lineWidth = radius * 0.13;
    for (let cloud = 0; cloud < 4; cloud += 1) {
      const cloudY = y - radius * 0.48 + cloud * radius * 0.31;
      context.beginPath();
      context.ellipse(x + Math.sin(phase + cloud) * radius * 0.16, cloudY, radius * 0.66, radius * 0.105, -0.24, 0.18, Math.PI * 1.72);
      context.stroke();
    }
    context.fillStyle = `hsla(${hue - 16}, 52%, 35%, 0.42)`;
    context.beginPath();
    context.ellipse(x - radius * 0.26, y + radius * 0.12, radius * 0.24, radius * 0.13, 0.4, 0, Math.PI * 2);
    context.fill();
    context.strokeStyle = `hsla(${hue + 42}, 68%, 88%, 0.74)`;
    context.lineWidth = Math.max(0.6, radius * 0.07);
    context.beginPath();
    context.arc(x, y, radius * 0.83, Math.PI * 1.12, Math.PI * 1.82);
    context.stroke();
  }
  context.restore();

  // A soft shadowed limb and a restrained lit edge make the sphere read as a world.
  context.strokeStyle = `hsla(${hue + 8}, 60%, 88%, 0.42)`;
  context.lineWidth = Math.max(0.5, radius * 0.075);
  context.beginPath();
  context.arc(x, y, radius * 0.97, -Math.PI * 0.88, -Math.PI * 0.12);
  context.stroke();

  if (ring) {
    context.save();
    context.translate(x, y);
    context.rotate(-0.28);
    context.scale(1, 0.34);
    context.strokeStyle = `hsla(${hue + 14}, 52%, 82%, 0.82)`;
    context.lineWidth = Math.max(0.85, radius * 0.23);
    context.beginPath();
    context.ellipse(0, 0, radius * 2.12, radius * 2.12, 0, Math.PI * 0.04, Math.PI * 0.96);
    context.stroke();
    context.strokeStyle = `hsla(${hue - 12}, 40%, 48%, 0.42)`;
    context.lineWidth = Math.max(0.45, radius * 0.08);
    context.beginPath();
    context.ellipse(0, 0, radius * 2.3, radius * 2.3, 0, Math.PI * 0.08, Math.PI * 0.92);
    context.stroke();
    context.restore();
  }
}

function drawStar(
  context: CanvasRenderingContext2D,
  x: number,
  y: number,
  radius: number,
  hue: number,
  phase: number,
): void {
  const pulse = 0.94 + Math.sin(elapsed * 2.8 + phase) * 0.06;
  const corona = context.createRadialGradient(x, y, radius * 0.25, x, y, radius * 2.6);
  corona.addColorStop(0, `hsla(${hue}, 92%, 88%, ${0.54 * pulse})`);
  corona.addColorStop(0.42, `hsla(${hue}, 82%, 72%, 0.20)`);
  corona.addColorStop(1, `hsla(${hue}, 78%, 68%, 0)`);
  context.fillStyle = corona;
  context.beginPath();
  context.arc(x, y, radius * 2.6, 0, Math.PI * 2);
  context.fill();

  const surface = context.createRadialGradient(x - radius * 0.34, y - radius * 0.38, radius * 0.04, x + radius * 0.12, y + radius * 0.12, radius * 1.18);
  surface.addColorStop(0, `hsl(${hue}, 76%, 96%)`);
  surface.addColorStop(0.3, `hsl(${hue}, 72%, 82%)`);
  surface.addColorStop(0.68, `hsl(${hue}, 68%, 61%)`);
  surface.addColorStop(1, `hsl(${hue}, 58%, 34%)`);
  context.fillStyle = surface;
  context.beginPath();
  context.arc(x, y, radius, 0, Math.PI * 2);
  context.fill();

  // Granulation cells and tiny active regions give the stars a solar surface.
  context.save();
  context.beginPath();
  context.arc(x, y, radius * 0.96, 0, Math.PI * 2);
  context.clip();
  for (let i = 0; i < 7; i += 1) {
    const a = phase + i * 2.399;
    const distance = radius * (0.18 + (i % 3) * 0.17);
    context.fillStyle = i % 2 === 0 ? "rgba(255,255,255,0.24)" : `hsla(${hue - 12}, 68%, 42%, 0.20)`;
    context.beginPath();
    context.ellipse(x + Math.cos(a) * distance, y + Math.sin(a) * distance, radius * 0.16, radius * 0.095, a, 0, Math.PI * 2);
    context.fill();
  }
  context.restore();
}

function resize(): void {
  const element = host.value;
  const target = canvas.value;
  if (!element || !target) return;
  const rect = element.getBoundingClientRect();
  width = Math.max(1, rect.width);
  height = Math.max(1, rect.height);
  dpr = Math.min(window.devicePixelRatio || 1, 2);
  target.width = Math.round(width * dpr);
  target.height = Math.round(height * dpr);
  target.style.width = `${width}px`;
  target.style.height = `${height}px`;
}

function draw(timestamp: number): void {
  const target = canvas.value;
  const context = target?.getContext("2d", { alpha: true });
  if (!target || !context) return;

  const delta = lastFrame ? Math.min(timestamp - lastFrame, 40) : 16;
  lastFrame = timestamp;
  if (!reducedMotion) elapsed += delta * 0.00012;
  pointerX += (targetX - pointerX) * 0.035;
  pointerY += (targetY - pointerY) * 0.035;

  context.setTransform(dpr, 0, 0, dpr, 0, 0);
  context.clearRect(0, 0, width, height);

  const cx = width * 0.52 + pointerX * 4;
  const cy = height * 0.51 + pointerY * 3;
  const radius = Math.min(width * 0.43, height * 0.45);
  const rotation = reducedMotion ? -0.24 : elapsed * 0.36 - 0.24;
  const tilt = 0.53;

  // Soft outer nebula: a translucent cloud, not a hard circular badge.
  const nebula = context.createRadialGradient(cx, cy, radius * 0.05, cx, cy, radius * 1.2);
  nebula.addColorStop(0, "rgba(255, 225, 238, 0.24)");
  nebula.addColorStop(0.28, "rgba(194, 164, 215, 0.16)");
  nebula.addColorStop(0.62, "rgba(154, 195, 184, 0.085)");
  nebula.addColorStop(1, "rgba(154, 195, 184, 0)");
  context.fillStyle = nebula;
  context.beginPath();
  context.ellipse(cx, cy, radius * 1.2, radius * 0.72, -0.16, 0, Math.PI * 2);
  context.fill();

  // Fine background stars remain independent from the rotating galaxy.
  for (const star of stars) {
    const pulse = reducedMotion ? 0.82 : 0.68 + Math.sin(elapsed * 2.4 + star.phase) * 0.22;
    context.globalAlpha = star.alpha * pulse;
    context.fillStyle = "#fff7fb";
    context.beginPath();
    context.arc(star.x * width, star.y * height, star.size, 0, Math.PI * 2);
    context.fill();
    // A few soft four-point twinkles add a gentle anime-fantasy finish without clutter.
    if (star.size > 1.08 && star.phase > 1.2 && star.phase < 5.8) {
      const sparkle = star.size * (1.5 + pulse * 0.55);
      context.globalAlpha = star.alpha * pulse * 0.42;
      context.strokeStyle = "rgba(255, 231, 246, 0.95)";
      context.lineWidth = 0.55;
      context.beginPath();
      context.moveTo(star.x * width - sparkle, star.y * height);
      context.lineTo(star.x * width + sparkle, star.y * height);
      context.moveTo(star.x * width, star.y * height - sparkle * 1.35);
      context.lineTo(star.x * width, star.y * height + sparkle * 1.35);
      context.stroke();
    }
  }
  context.globalAlpha = 1;

  // A faint, broad disk underneath the spiral arms gives the system depth.
  context.save();
  context.translate(cx, cy);
  context.rotate(rotation * 0.22);
  context.scale(1, tilt);
  const disk = context.createRadialGradient(0, 0, radius * 0.08, 0, 0, radius);
  disk.addColorStop(0, "rgba(255, 230, 208, 0.24)");
  disk.addColorStop(0.28, "rgba(212, 164, 190, 0.11)");
  disk.addColorStop(0.7, "rgba(133, 159, 184, 0.045)");
  disk.addColorStop(1, "rgba(133, 159, 184, 0)");
  context.fillStyle = disk;
  context.beginPath();
  context.ellipse(0, 0, radius, radius * 0.82, 0, 0, Math.PI * 2);
  context.fill();
  context.restore();

  // Sort by depth so near-side dust naturally sits above the far side.
  for (const particle of orderedParticles) {
    const angle = particle.angle + rotation + particle.spread * 0.35;
    const r = particle.radius * radius;
    const perspective = 0.91 + (particle.depth + 1) * 0.055;
    const x = Math.cos(angle) * r * perspective;
    const y = Math.sin(angle) * r * tilt * perspective + particle.depth * radius * 0.035;
    const pulse = reducedMotion ? 0.9 : 0.72 + Math.sin(elapsed * 3.1 + particle.phase) * 0.22;
    const alpha = particle.alpha * pulse * (0.58 + particle.radius * 0.42);
    const hue = particle.hue < 0.34
      ? "239, 177, 205" // rose
      : particle.hue < 0.62
        ? "190, 169, 218" // lavender
        : particle.hue < 0.84
          ? "158, 204, 184" // sage
          : "231, 204, 157"; // soft gold
    const size = particle.size * (0.68 + particle.radius * 0.42) * perspective;

    context.globalAlpha = alpha;
    context.fillStyle = `rgba(${hue}, ${Math.min(1, alpha)})`;
    context.beginPath();
    context.arc(cx + x + pointerX * particle.depth * 1.6, cy + y + pointerY * particle.depth, size, 0, Math.PI * 2);
    context.fill();

    if (particle.radius > 0.7 && particle.size > 1.55 && particle.hue > 0.8) {
      context.globalAlpha = alpha * 0.22;
      context.strokeStyle = "rgba(255, 231, 246, 0.9)";
      context.lineWidth = 0.45;
      context.beginPath();
      context.moveTo(cx + x - size * 2.8, cy + y);
      context.lineTo(cx + x + size * 2.8, cy + y);
      context.moveTo(cx + x, cy + y - size * 2.8);
      context.lineTo(cx + x, cy + y + size * 2.8);
      context.stroke();
    }
  }
  context.globalAlpha = 1;

  // Planets travel on inclined 3D-like orbital planes, with size and brightness
  // changing subtly as they move toward and away from the viewer.
  for (const planet of planets) {
    const angle = planet.phase + (reducedMotion ? 0 : elapsed * planet.speed);
    const orbitalRadius = radius * planet.orbit;
    const planeY = Math.sin(angle) * orbitalRadius;
    const depth = Math.cos(angle) * Math.sin(planet.tilt);
    const perspective = 0.82 + (depth + 1) * 0.12;
    const x = cx + Math.cos(angle) * orbitalRadius * 0.92 + pointerX * depth * 1.8;
    const y = cy + planeY * 0.53 + depth * radius * 0.12 + pointerY * depth;
    const bodyRadius = planet.size * perspective;
    context.globalAlpha = 0.72 + (depth + 1) * 0.12;
    drawSphericalBody(context, x, y, bodyRadius, planet.hue, angle, planet.ring, planet.kind);
  }
  context.globalAlpha = 1;

  // The luminous nucleus has a warm center and a cooler outer corona.
  const corePulse = reducedMotion ? 1 : 0.96 + Math.sin(elapsed * 2.1) * 0.045;
  const coreRadius = radius * 0.19 * corePulse;
  const corona = context.createRadialGradient(cx, cy, 0, cx, cy, coreRadius * 2.9);
  corona.addColorStop(0, "rgba(255, 251, 246, 0.98)");
  corona.addColorStop(0.12, "rgba(255, 222, 237, 0.88)");
  corona.addColorStop(0.32, "rgba(214, 177, 224, 0.43)");
  corona.addColorStop(0.68, "rgba(157, 190, 181, 0.13)");
  corona.addColorStop(1, "rgba(157, 190, 181, 0)");
  context.fillStyle = corona;
  context.beginPath();
  context.arc(cx, cy, coreRadius * 2.9, 0, Math.PI * 2);
  context.fill();

  const nucleus = context.createRadialGradient(cx - coreRadius * 0.24, cy - coreRadius * 0.28, 0, cx, cy, coreRadius * 0.72);
  nucleus.addColorStop(0, "#fffdf8");
  nucleus.addColorStop(0.38, "#ffe7f0");
  nucleus.addColorStop(0.72, "#d9b9e8");
  nucleus.addColorStop(1, "rgba(150, 119, 167, 0.08)");
  context.fillStyle = nucleus;
  context.beginPath();
  context.arc(cx, cy, coreRadius * 0.72, 0, Math.PI * 2);
  context.fill();

  // A compact binary-star pair: two separately shaded spheres orbiting a shared barycenter.
  const binaryAngle = reducedMotion ? 0.52 : elapsed * 0.72 + 0.52;
  const binaryDistance = coreRadius * 0.43;
  const binaryX = Math.cos(binaryAngle) * binaryDistance;
  const binaryY = Math.sin(binaryAngle) * binaryDistance * 0.58;
  drawStar(context, cx - binaryX, cy - binaryY, coreRadius * 0.40, 338, binaryAngle);
  drawStar(context, cx + binaryX, cy + binaryY, coreRadius * 0.33, 174, binaryAngle + Math.PI);

  // Delicate diffraction glint, intentionally restrained.
  context.globalAlpha = 0.28 + (corePulse - 0.9) * 1.2;
  context.strokeStyle = "rgba(255, 237, 248, 0.92)";
  context.lineWidth = 0.65;
  context.beginPath();
  context.moveTo(cx - coreRadius * 1.75, cy);
  context.lineTo(cx + coreRadius * 1.75, cy);
  context.moveTo(cx, cy - coreRadius * 1.45);
  context.lineTo(cx, cy + coreRadius * 1.45);
  context.stroke();
  context.globalAlpha = 1;

  if (!reducedMotion) frame = window.requestAnimationFrame(draw);
}

function handlePointer(event: PointerEvent): void {
  if (reducedMotion || !host.value) return;
  const rect = host.value.getBoundingClientRect();
  targetX = ((event.clientX - rect.left) / rect.width - 0.5) * 2;
  targetY = ((event.clientY - rect.top) / rect.height - 0.5) * 2;
}

function resetPointer(): void {
  targetX = 0;
  targetY = 0;
}

onMounted(() => {
  reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  resize();
  observer = new ResizeObserver(resize);
  if (host.value) observer.observe(host.value);
  if (reducedMotion) draw(0);
  else frame = window.requestAnimationFrame(draw);
});

onBeforeUnmount(() => {
  if (frame) window.cancelAnimationFrame(frame);
  observer?.disconnect();
});
</script>

<template>
  <div ref="host" class="hero-art" @pointermove="handlePointer" @pointerleave="resetPointer">
    <div class="galaxy-halo"></div>
    <canvas ref="canvas" class="galaxy-canvas" />
    <span class="galaxy-orbit orbit-one"></span>
    <span class="galaxy-orbit orbit-two"></span>
    <span class="galaxy-cross cross-one"></span>
    <span class="galaxy-cross cross-two"></span>
  </div>
</template>

<style scoped>
.hero-art {
  position: relative;
  align-self: center;
  width: 224px;
  height: 204px;
  display: grid;
  place-items: center;
  isolation: isolate;
  perspective: 760px;
  perspective-origin: 50% 48%;
  overflow: visible;
  touch-action: pan-y;
}

.galaxy-halo {
  position: absolute;
  inset: 7%;
  border-radius: 50%;
  background:
    radial-gradient(ellipse at 48% 48%, rgba(245, 205, 225, 0.3), transparent 47%),
    radial-gradient(ellipse at 58% 54%, rgba(191, 174, 218, 0.2), transparent 70%),
    radial-gradient(ellipse at 40% 66%, rgba(183, 216, 197, 0.12), transparent 62%);
  filter: blur(9px);
  transform: rotateX(58deg) rotateZ(-12deg);
  animation: galaxy-halo-breathe 8s ease-in-out infinite alternate;
}

.galaxy-canvas {
  position: relative;
  z-index: 1;
  display: block;
  max-width: 100%;
  filter: drop-shadow(0 5px 16px rgba(139, 92, 128, 0.16)) saturate(0.94);
}

.galaxy-orbit {
  position: absolute;
  z-index: 0;
  left: 50%;
  top: 51%;
  width: 88%;
  height: 38%;
  border: 1px solid rgba(190, 145, 180, 0.16);
  border-radius: 50%;
  pointer-events: none;
  transform-style: preserve-3d;
}
.orbit-one {
  transform: translate(-50%, -50%) rotate(-19deg) rotateX(58deg);
  box-shadow: 0 0 14px rgba(205, 157, 190, 0.12);
}
.orbit-two {
  width: 72%;
  height: 30%;
  border-color: rgba(185, 164, 205, 0.18);
  transform: translate(-50%, -50%) rotate(34deg) rotateX(62deg);
}

.galaxy-cross {
  position: absolute;
  z-index: 2;
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: rgba(255, 246, 252, 0.98);
  box-shadow: 0 0 8px 2px rgba(235, 188, 219, 0.5);
  pointer-events: none;
  animation: galaxy-star-pulse 4.8s ease-in-out infinite alternate;
}
.galaxy-cross::before,
.galaxy-cross::after {
  position: absolute;
  top: 50%;
  left: 50%;
  content: "";
  background: linear-gradient(90deg, transparent, rgba(255, 235, 248, 0.82), transparent);
  transform: translate(-50%, -50%);
}
.galaxy-cross::before { width: 17px; height: 1px; }
.galaxy-cross::after {
  width: 1px;
  height: 17px;
  background: linear-gradient(180deg, transparent, rgba(255, 235, 248, 0.78), transparent);
}
.cross-one { top: 21%; right: 18%; }
.cross-two {
  bottom: 20%;
  left: 17%;
  width: 3px;
  height: 3px;
  animation-delay: -2.3s;
}

@keyframes galaxy-halo-breathe {
  from { opacity: 0.68; transform: rotateX(58deg) rotateZ(-12deg) scale(0.96); }
  to { opacity: 1; transform: rotateX(58deg) rotateZ(-12deg) scale(1.05); }
}
@keyframes galaxy-star-pulse {
  from { opacity: 0.42; }
  to { opacity: 0.95; }
}

:global(.v-theme--dark) .galaxy-halo {
  background:
    radial-gradient(ellipse at 48% 48%, rgba(199, 132, 178, 0.24), transparent 47%),
    radial-gradient(ellipse at 58% 54%, rgba(133, 112, 174, 0.19), transparent 70%),
    radial-gradient(ellipse at 40% 66%, rgba(101, 157, 132, 0.12), transparent 62%);
}
:global(.v-theme--dark) .orbit-one { border-color: rgba(208, 163, 207, 0.22); }
:global(.v-theme--dark) .orbit-two { border-color: rgba(164, 190, 174, 0.2); }

@media (max-width: 760px) {
  .hero-art { display: none; }
}

@media (prefers-reduced-motion: reduce) {
  .galaxy-halo,
  .galaxy-cross { animation: none !important; }
}
</style>
