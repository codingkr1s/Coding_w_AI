"""UI and game-loop JavaScript for the BlockWorld 2D client.

Game loop, surface, hotbar, overlay, actions, message handling, websocket and
input handlers.  Kept verbatim from the original single-string page.

[wingman: component:GameClient DD-21]
"""

CLIENT_UI_JS = """  function frame(now) {
    if (!running) { return; }
    if (!lastFrame) { lastFrame = now; }
    var dt = (now - lastFrame) / 1000;
    lastFrame = now;
    if (dt > 0.25) { dt = 0.25; }
    accumulator += dt;
    var guard = 0;
    while (accumulator >= STEP && guard < 8) {
      stepPhysics(STEP);
      accumulator -= STEP;
      guard++;
    }
    if (guard >= 8) { accumulator = 0; }
    updateCamera();
    render();
    requestAnimationFrame(frame);
  }

  function computeGroundSurface(x) {
    if (!world) { return; }
    var top = world.height - 1;
    for (var y = 0; y < world.height; y++) {
      var b = world.grid[y][x];
      if (b === 'grass' || b === 'dirt' || b === 'sand' || b === 'stone') { top = y; break; }
    }
    groundSurface[x] = top;
  }

  function computeSurface() {
    surface = [];
    if (!world) { return; }
    for (var x = 0; x < world.width; x++) {
      var top = world.height - 1;
      for (var y = 0; y < world.height; y++) {
        if (world.grid[y][x] !== 'air') { top = y; break; }
      }
      surface[x] = top;
      computeGroundSurface(x);
    }
  }

  function posOf(p) {
    if (!p) { return { x: 0, y: 0 }; }
    if (typeof p.x === 'number') { return { x: p.x, y: p.y }; }
    if (Array.isArray(p)) { return { x: p[0], y: p[1] }; }
    return { x: 0, y: 0 };
  }

  function showFeedback(text) {
    feedbackEl.textContent = text;
    feedbackEl.classList.add('show');
    if (feedbackTimer) { clearTimeout(feedbackTimer); }
    feedbackTimer = setTimeout(function () {
      feedbackEl.classList.remove('show');
    }, 2000);
  }

  function buildHotbar() {
    hotbarEl.innerHTML = '';
    for (var i = 0; i < HOTBAR_ORDER.length; i++) {
      var slot = document.createElement('div');
      slot.className = 'slot';
      slot.dataset.index = String(i);
      var keyLabel = i === 9 ? '0' : String(i + 1);
      slot.innerHTML = '<span class="key">' + keyLabel + '</span><canvas class="icon" width="40" height="40"></canvas><span class="count"></span>';
      var item = HOTBAR_ORDER[i];
      if (item) { slot.title = item; }
      drawItemIcon(slot.querySelector('.icon'), item);
      (function (index) {
        slot.addEventListener('click', function () {
          activeSlot = index;
          renderHotbar();
        });
      })(i);
      hotbarEl.appendChild(slot);
    }
    renderHotbar();
  }

  function renderHotbar() {
    var slots = hotbarEl.children;
    for (var i = 0; i < slots.length; i++) {
      var item = HOTBAR_ORDER[i];
      var count = slots[i].querySelector('.count');
      var held = self && self.inventory ? (self.inventory[item] || 0) : 0;
      count.textContent = String(held);
      if (held === 0) { slots[i].classList.add('empty'); }
      else { slots[i].classList.remove('empty'); }
      if (i === activeSlot) { slots[i].classList.add('active'); }
      else { slots[i].classList.remove('active'); }
    }
  }

  function renderOverlay() {
    overlayItemsEl.innerHTML = '';
    for (var i = 0; i < ITEM_ORDER.length; i++) {
      var item = ITEM_ORDER[i];
      var held = self && self.inventory ? (self.inventory[item] || 0) : 0;
      var tile = document.createElement('div');
      tile.className = 'tile';
      if (held === 0) { tile.classList.add('empty'); }
      var iconCanvas = document.createElement('canvas');
      iconCanvas.width = 48;
      iconCanvas.height = 48;
      drawItemIcon(iconCanvas, item);
      tile.appendChild(iconCanvas);
      var count = document.createElement('span');
      count.className = 'count';
      count.textContent = String(held);
      tile.appendChild(count);
      var nameEl = document.createElement('div');
      nameEl.textContent = item;
      tile.appendChild(nameEl);
      overlayItemsEl.appendChild(tile);
    }
    overlayRecipesEl.innerHTML = '';
    for (var r = 0; r < recipes.length; r++) {
      var recipe = recipes[r];
      var line = document.createElement('div');
      line.className = 'recipe';
      var canCraft = true;
      for (var key in recipe.inputs) {
        if (Object.prototype.hasOwnProperty.call(recipe.inputs, key)) {
          var need = recipe.inputs[key];
          var have = self && self.inventory ? (self.inventory[key] || 0) : 0;
          if (have < need) { canCraft = false; }
          var amount = document.createElement('span');
          amount.textContent = need + ' x';
          line.appendChild(amount);
          var inCanvas = document.createElement('canvas');
          inCanvas.width = 32;
          inCanvas.height = 32;
          drawItemIcon(inCanvas, key);
          line.appendChild(inCanvas);
        }
      }
      var arrow = document.createElement('span');
      arrow.className = 'arrow';
      arrow.textContent = '\u2192';
      line.appendChild(arrow);
      var outAmount = document.createElement('span');
      outAmount.textContent = recipe.output_count + ' x';
      line.appendChild(outAmount);
      var outCanvas = document.createElement('canvas');
      outCanvas.width = 32;
      outCanvas.height = 32;
      drawItemIcon(outCanvas, recipe.output);
      line.appendChild(outCanvas);
      var button = document.createElement('button');
      button.textContent = 'Craft';
      button.disabled = !canCraft;
      (function (recipeId) {
        button.addEventListener('click', function () {
          if (ws && ws.readyState === 1) {
            ws.send(JSON.stringify({ type: 'craft', recipe_id: recipeId }));
          }
        });
      })(recipe.recipe_id);
      line.appendChild(button);
      overlayRecipesEl.appendChild(line);
    }
  }

  function toggleOverlay() {
    overlayOpen = !overlayOpen;
    if (overlayOpen) {
      renderOverlay();
      overlayEl.classList.remove('hidden');
    } else {
      overlayEl.classList.add('hidden');
    }
  }

  function jump() {
    if (!self) { return; }
    if (self.onGround) {
      self.vy = -JUMP_SPEED;
      self.onGround = false;
    }
  }

  function mine(x, y) {
    if (ws && ws.readyState === 1) {
      ws.send(JSON.stringify({ type: 'mine', x: x, y: y }));
    }
  }

  function place(x, y) {
    if (ws && ws.readyState === 1) {
      ws.send(JSON.stringify({ type: 'place', x: x, y: y, slot: activeSlot }));
    }
  }

  function handleMessage(msg) {
    if (!msg || !msg.type) { return; }
    if (msg.type === 'world_state') {
      var grid = msg.grid || [];
      world = {
        width: grid.length > 0 ? grid[0].length : 0,
        height: grid.length,
        grid: grid
      };
      computeSurface();
      timeOfDay = typeof msg.time_of_day === 'number' ? msg.time_of_day : 0;
      timeOfDayReceivedAt = performance.now();
      var me = msg.player_state;
      var p = posOf(me.position);
      self = {
        name: me.name,
        x: p.x,
        y: p.y,
        vx: 0,
        vy: 0,
        onGround: false,
        inventory: me.inventory || {}
      };
      others = {};
      for (var i = 0; i < msg.players.length; i++) {
        var other = msg.players[i];
        if (other.name === self.name) { continue; }
        var op = posOf(other.position);
        others[other.name] = { x: op.x, y: op.y, phase: 0 };
      }
      recipes = msg.recipes || [];
      startScreen.classList.add('hidden');
      hotbarEl.classList.remove('hidden');
      buildHotbar();
      running = true;
      lastFrame = 0;
      accumulator = 0;
      requestAnimationFrame(frame);
      if (reportTimer) { clearInterval(reportTimer); }
      reportTimer = setInterval(function () {
        if (ws && ws.readyState === 1 && self) {
          ws.send(JSON.stringify({ type: 'move', x: self.x, y: self.y, t: Date.now() / 1000 }));
        }
      }, 100);
    } else if (msg.type === 'error') {
      startError.textContent = msg.message;
      if (ws) { ws.close(); }
    } else if (msg.type === 'player_joined') {
      if (!self) { return; }
      if (msg.player.name === self.name) { return; }
      var jp = posOf(msg.player.position);
      others[msg.player.name] = { x: jp.x, y: jp.y, phase: 0 };
    } else if (msg.type === 'player_left') {
      delete others[msg.name];
    } else if (msg.type === 'player_moved') {
      if (msg.name === (self && self.name)) { return; }
      if (!others[msg.name]) { others[msg.name] = { x: msg.x, y: msg.y, phase: 0 }; }
      others[msg.name].x = msg.x;
      others[msg.name].y = msg.y;
      others[msg.name].phase += 0.4;
    } else if (msg.type === 'block_changed') {
      if (!world) { return; }
      if (msg.y >= 0 && msg.y < world.height && msg.x >= 0 && msg.x < world.width) {
        world.grid[msg.y][msg.x] = msg.block;
        var top = world.height - 1;
        for (var y = 0; y < world.height; y++) {
          if (world.grid[y][msg.x] !== 'air') { top = y; break; }
        }
        surface[msg.x] = top;
        computeGroundSurface(msg.x);
      }
    } else if (msg.type === 'inventory_update') {
      if (self) {
        self.inventory = msg.inventory || {};
        renderHotbar();
        if (overlayOpen) { renderOverlay(); }
      }
    } else if (msg.type === 'feedback') {
      showFeedback(msg.message);
    } else if (msg.type === 'position_correction') {
      if (self) {
        self.x = msg.x;
        self.y = msg.y;
        self.vx = 0;
        self.vy = 0;
      }
    }
  }

  function connect(name) {
    var proto = location.protocol === 'https:' ? 'wss:' : 'ws:';
    ws = new WebSocket(proto + '//' + location.host + '/ws');
    ws.addEventListener('open', function () {
      ws.send(JSON.stringify({ type: 'join', name: name }));
    });
    ws.addEventListener('message', function (event) {
      var msg;
      try { msg = JSON.parse(event.data); } catch (err) { return; }
      handleMessage(msg);
    });
    ws.addEventListener('close', function () {
      running = false;
      if (reportTimer) { clearInterval(reportTimer); reportTimer = null; }
      hotbarEl.classList.add('hidden');
      overlayEl.classList.add('hidden');
      overlayOpen = false;
      startScreen.classList.remove('hidden');
      startError.textContent = 'Disconnected from the world.';
    });
  }

  function play() {
    var name = nameInput.value.trim();
    if (name.length < 1 || name.length > 16) {
      startError.textContent = 'Enter a name of 1-16 characters.';
      return;
    }
    startError.textContent = '';
    connect(name);
  }

  playButton.addEventListener('click', play);
  nameInput.addEventListener('keydown', function (event) {
    if (event.key === 'Enter') { play(); }
  });

  window.addEventListener('keydown', function (event) {
    if (event.key === 'e' || event.key === 'E') {
      if (running) { toggleOverlay(); }
      event.preventDefault();
      return;
    }
    if (overlayOpen) { return; }
    if (event.key === 'ArrowLeft' || event.key === 'a' || event.key === 'A') { keys.left = true; }
    if (event.key === 'ArrowRight' || event.key === 'd' || event.key === 'D') { keys.right = true; }
    if (event.key === ' ' || event.key === 'w' || event.key === 'W' || event.key === 'ArrowUp') {
      jump();
      event.preventDefault();
    }
    if (event.key >= '1' && event.key <= '9') {
      activeSlot = parseInt(event.key, 10) - 1;
      renderHotbar();
    }
    if (event.key === '0') {
      activeSlot = 9;
      renderHotbar();
    }
  });

  window.addEventListener('keyup', function (event) {
    if (event.key === 'ArrowLeft' || event.key === 'a' || event.key === 'A') { keys.left = false; }
    if (event.key === 'ArrowRight' || event.key === 'd' || event.key === 'D') { keys.right = false; }
  });

  canvas.addEventListener('contextmenu', function (event) { event.preventDefault(); });

  canvas.addEventListener('mousedown', function (event) {
    if (!self || overlayOpen || !running) { return; }
    var rect = canvas.getBoundingClientRect();
    var wx = camera.x + (event.clientX - rect.left) / tileSize;
    var wy = camera.y + (event.clientY - rect.top) / tileSize;
    var bx = Math.floor(wx);
    var by = Math.floor(wy);
    if (event.button === 2) {
      place(bx, by);
      return;
    }
    if (event.button === 0) {
      if (blockAt(bx, by) === 'air') { place(bx, by); }
      else { mine(bx, by); }
    }
  });

  canvas.addEventListener('wheel', function (event) {
    if (!running || overlayOpen) { return; }
    var delta = event.deltaY > 0 ? 1 : -1;
    activeSlot = (activeSlot + delta + HOTBAR_ORDER.length) % HOTBAR_ORDER.length;
    renderHotbar();
    event.preventDefault();
  }, { passive: false });
})();
"""
