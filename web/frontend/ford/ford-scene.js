(() => {
  for (const dialog of document.querySelectorAll('dialog')) {
    if (typeof dialog.showModal !== 'function') continue;
    const link = document.getElementById('open-' + dialog.id);
    const open = () => {
      dialog.showModal();
      dialog.scrollTop = 0;
    };
    link.addEventListener('click', event => {
      event.preventDefault();
      open();
    });
    dialog.querySelector('.close').addEventListener('click', event => {
      event.preventDefault();
      dialog.close();
    });
    dialog.addEventListener('click', event => {
      const rect = dialog.getBoundingClientRect();
      if (event.target === dialog && (event.clientX < rect.left || event.clientX > rect.right ||
          event.clientY < rect.top || event.clientY > rect.bottom)) dialog.close();
    });
    if (location.hash === '#' + dialog.id) {
      history.replaceState(null,'',location.pathname + location.search);
      open();
    }
  }

  const gallery = document.getElementById('gallery');
  const slides = gallery.querySelectorAll('figure');
  const controls = gallery.querySelector('footer');
  let current = 0;
  function step(direction) {
    current = (current + direction + slides.length) % slides.length;
    slides.forEach((slide, i) => { slide.hidden = i !== current; });
    controls.querySelector('span').textContent = (current + 1) + ' / ' + slides.length;
  }
  step(0);
  controls.hidden = false;
  controls.firstElementChild.addEventListener('click', () => step(-1));
  controls.lastElementChild.addEventListener('click', () => step(1));
  gallery.addEventListener('keydown', event => {
    if (event.key === 'ArrowLeft') step(-1);
    if (event.key === 'ArrowRight') step(1);
  });
  const strip = gallery.querySelector('.slides');
  let touch;
  strip.addEventListener('touchstart', event => {
    touch = event.touches.length === 1 ? event.touches[0] : null;
  }, {passive:true});
  strip.addEventListener('touchend', event => {
    if (!touch) return;
    const dx = event.changedTouches[0].clientX - touch.clientX;
    const dy = event.changedTouches[0].clientY - touch.clientY;
    if (Math.abs(dx) > Math.max(44, Math.abs(dy))) step(dx < 0 ? 1 : -1);
    touch = null;
  }, {passive:true});

  const platforms = document.querySelector('.downloads');
  const onMac = /Macintosh/.test(navigator.userAgent) && navigator.maxTouchPoints < 2;
  const preferred = /Android/i.test(navigator.userAgent) ? 'android' : onMac ? 'macos' : 'windows';
  const primary = platforms.querySelector('[data-platform="' + preferred + '"]');
  if (primary) platforms.prepend(primary);

  const painting = document.getElementById('painting');
  const source = document.getElementById('village');
  const ring = document.getElementById('ring');
  const status = document.getElementById('bell-status');
  const width = 1100, height = 619;

  function surface(w = width, h = height) {
    const canvas = document.createElement('canvas');
    canvas.width = w;
    canvas.height = h;
    return canvas;
  }
  function polygon(context, points) {
    context.beginPath();
    for (const [i, point] of points.entries()) {
      if (i === 0) context.moveTo(...point);
      else context.lineTo(...point);
    }
    context.closePath();
    context.fill();
  }
  function lampMask() {
    const canvas = surface();
    const ctx = canvas.getContext('2d', {willReadFrequently:true});
    // Red selects the glass itself. Green follows the lantern, the pools on the
    // road and the reflection below the wheel, where the painter put warm ink.
    ctx.fillStyle = 'rgb(255 255 0)';
    polygon(ctx, [[56,371],[146,341],[149,427],[55,461]]);
    polygon(ctx, [[881,114],[912,122],[915,168],[879,156]]);
    polygon(ctx, [[392,267],[407,267],[411,292],[402,302],[390,293]]);
    ctx.globalCompositeOperation = 'lighter';
    const pool = (x, y, rx, ry, strength, angle = 0) => {
      ctx.save();
      ctx.translate(x, y); ctx.rotate(angle); ctx.scale(rx, ry);
      const light = ctx.createRadialGradient(0,0,0,0,0,1);
      light.addColorStop(0,'rgba(0,255,0,' + strength + ')');
      light.addColorStop(1,'rgba(0,255,0,0)');
      ctx.fillStyle = light; ctx.fillRect(-1,-1,2,2); ctx.restore();
    };
    pool(108,413,134,142,.8);
    pool(259,502,269,72,1,.22);
    pool(399,294,77,70,1);
    pool(365,326,85,28,.82,-.28);
    pool(898,142,70,54,.88);
    pool(986,376,74,35,.85,-.15);
    return ctx.getImageData(0,0,width,height).data;
  }
  function grade() {
    const day = surface(), night = surface();
    const ctx = day.getContext('2d', {willReadFrequently:true});
    const dark = night.getContext('2d', {willReadFrequently:true});
    ctx.drawImage(source,0,0,width,height);
    const early = ctx.getImageData(0,0,width,height);
    const late = dark.createImageData(width,height);
    const lit = lampMask();
    const a = early.data, b = late.data;
    for (let i = 0; i < a.length; i += 4) {
      const r=a[i], g=a[i+1], blue=a[i+2];
      const amber=Math.min(1,Math.max(0,(r-blue-10)/54));
      const pane=lit[i]/255*amber;
      const glow=lit[i+1]/255*amber;
      const neutral=.25*r+.5*g+.25*blue;
      // Dim the window light at dusk, keeping the mullions and the lantern visible.
      const ground=glow*(1-pane);
      a[i]=r+(neutral*.80-r)*pane*.35-r*.10*ground;
      a[i+1]=g+(neutral*.74-g)*pane*.35-g*.07*ground;
      a[i+2]=blue+(neutral*.70-blue)*pane*.35+7*ground;
      b[i]=r*.51+3+glow*(r*.54+10)+pane*16;
      b[i+1]=g*.58+4+glow*(g*.38+6)+pane*9;
      b[i+2]=blue*.76+9+glow*(blue*.11-5);
      b[i+3]=255;
    }
    ctx.putImageData(early,0,0); dark.putImageData(late,0,0);
    return [day,night];
  }

  // Local coordinates of the bell, clapper and rope inside the illustrated
  // frame. The timber yoke stays fixed while these pixels turn on its hook.
  const cut = {x:258,y:119,w:128,h:189};
  const silhouette = [[59,16],[68,17],[73,21],[73,27],[70,33],[79,34],[84,38],[85,49],
    [87,62],[91,70],[98,74],[100,79],[100,85],[90,88],[72,90],[71,94],[74,97],[73,102],
    [71,105],[72,109],[69,113],[68,121],[69,153],[71,159],[71,165],[69,167],[73,173],
    [74,180],[73,182],[57,182],[57,177],[60,168],[60,162],[59,158],[62,153],[62,119],
    [61,112],[59,108],[60,104],[57,102],[57,97],[60,92],[60,90],[44,89],[32,87],
    [24,85],[23,82],[25,75],[30,71],[33,67],[36,59],[38,45],[40,36],[44,33],[50,32],
    [48,28],[48,22],[51,18]];
  function unhang(canvas) {
    const ctx=canvas.getContext('2d');
    const region=ctx.getImageData(cut.x,cut.y,cut.w,cut.h);
    const frame=surface(cut.w,cut.h);
    const sprite=frame.getContext('2d');
    sprite.putImageData(region,0,0);
    sprite.globalCompositeOperation='destination-in';
    sprite.fillStyle='white'; polygon(sprite,silhouette);
    const alpha=sprite.getImageData(0,0,cut.w,cut.h).data;
    for (let y=0; y<cut.h; y++) {
      let left=cut.w, right=-1;
      for (let x=0; x<cut.w; x++) {
        if (alpha[(y*cut.w+x)*4+3]>0) { left=Math.min(left,x); right=x; }
      }
      if (right<left) continue;
      const start=(y*cut.w+left-1)*4, end=(y*cut.w+right+1)*4;
      for (let x=left; x<=right; x++) {
        const weight=(x-left+1)/(right-left+2);
        const pos=(y*cut.w+x)*4;
        for (let c=0; c<3; c++) {
          region.data[pos+c]=region.data[start+c]*(1-weight)+region.data[end+c]*weight;
        }
      }
    }
    ctx.putImageData(region,cut.x,cut.y);
    return frame;
  }

  function prepareBell() {
    const frames=grade();
    const hinge=document.createElement('div');
    hinge.className='bell-hinge';
    for (let i=0; i<frames.length; i++) {
      const layer=frames[i];
      const bell=unhang(layer);
      const phase=i===1?' night-layer':'';
      layer.className='scene-layer'+phase; bell.className='bell-sprite'+phase;
      layer.setAttribute('aria-hidden','true'); bell.setAttribute('aria-hidden','true');
      painting.insertBefore(layer,ring); hinge.append(bell);
    }
    painting.insertBefore(hinge,ring);
    ring.hidden=false;
    const phase = document.getElementById('phase');
    phase.hidden = false;
    phase.addEventListener('click', () => ring.click());
    document.addEventListener('keydown', event => {
      if (event.code === 'KeyC' && !event.repeat && !event.metaKey && !event.ctrlKey &&
          !event.altKey && !event.isComposing && !document.querySelector('dialog[open]')) ring.click();
    });
    let animation;
    ring.addEventListener('click',() => {
      const night=painting.classList.toggle('is-night');
      ring.setAttribute('aria-pressed',String(night));
      ring.setAttribute('aria-label',night?'Позвонить в колокол и вернуть сумерки':'Позвонить в колокол и зажечь огни в деревне');
      phase.querySelector('span').textContent=night?'Вернуть сумерки':'Позвонить в колокол';
      status.textContent=night?'Наступила ночь. В домах зажглись огни.':'Над деревней снова сумерки.';
      if (animation) animation.cancel();
      if (!window.matchMedia('(prefers-reduced-motion: reduce)').matches && hinge.animate) {
        animation=hinge.animate([0,-10,7,-4,2,0].map(deg=>({transform:'rotate('+deg+'deg)'})),
          {duration:1120,easing:'ease-in-out'});
      }
    });
  }
  const ready=() => { if (source.naturalWidth) prepareBell(); };
  if (source.complete) ready();
  else source.addEventListener('load',ready,{once:true});
})();
