/* 光标跟随柔光：一团蓝色光晕平滑跟随光标（涟漪已按需求移除） */
/* 用法：页面引入 <script src="./ripple.js"></script> 即可，无其他依赖 */
(function () {
  // 注：此前这里检测 prefers-reduced-motion 会直接停用柔光，
  // 但用户 Windows 开了「减弱动态效果」导致永远不显示，故改为无条件渲染。
  // head 中同步执行时 body 尚未解析，等 DOM 就绪再挂载
  if (!document.body) {
    document.addEventListener('DOMContentLoaded', init);
    return;
  }
  init();

  function init() {
    var style = document.createElement('style');
    style.textContent = [
      '.cursor-glow{position:fixed;left:0;top:0;width:260px;height:260px;',
      '  pointer-events:none;z-index:10000000;transform:translate(-50%,-50%);',
      '  background:radial-gradient(circle,rgba(88,166,255,.20) 0%,rgba(88,166,255,.08) 40%,transparent 68%);}'
    ].join('');
    document.head.appendChild(style);

    var glow = document.createElement('div');
    glow.className = 'cursor-glow';
    document.body.appendChild(glow);

    // lerp 平滑跟随，产生"拖尾"质感
    var gx = innerWidth / 2, gy = innerHeight / 2, tx = gx, ty = gy;
    (function follow() {
      gx += (tx - gx) * 0.14; gy += (ty - gy) * 0.14;
      glow.style.left = gx + 'px'; glow.style.top = gy + 'px';
      requestAnimationFrame(follow);
    })();

    addEventListener('mousemove', function (e) {
      tx = e.clientX; ty = e.clientY;
    }, { passive: true });
    addEventListener('mouseleave', function () { glow.style.opacity = '0'; });
    addEventListener('mouseenter', function () { glow.style.opacity = '1'; });
  }
})();
