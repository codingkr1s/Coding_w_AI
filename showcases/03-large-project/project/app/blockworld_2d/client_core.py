"""Core JavaScript for the BlockWorld 2D client.

Strict mode, constants, DOM references, state variables, resize, blockAt,
isSolid, collides, moveX, moveY, stepPhysics and updateCamera.  Kept verbatim
from the original single-string page.

[wingman: component:GameClient DD-21]
"""

CLIENT_CORE_JS = """(function () {
  'use strict';

  var SOLID = { grass: 1, dirt: 1, stone: 1, wood: 1, planks: 1, bedrock: 1, sand: 1, glass: 1, bricks: 1 };
  var HOTBAR_ORDER = ['dirt', 'stone', 'wood', 'planks', 'workbench', 'torch', 'bricks', 'glass', 'sand', 'leaves'];
  var ITEM_ORDER = ['dirt', 'stone', 'wood', 'planks', 'workbench', 'torch', 'bricks', 'glass', 'sand', 'leaves'];
  var ITEM_COLORS = { dirt: '#8b5a2b', stone: '#8a8a8a', wood: '#6b4a2b', planks: '#b98a4b', workbench: '#a06a35', torch: '#ffcc33', bricks: '#a5452f', glass: '#bfe1ff', sand: '#e3d39a', leaves: '#2f7d32' };

  var MOVE_SPEED = 6.0;
  var GRAVITY = 30.0;
  var JUMP_SPEED = 11.0;
  var HALF_W = 0.3;
  var HALF_H = 0.9;
  var MAX_FALL = 40.0;
  var STEP = 1 / 60;

  var DAY_LENGTH = 150;
  var SUNSET_LENGTH = 30;
  var NIGHT_LENGTH = 60;
  var SUNRISE_LENGTH = 30;
  var CYCLE_LENGTH = 270;

  var canvas = document.getElementById('game');
  var ctx = canvas.getContext('2d');
  var startScreen = document.getElementById('start-screen');
  var nameInput = document.getElementById('name-input');
  var playButton = document.getElementById('play-button');
  var startError = document.getElementById('start-error');
  var hotbarEl = document.getElementById('hotbar');
  var overlayEl = document.getElementById('overlay');
  var overlayItemsEl = document.getElementById('overlay-items');
  var overlayRecipesEl = document.getElementById('overlay-recipes');
  var feedbackEl = document.getElementById('feedback');

  var ws = null;
  var world = null;
  var surface = [];
  var groundSurface = [];
  var self = null;
  var others = {};
  var recipes = [];
  var activeSlot = 0;
  var overlayOpen = false;
  var keys = { left: false, right: false };
  var camera = { x: 0, y: 0 };
  var tileSize = 32;
  var lastFrame = 0;
  var accumulator = 0;
  var walkPhase = 0;
  var feedbackTimer = null;
  var reportTimer = null;
  var running = false;
  var timeOfDay = 0;
  var timeOfDayReceivedAt = 0;

  function resize() {
    canvas.width = window.innerWidth;
    canvas.height = window.innerHeight;
    tileSize = Math.max(16, canvas.width / 40);
  }
  window.addEventListener('resize', resize);
  resize();

  function blockAt(x, y) {
    if (!world) { return 'air'; }
    if (x < 0 || y < 0 || x >= world.width || y >= world.height) { return 'air'; }
    return world.grid[y][x];
  }

  function isSolid(x, y) {
    return SOLID[blockAt(x, y)] === 1;
  }

  function collides(px, py) {
    var x0 = Math.floor(px - HALF_W);
    var x1 = Math.floor(px + HALF_W - 0.000001);
    var y0 = Math.floor(py - HALF_H);
    var y1 = Math.floor(py + HALF_H - 0.000001);
    for (var y = y0; y <= y1; y++) {
      for (var x = x0; x <= x1; x++) {
        if (isSolid(x, y)) { return true; }
      }
    }
    return false;
  }

  function moveX(dx) {
    var steps = Math.max(1, Math.ceil(Math.abs(dx) / 0.05));
    for (var i = 0; i < steps; i++) {
      var nx = self.x + dx / steps;
      if (!collides(nx, self.y)) { self.x = nx; } else { return true; }
    }
    return false;
  }

  function moveY(dy) {
    var steps = Math.max(1, Math.ceil(Math.abs(dy) / 0.05));
    for (var i = 0; i < steps; i++) {
      var ny = self.y + dy / steps;
      if (!collides(self.x, ny)) { self.y = ny; } else { return true; }
    }
    return false;
  }

  function stepPhysics(dt) {
    if (!self) { return; }
    var dir = 0;
    if (keys.left) { dir -= 1; }
    if (keys.right) { dir += 1; }
    self.vx = dir * MOVE_SPEED;
    if (self.vx !== 0) {
      moveX(self.vx * dt);
      walkPhase += dt * 10;
    } else {
      walkPhase = 0;
    }

    self.vy = Math.min(self.vy + GRAVITY * dt, MAX_FALL);
    var blocked = moveY(self.vy * dt);
    if (blocked) {
      if (self.vy > 0) { self.onGround = true; }
      self.vy = 0;
    } else {
      self.onGround = false;
    }
  }

  function updateCamera() {
    if (!self || !world) { return; }
    var viewW = canvas.width / tileSize;
    var viewH = canvas.height / tileSize;
    var targetX = self.x - viewW / 2;
    var targetY = self.y - viewH / 2;
    targetX = Math.max(0, Math.min(Math.max(0, world.width - viewW), targetX));
    targetY = Math.max(0, Math.min(Math.max(0, world.height - viewH), targetY));
    camera.x = targetX;
    camera.y = targetY;
  }

"""
