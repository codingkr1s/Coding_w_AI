"""Rendering JavaScript for the BlockWorld 2D client.

Cycle helpers, drawBlock, sky, clouds, stars, world, characters, players, HUD
and render.  Kept verbatim from the original single-string page.

[wingman: component:GameClient DD-21]
"""

CLIENT_RENDER_JS = """  function hash(x, y) {
    var h = (x * 374761393 + y * 668265263) | 0;
    h = ((h ^ (h >> 13)) * 1274126177) | 0;
    return ((h ^ (h >> 16)) >>> 0) / 4294967295;
  }

  function currentCycleTime() {
    var elapsed = (performance.now() - timeOfDayReceivedAt) / 1000;
    return (timeOfDay + elapsed) % CYCLE_LENGTH;
  }

  function wrapCycle(t) {
    return ((t % CYCLE_LENGTH) + CYCLE_LENGTH) % CYCLE_LENGTH;
  }

  function cyclePhase(t) {
    t = wrapCycle(t);
    if (t < DAY_LENGTH) { return 'day'; }
    if (t < DAY_LENGTH + SUNSET_LENGTH) { return 'sunset'; }
    if (t < DAY_LENGTH + SUNSET_LENGTH + NIGHT_LENGTH) { return 'night'; }
    return 'sunrise';
  }

  function lerp(a, b, f) { return a + (b - a) * f; }

  function nightDarkening(t) {
    t = wrapCycle(t);
    if (t < DAY_LENGTH) { return 1.0; }
    if (t < DAY_LENGTH + SUNSET_LENGTH) {
      return lerp(1.0, 0.35, (t - DAY_LENGTH) / SUNSET_LENGTH);
    }
    if (t < DAY_LENGTH + SUNSET_LENGTH + NIGHT_LENGTH) { return 0.35; }
    return lerp(0.35, 1.0, (t - DAY_LENGTH - SUNSET_LENGTH - NIGHT_LENGTH) / SUNRISE_LENGTH);
  }

  function mixColor(a, b, f) {
    f = Math.max(0, Math.min(1, f));
    return [
      Math.round(lerp(a[0], b[0], f)),
      Math.round(lerp(a[1], b[1], f)),
      Math.round(lerp(a[2], b[2], f))
    ];
  }

  function skyColor(t) {
    t = wrapCycle(t);
    var day = [110, 170, 235];
    var sunset = [240, 140, 90];
    var night = [12, 18, 45];
    var sunsetEnd = DAY_LENGTH + SUNSET_LENGTH;
    var nightEnd = sunsetEnd + NIGHT_LENGTH;
    if (t < DAY_LENGTH) { return day; }
    if (t < sunsetEnd) { return mixColor(day, sunset, (t - DAY_LENGTH) / SUNSET_LENGTH); }
    if (t < sunsetEnd + 15) { return mixColor(sunset, night, (t - sunsetEnd) / 15); }
    if (t < nightEnd) { return night; }
    if (t < nightEnd + 15) { return mixColor(night, sunset, (t - nightEnd) / 15); }
    return mixColor(sunset, day, (t - nightEnd - 15) / 15);
  }

  function rgb(c) {
    return 'rgb(' + c[0] + ',' + c[1] + ',' + c[2] + ')';
  }

  function lighten(c, f) {
    return [
      Math.min(255, Math.round(c[0] + (255 - c[0]) * f)),
      Math.min(255, Math.round(c[1] + (255 - c[1]) * f)),
      Math.min(255, Math.round(c[2] + (255 - c[2]) * f))
    ];
  }

  function sunPosition(t) {
    t = wrapCycle(t);
    if (t >= DAY_LENGTH + SUNSET_LENGTH) { return null; }
    var p = t / (DAY_LENGTH + SUNSET_LENGTH);
    return { x: p, arc: Math.sin(Math.PI * p) };
  }

  function moonPosition(t) {
    t = wrapCycle(t);
    if (t < DAY_LENGTH + SUNSET_LENGTH) { return null; }
    var p = (t - DAY_LENGTH - SUNSET_LENGTH) / (NIGHT_LENGTH + SUNRISE_LENGTH);
    return { x: p, arc: Math.sin(Math.PI * p) };
  }

  function starAlpha(t) {
    var nd = nightDarkening(t);
    return Math.max(0, Math.min(1, (1 - nd) / 0.65));
  }

  function torchLightAt(x, y) {
    var bx = Math.floor(x);
    var by = Math.floor(y);
    var best = 0;
    for (var ty = by - 5; ty <= by + 5; ty++) {
      for (var tx = bx - 5; tx <= bx + 5; tx++) {
        if (blockAt(tx, ty) === 'torch') {
          var d = Math.sqrt((tx - bx) * (tx - bx) + (ty - by) * (ty - by));
          if (d <= 5) { best = Math.max(best, 1 - d / 5); }
        }
      }
    }
    return best;
  }

  function drawBlock(b, sx, sy, x, y) {
    var ts = tileSize;
    var i;
    if (b === 'grass') {
      ctx.fillStyle = '#8b5a2b';
      ctx.fillRect(sx, sy, ts, ts);
      ctx.fillStyle = '#5aa832';
      ctx.fillRect(sx, sy, ts, ts * 0.3);
      ctx.fillStyle = '#4a8f28';
      for (i = 0; i < 3; i++) {
        var r = hash(x * 7 + i, y);
        ctx.fillRect(sx + r * ts * 0.8, sy + ts * 0.3, ts * 0.14, ts * 0.1);
      }
    } else if (b === 'dirt') {
      ctx.fillStyle = '#8b5a2b';
      ctx.fillRect(sx, sy, ts, ts);
      ctx.fillStyle = '#6f4520';
      for (i = 0; i < 4; i++) {
        var rd = hash(x * 11 + i, y * 3);
        ctx.fillRect(sx + rd * ts * 0.85, sy + hash(x, y * 5 + i) * ts * 0.85, ts * 0.14, ts * 0.14);
      }
    } else if (b === 'sand') {
      ctx.fillStyle = '#e3d39a';
      ctx.fillRect(sx, sy, ts, ts);
      ctx.fillStyle = '#cdb978';
      for (i = 0; i < 5; i++) {
        var rsand = hash(x * 23 + i, y * 29);
        ctx.fillRect(sx + rsand * ts * 0.85, sy + hash(x * 31, y * 37 + i) * ts * 0.85, ts * 0.12, ts * 0.12);
      }
    } else if (b === 'stone') {
      ctx.fillStyle = '#8a8a8a';
      ctx.fillRect(sx, sy, ts, ts);
      ctx.fillStyle = '#6d6d6d';
      for (i = 0; i < 4; i++) {
        var rs = hash(x * 13 + i, y * 7);
        ctx.fillRect(sx + rs * ts * 0.8, sy + hash(x * 3, y * 9 + i) * ts * 0.8, ts * 0.18, ts * 0.18);
      }
    } else if (b === 'wood') {
      ctx.fillStyle = '#6b4a2b';
      ctx.fillRect(sx, sy, ts, ts);
      ctx.fillStyle = '#553a20';
      ctx.fillRect(sx + ts * 0.2, sy, ts * 0.12, ts);
      ctx.fillRect(sx + ts * 0.62, sy, ts * 0.12, ts);
    } else if (b === 'leaves') {
      ctx.fillStyle = '#2f7d32';
      ctx.fillRect(sx, sy, ts, ts);
      ctx.fillStyle = '#3f9c42';
      for (i = 0; i < 4; i++) {
        var rl = hash(x * 17 + i, y * 5);
        ctx.fillRect(sx + rl * ts * 0.8, sy + hash(x * 5, y * 11 + i) * ts * 0.8, ts * 0.2, ts * 0.2);
      }
    } else if (b === 'planks') {
      ctx.fillStyle = '#b98a4b';
      ctx.fillRect(sx, sy, ts, ts);
      ctx.fillStyle = '#9a6f38';
      ctx.fillRect(sx, sy + ts * 0.32, ts, ts * 0.08);
      ctx.fillRect(sx, sy + ts * 0.66, ts, ts * 0.08);
    } else if (b === 'bricks') {
      ctx.fillStyle = '#a5452f';
      ctx.fillRect(sx, sy, ts, ts);
      ctx.fillStyle = '#d9c3a5';
      ctx.fillRect(sx, sy + ts / 3 - 1, ts, 2);
      ctx.fillRect(sx, sy + (2 * ts) / 3 - 1, ts, 2);
      ctx.fillRect(sx + ts * 0.5 - 1, sy, 2, ts / 3);
      ctx.fillRect(sx + ts * 0.25 - 1, sy + ts / 3, 2, ts / 3);
      ctx.fillRect(sx + ts * 0.75 - 1, sy + ts / 3, 2, ts / 3);
      ctx.fillRect(sx + ts * 0.5 - 1, sy + (2 * ts) / 3, 2, ts / 3);
    } else if (b === 'glass') {
      ctx.fillStyle = 'rgba(190,225,255,0.35)';
      ctx.fillRect(sx, sy, ts, ts);
      ctx.strokeStyle = '#ffffff';
      ctx.lineWidth = 2;
      ctx.strokeRect(sx + 1, sy + 1, ts - 2, ts - 2);
      ctx.strokeStyle = 'rgba(255,255,255,0.8)';
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(sx + ts * 0.2, sy + ts * 0.8);
      ctx.lineTo(sx + ts * 0.8, sy + ts * 0.2);
      ctx.stroke();
    } else if (b === 'workbench') {
      ctx.fillStyle = '#a06a35';
      ctx.fillRect(sx, sy, ts, ts);
      ctx.fillStyle = '#7d4f24';
      ctx.fillRect(sx + ts * 0.1, sy + ts * 0.1, ts * 0.8, ts * 0.8);
      ctx.fillStyle = '#c98f4f';
      ctx.fillRect(sx + ts * 0.2, sy + ts * 0.2, ts * 0.25, ts * 0.25);
      ctx.fillRect(sx + ts * 0.55, sy + ts * 0.55, ts * 0.25, ts * 0.25);
    } else if (b === 'torch') {
      ctx.fillStyle = '#6b4a2b';
      ctx.fillRect(sx + ts * 0.42, sy + ts * 0.35, ts * 0.16, ts * 0.6);
      ctx.fillStyle = '#ffcc33';
      ctx.beginPath();
      ctx.arc(sx + ts * 0.5, sy + ts * 0.3, ts * 0.17, 0, Math.PI * 2);
      ctx.fill();
      ctx.fillStyle = '#ff7a18';
      ctx.beginPath();
      ctx.arc(sx + ts * 0.5, sy + ts * 0.26, ts * 0.09, 0, Math.PI * 2);
      ctx.fill();
    } else if (b === 'bedrock') {
      ctx.fillStyle = '#3a3a3a';
      ctx.fillRect(sx, sy, ts, ts);
      ctx.fillStyle = '#232323';
      for (i = 0; i < 5; i++) {
        var rb = hash(x * 19 + i, y * 23);
        ctx.fillRect(sx + rb * ts * 0.8, sy + hash(x * 29, y * 31 + i) * ts * 0.8, ts * 0.2, ts * 0.2);
      }
    }
  }

  function drawItemIcon(canvasEl, item) {
    var ictx = canvasEl.getContext('2d');
    ictx.clearRect(0, 0, canvasEl.width, canvasEl.height);
    if (item === 'glass' || item === 'torch') {
      ictx.fillStyle = 'rgba(0,0,0,0.35)';
      ictx.fillRect(0, 0, canvasEl.width, canvasEl.height);
    }
    var savedCtx = ctx;
    var savedTile = tileSize;
    try {
      ctx = ictx;
      tileSize = canvasEl.width;
      drawBlock(item, 0, 0, 3, 5);
    } finally {
      ctx = savedCtx;
      tileSize = savedTile;
    }
  }

  function drawSky(t) {
    var col = skyColor(t);
    var g = ctx.createLinearGradient(0, 0, 0, canvas.height);
    g.addColorStop(0, rgb(col));
    g.addColorStop(1, rgb(lighten(col, 0.25)));
    ctx.fillStyle = g;
    ctx.fillRect(0, 0, canvas.width, canvas.height);

    var horizon = canvas.height * 0.6;
    var arc = canvas.height * 0.45;

    var sa = starAlpha(t);
    if (sa > 0.01) {
      ctx.save();
      ctx.fillStyle = 'rgba(255,255,255,' + sa.toFixed(3) + ')';
      for (var i = 0; i < STARS.length; i++) {
        var s = STARS[i];
        ctx.fillRect(s.x * canvas.width, s.y * horizon, s.r, s.r);
      }
      ctx.restore();
    }

    var sp = sunPosition(t);
    if (sp) {
      var sx = sp.x * canvas.width;
      var sy = horizon - sp.arc * arc;
      var glow = ctx.createRadialGradient(sx, sy, 0, sx, sy, tileSize * 3);
      glow.addColorStop(0, 'rgba(255,216,74,0.55)');
      glow.addColorStop(1, 'rgba(255,216,74,0)');
      ctx.fillStyle = glow;
      ctx.beginPath();
      ctx.arc(sx, sy, tileSize * 3, 0, Math.PI * 2);
      ctx.fill();
      ctx.fillStyle = '#ffd84a';
      ctx.beginPath();
      ctx.arc(sx, sy, tileSize * 1.2, 0, Math.PI * 2);
      ctx.fill();
    }

    var mp = moonPosition(t);
    if (mp) {
      var mx = mp.x * canvas.width;
      var my = horizon - mp.arc * arc;
      ctx.fillStyle = '#f2f2e6';
      ctx.beginPath();
      ctx.arc(mx, my, tileSize * 1.0, 0, Math.PI * 2);
      ctx.fill();
      ctx.fillStyle = 'rgba(180,180,170,0.7)';
      ctx.beginPath();
      ctx.arc(mx - tileSize * 0.3, my - tileSize * 0.2, tileSize * 0.25, 0, Math.PI * 2);
      ctx.fill();
    }
  }

  var CLOUDS = [];
  (function () {
    for (var i = 0; i < 6; i++) {
      CLOUDS.push({
        x: (i * 23) % 120,
        y: 2 + ((i * 17) % 12),
        s: 0.8 + (i % 3) * 0.3,
        speed: 0.6 + (i % 4) * 0.15
      });
    }
  })();

  var STARS = [];
  (function () {
    for (var i = 0; i < 60; i++) {
      STARS.push({
        x: hash(i * 7 + 1, i * 13 + 3),
        y: hash(i * 17 + 5, i * 23 + 7),
        r: 1 + hash(i * 31, i * 37) * 1.5
      });
    }
  })();

  function drawClouds(t, nightDark) {
    var dim = 0.4 + 0.6 * nightDark;
    ctx.save();
    ctx.fillStyle = 'rgba(255,255,255,' + (0.9 * dim).toFixed(3) + ')';
    for (var i = 0; i < CLOUDS.length; i++) {
      var c = CLOUDS[i];
      var drift = (t * c.speed) % 120;
      var baseX = ((c.x + drift) % 120) - 10;
      var sx = (baseX - camera.x * 0.4) * tileSize;
      var sy = (c.y - camera.y * 0.4) * tileSize;
      var unit = tileSize * c.s;
      if (sx + unit * 6 < 0 || sx - unit * 6 > canvas.width) { continue; }
      ctx.beginPath();
      ctx.arc(sx, sy, unit * 1.0, 0, Math.PI * 2);
      ctx.arc(sx + unit * 1.1, sy - unit * 0.3, unit * 1.2, 0, Math.PI * 2);
      ctx.arc(sx + unit * 2.3, sy, unit * 1.0, 0, Math.PI * 2);
      ctx.arc(sx + unit * 1.1, sy + unit * 0.4, unit * 1.1, 0, Math.PI * 2);
      ctx.arc(sx + unit * 0.5, sy + unit * 0.3, unit * 0.8, 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.restore();
  }

  function drawWorld(nightAlpha) {
    if (!world) { return; }
    var x0 = Math.max(0, Math.floor(camera.x));
    var y0 = Math.max(0, Math.floor(camera.y));
    var x1 = Math.min(world.width - 1, Math.ceil(camera.x + canvas.width / tileSize));
    var y1 = Math.min(world.height - 1, Math.ceil(camera.y + canvas.height / tileSize));
    var torches = [];
    var x, y;
    for (y = y0; y <= y1; y++) {
      for (x = x0; x <= x1; x++) {
        if (blockAt(x, y) === 'torch') { torches.push({ x: x, y: y }); }
      }
    }
    for (y = y0; y <= y1; y++) {
      for (x = x0; x <= x1; x++) {
        var b = blockAt(x, y);
        var sx = (x - camera.x) * tileSize;
        var sy = (y - camera.y) * tileSize;
        if (b !== 'air') { drawBlock(b, sx, sy, x, y); }
        var ground = groundSurface[x] !== undefined ? groundSurface[x] : (surface[x] !== undefined ? surface[x] : 0);
        if (b === 'air' && y < ground) { continue; }
        var light = 0;
        for (var t = 0; t < torches.length; t++) {
          var d = Math.sqrt(Math.pow(torches[t].x - x, 2) + Math.pow(torches[t].y - y, 2));
          if (d <= 5) { light = Math.max(light, 1 - d / 5); }
        }
        var depthDark = Math.min(0.82, Math.max(0, y - ground) / 28);
        var nightDark = b !== 'air' ? nightAlpha : 0;
        var dark = Math.max(depthDark, nightDark);
        var alpha = dark * (1 - light);
        if (alpha > 0.01) {
          ctx.fillStyle = 'rgba(0,0,0,' + alpha.toFixed(3) + ')';
          ctx.fillRect(sx, sy, tileSize + 1, tileSize + 1);
        }
        if (light > 0.01) {
          ctx.fillStyle = 'rgba(255,170,60,' + (light * 0.28).toFixed(3) + ')';
          ctx.fillRect(sx, sy, tileSize + 1, tileSize + 1);
        }
      }
    }
  }

  function drawCharacter(px, py, name, phase, isSelf) {
    var ts = tileSize;
    var cx = (px - camera.x) * ts;
    var cy = (py - camera.y) * ts;
    var w = ts * 0.6;
    var h = ts * 1.8;
    var left = cx - w / 2;
    var top = cy - h / 2;
    var swing = Math.sin(phase) * ts * 0.18;
    ctx.fillStyle = '#2b3a67';
    ctx.fillRect(left + w * 0.1, top + h * 0.62, w * 0.3, h * 0.38 + swing);
    ctx.fillRect(left + w * 0.6, top + h * 0.62, w * 0.3, h * 0.38 - swing);
    ctx.fillStyle = isSelf ? '#3f8efc' : '#e05a4f';
    ctx.fillRect(left, top + h * 0.3, w, h * 0.36);
    ctx.fillStyle = '#f2c49b';
    ctx.fillRect(left + w * 0.1, top, w * 0.8, h * 0.3);
    ctx.fillStyle = '#ffffff';
    ctx.font = Math.max(10, ts * 0.4) + 'px sans-serif';
    ctx.textAlign = 'center';
    ctx.fillText(name, cx, top - ts * 0.2);
  }

  function darkenPlayer(px, py, nightAlpha) {
    if (nightAlpha <= 0.01) { return; }
    var light = torchLightAt(px, py);
    var alpha = nightAlpha * (1 - light);
    if (alpha <= 0.01) { return; }
    var ts = tileSize;
    var cx = (px - camera.x) * ts;
    var cy = (py - camera.y) * ts;
    var w = ts * 0.6;
    var h = ts * 1.8;
    ctx.fillStyle = 'rgba(0,0,0,' + alpha.toFixed(3) + ')';
    ctx.fillRect(cx - w / 2, cy - h / 2, w, h);
  }

  function drawPlayers(nightAlpha) {
    if (self) {
      drawCharacter(self.x, self.y, self.name, walkPhase, true);
      darkenPlayer(self.x, self.y, nightAlpha);
    }
    for (var key in others) {
      if (Object.prototype.hasOwnProperty.call(others, key)) {
        var p = others[key];
        drawCharacter(p.x, p.y, key, p.phase || 0, false);
        darkenPlayer(p.x, p.y, nightAlpha);
      }
    }
  }

  function drawHud(t) {
    var cx = 30;
    var cy = 30;
    var r = 20;
    ctx.save();
    ctx.beginPath();
    ctx.arc(cx, cy, r, 0, Math.PI * 2);
    ctx.fillStyle = 'rgba(0,0,0,0.45)';
    ctx.fill();
    ctx.strokeStyle = 'rgba(255,255,255,0.5)';
    ctx.lineWidth = 2;
    ctx.stroke();
    ctx.clip();
    var phase = cyclePhase(t);
    if (phase === 'day') {
      ctx.fillStyle = '#ffd84a';
      ctx.beginPath();
      ctx.arc(cx, cy, r * 0.55, 0, Math.PI * 2);
      ctx.fill();
    } else if (phase === 'night') {
      ctx.fillStyle = '#f2f2e6';
      ctx.beginPath();
      ctx.arc(cx, cy, r * 0.55, 0, Math.PI * 2);
      ctx.fill();
      ctx.fillStyle = 'rgba(180,180,170,0.8)';
      ctx.beginPath();
      ctx.arc(cx - r * 0.15, cy - r * 0.1, r * 0.15, 0, Math.PI * 2);
      ctx.fill();
    } else {
      ctx.fillStyle = '#ffd84a';
      ctx.beginPath();
      ctx.arc(cx, cy, r * 0.55, Math.PI, 0);
      ctx.fill();
      ctx.strokeStyle = '#ffd84a';
      ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.moveTo(cx - r * 0.55, cy);
      ctx.lineTo(cx + r * 0.55, cy);
      ctx.stroke();
    }
    ctx.restore();
  }

  function render() {
    var t = currentCycleTime();
    var nightDark = nightDarkening(t);
    var nightAlpha = Math.min(0.65, (1 - nightDark) * 0.9);
    drawSky(t);
    drawClouds(t, nightDark);
    drawWorld(nightAlpha);
    drawPlayers(nightAlpha);
    drawHud(t);
  }

"""
