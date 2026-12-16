<template>
  <div class="hero-art" aria-hidden="true">
    <div class="galaxy">
      <span class="galaxy-glow"></span>
      <span class="star-dust"></span>
      <div class="orbit-plane plane-a">
        <i class="orbit-ring ring-a"></i>
        <div class="orbit-spinner spin-a"><b class="orbit-dot dot-a"></b></div>
      </div>
      <div class="orbit-plane plane-b">
        <i class="orbit-ring ring-b"></i>
        <div class="orbit-spinner spin-b"><b class="orbit-dot dot-b"></b></div>
      </div>
      <div class="orbit-plane plane-c">
        <i class="orbit-ring ring-c"></i>
        <div class="orbit-spinner spin-c"><b class="orbit-dot dot-c"></b></div>
      </div>
      <div class="binary">
        <span class="binary-glow"></span>
        <div class="binary-plane">
          <i class="binary-ring"></i>
          <div class="binary-spinner">
            <i class="binary-star star-a"></i>
            <i class="binary-star star-b"></i>
          </div>
        </div>
      </div>
    </div>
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
  perspective: 760px;
  perspective-origin: 50% 44%;
}

.galaxy {
  position: relative;
  width: 198px;
  height: 198px;
  display: grid;
  place-items: center;
  transform-style: preserve-3d;
  transform: rotateX(10deg) rotateY(-12deg);
}

.galaxy-glow {
  position: absolute;
  inset: 6px;
  border-radius: 50%;
  background:
    radial-gradient(circle at 50% 50%,
      rgba(255, 246, 239, 0.94) 0%,
      rgba(247, 224, 235, 0.62) 30%,
      rgba(219, 199, 235, 0.22) 56%,
      transparent 74%);
  filter: blur(3px);
  transform: translateZ(-18px);
}
:global(.v-theme--dark) .galaxy-glow {
  background:
    radial-gradient(circle at 50% 50%,
      rgba(92, 66, 84, 0.55) 0%,
      rgba(88, 66, 108, 0.34) 32%,
      rgba(72, 96, 84, 0.14) 58%,
      transparent 74%);
}

.star-dust {
  position: absolute;
  top: 50%;
  left: 50%;
  width: 3px;
  height: 3px;
  border-radius: 50%;
  background: rgba(255, 255, 255, 0.85);
  box-shadow:
    -84px -48px 0 -0.5px rgba(185, 141, 87, 0.6),
    86px -35px 0 -1px rgba(166, 94, 131, 0.55),
    -64px 66px 0 -1px rgba(109, 87, 119, 0.45),
    74px 60px 0 -0.5px rgba(185, 141, 87, 0.5),
    12px -86px 0 -1px rgba(221, 180, 200, 0.75);
  animation: fm-twinkle 4.8s ease-in-out infinite alternate;
}

.orbit-plane {
  position: absolute;
  top: 50%;
  left: 50%;
  border-radius: 50%;
  transform-style: preserve-3d;
  will-change: transform;
}

.orbit-ring {
  position: absolute;
  inset: 0;
  border-radius: 50%;
  animation: fm-ring-breathe 6.5s ease-in-out infinite alternate;
}

.plane-a {
  width: 192px;
  height: 192px;
  margin: -96px 0 0 -96px;
  transform: rotateX(56deg) rotateZ(-8deg);
  animation: fm-wobble-a 15s ease-in-out infinite alternate;
}
.ring-a {
  border: 1px solid rgba(166, 94, 131, 0.38);
  box-shadow: 0 0 16px rgba(166, 94, 131, 0.08) inset;
}

.plane-b {
  width: 152px;
  height: 152px;
  margin: -76px 0 0 -76px;
  transform: rotateX(48deg) rotateZ(16deg);
  animation: fm-wobble-b 12s ease-in-out infinite alternate;
}
.ring-b {
  border: 1px dashed rgba(109, 87, 119, 0.44);
}

.plane-c {
  width: 114px;
  height: 114px;
  margin: -57px 0 0 -57px;
  transform: rotateX(62deg) rotateZ(-26deg);
  animation: fm-wobble-c 10s ease-in-out infinite alternate;
}
.ring-c {
  border: 1px solid rgba(185, 141, 87, 0.5);
  box-shadow: 0 0 14px rgba(185, 141, 87, 0.08) inset;
}

.orbit-spinner {
  position: absolute;
  inset: 0;
  border-radius: 50%;
  transform-style: preserve-3d;
  will-change: transform;
}
.spin-a { animation: fm-orbit-a 19s linear infinite; }
.spin-b { animation: fm-orbit-b 13s linear infinite; }
.spin-c { animation: fm-orbit-c 8.5s linear infinite; }

/* 3D 球体星点：径向明暗 + 高光 + 光晕 */
.orbit-dot {
  position: absolute;
  top: -6px;
  left: 50%;
  width: 12px;
  height: 12px;
  margin-left: -6px;
  border: 1px solid rgba(255, 255, 255, 0.5);
  border-radius: 50%;
  transform: translateZ(5px);
}
.orbit-dot::after {
  position: absolute;
  top: 2px;
  left: 2px;
  width: 3.5px;
  height: 3.5px;
  border-radius: 50%;
  background: rgba(255, 255, 255, 0.88);
  filter: blur(0.3px);
  content: "";
}
.dot-a {
  background: radial-gradient(circle at 32% 28%,
    #fff4f9 0%, #efc3d8 26%, #b86a90 58%, #7b4462 86%, #5d3149 100%);
  box-shadow: 0 0 0 4px rgba(166, 94, 131, 0.13), 0 0 18px rgba(166, 94, 131, 0.6);
}
.dot-b {
  top: -6.5px;
  width: 13px;
  height: 13px;
  margin-left: -6.5px;
  background: radial-gradient(circle at 32% 28%,
    #fff9ec 0%, #f6d9a8 28%, #cf9a5e 60%, #946639 88%, #6c4928 100%);
  box-shadow: 0 0 0 4px rgba(185, 141, 87, 0.15), 0 0 19px rgba(185, 141, 87, 0.62);
}
.dot-c {
  top: -4.5px;
  width: 9px;
  height: 9px;
  margin-left: -4.5px;
  background: radial-gradient(circle at 32% 28%,
    #f6f1ff 0%, #d4c5e9 28%, #9079aa 62%, #5b4868 90%, #44354f 100%);
  box-shadow: 0 0 0 3px rgba(109, 87, 119, 0.13), 0 0 14px rgba(109, 87, 119, 0.55);
}
.dot-c::after {
  top: 1.5px;
  left: 1.5px;
  width: 2.5px;
  height: 2.5px;
}

/* 3D 双星系统 */
.binary {
  position: absolute;
  inset: 0;
  display: grid;
  place-items: center;
  transform-style: preserve-3d;
  pointer-events: none;
}
.binary-glow {
  position: absolute;
  width: 78px;
  height: 78px;
  border-radius: 50%;
  background: radial-gradient(circle,
    rgba(255, 243, 228, 0.92) 0%,
    rgba(249, 214, 228, 0.46) 42%,
    transparent 72%);
  filter: blur(2px);
  transform: translateZ(26px);
  animation: fm-binary-glow 4.2s ease-in-out infinite alternate;
}
:global(.v-theme--dark) .binary-glow {
  background: radial-gradient(circle,
    rgba(138, 100, 78, 0.5) 0%,
    rgba(110, 72, 94, 0.34) 44%,
    transparent 72%);
}
.binary-plane {
  position: absolute;
  width: 46px;
  height: 46px;
  transform-style: preserve-3d;
  transform: translateZ(48px) rotateX(62deg) rotateY(16deg) rotateZ(30deg);
  animation: fm-binary-bob 6.2s ease-in-out infinite alternate;
}
.binary-ring {
  position: absolute;
  inset: -3px;
  border: 1px dashed rgba(214, 166, 124, 0.38);
  border-radius: 50%;
}
.binary-spinner {
  position: absolute;
  inset: 0;
  transform-style: preserve-3d;
  animation: fm-binary-orbit 4.6s linear infinite;
}
.binary-star {
  position: absolute;
  border: 1px solid rgba(255, 255, 255, 0.55);
  border-radius: 50%;
  transform: translateZ(3px);
}
.binary-star::after {
  position: absolute;
  border-radius: 50%;
  background: rgba(255, 255, 255, 0.92);
  filter: blur(0.4px);
  content: "";
}
.star-a {
  top: -9px;
  left: 50%;
  width: 18px;
  height: 18px;
  margin-left: -9px;
  background: radial-gradient(circle at 32% 28%,
    #fffdf7 0%, #ffe9be 26%, #efb56b 58%, #b57c45 88%, #865a30 100%);
  box-shadow: 0 0 0 4px rgba(255, 235, 198, 0.16), 0 0 22px 3px rgba(236, 187, 116, 0.68);
}
.star-a::after { top: 3.5px; left: 3.5px; width: 4.5px; height: 4.5px; }
.star-b {
  bottom: -6px;
  left: 50%;
  width: 12px;
  height: 12px;
  margin-left: -6px;
  background: radial-gradient(circle at 32% 28%,
    #fffafd 0%, #ffd9eb 28%, #dd93b8 60%, #a35f82 88%, #7a4260 100%);
  box-shadow: 0 0 0 3px rgba(255, 210, 230, 0.15), 0 0 18px 2px rgba(216, 139, 177, 0.62);
}
.star-b::after { top: 2.5px; left: 2.5px; width: 3px; height: 3px; }

@keyframes fm-orbit-a { to { transform: rotate(360deg); } }
@keyframes fm-orbit-b { from { transform: rotate(120deg); } to { transform: rotate(480deg); } }
@keyframes fm-orbit-c { from { transform: rotate(-40deg); } to { transform: rotate(-400deg); } }

@keyframes fm-wobble-a {
  0% { transform: rotateX(54deg) rotateZ(-10deg); }
  100% { transform: rotateX(60deg) rotateZ(9deg); }
}
@keyframes fm-wobble-b {
  0% { transform: rotateX(46deg) rotateZ(14deg); }
  100% { transform: rotateX(52deg) rotateZ(-8deg); }
}
@keyframes fm-wobble-c {
  0% { transform: rotateX(61deg) rotateZ(-24deg); }
  100% { transform: rotateX(56deg) rotateZ(4deg); }
}
@keyframes fm-binary-orbit { to { transform: rotate(360deg); } }
@keyframes fm-binary-bob {
  0% { transform: translateZ(46px) rotateX(61deg) rotateY(14deg) rotateZ(28deg); }
  100% { transform: translateZ(50px) rotateX(63deg) rotateY(18deg) rotateZ(32deg); }
}
@keyframes fm-binary-glow {
  0% { opacity: 0.66; transform: translateZ(26px) scale(0.94); }
  100% { opacity: 1; transform: translateZ(26px) scale(1.08); }
}
@keyframes fm-ring-breathe {
  0% { opacity: 0.72; }
  100% { opacity: 1; }
}
@keyframes fm-twinkle {
  0% { opacity: 0.45; }
  100% { opacity: 0.95; }
}

@media (prefers-reduced-motion: reduce) {
  .orbit-plane, .orbit-spinner, .binary-plane, .binary-spinner,
  .binary-glow, .star-dust, .orbit-ring {
    animation: none !important;
  }
  .binary-plane { transform: translateZ(48px) rotateX(62deg) rotateY(16deg) rotateZ(30deg); }
}
</style>
