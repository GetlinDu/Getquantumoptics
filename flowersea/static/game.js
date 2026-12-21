/* Quantum KOF: Gaussian Boson Sampling Arena - Frontend Game & Optical Schematic Engine */
(() => {
  "use strict";

  const arenaCanvas = document.getElementById("arenaCanvas");
  const arenaCtx = arenaCanvas.getContext("2d");
  const opticsCanvas = document.getElementById("opticsCanvas");
  const opticsCtx = opticsCanvas.getContext("2d");

  const GROUND_Y = 362;
  const STAGE_LEFT = 65;
  const STAGE_RIGHT = 1055;
  const GRAVITY = 0.82;

  const CATEGORY_META = {
    attack: { label: "基础拳脚", color: "#38bdf8" },
    combo: { label: "聚束/纠缠连招", color: "#25f4ee" },
    special: { label: "特殊必杀技", color: "#a96eff" },
    guard: { label: "光子护盾防守", color: "#2ee59d" },
    move: { label: "身法位移", color: "#fbbf24" },
    idle: { label: "真空调息回气", color: "#64748b" },
    overload: { label: "量子过载硬直", color: "#ff495c" },
  };

  // Global Application State
  const app = {
    mode: "human_vs_gbs", // 'human_vs_gbs' | 'gbs_vs_gbs'
    inspectTarget: "p2",  // 'p1' | 'p2'
    adaptiveAi: true,
    sampleIntervalMs: 620,
    paused: false,
    detectors: [],
    clementsPairs: [],
    presets: {},
    actionTable: [],
    activePreset: { p1: "balanced_kof", p2: "balanced_kof" },
    bench: {
      p1: null, // analytics object from Python backend
      p2: null,
    },
    latestShot: {
      p1: null,
      p2: null,
    },
    pulseAnim: {
      p1: { t: 1.0, clicks: [0, 0, 0, 0, 0, 0, 0, 0] },
      p2: { t: 1.0, clicks: [0, 0, 0, 0, 0, 0, 0, 0] },
    },
    manualTestBits: [1, 0, 0, 0, 1, 0, 0, 0], // Default Port 1 two-photon bunching (6A)
    shotLog: [],
    pendingSample: { p1: false, p2: false },
  };

  // Match & Fighter Combat State
  const match = {
    round: 1,
    timer: 99,
    timerAccumMs: 0,
    p1Wins: 0,
    p2Wins: 0,
    koBannerTimer: 0,
    koText: "",
    hitstopFrames: 0,
    shakeFrames: 0,
    beamFlashFrames: 0,
    projectiles: [],
    particles: [],
    floatTexts: [],
    lastSampleTime: { p1: 0, p2: 0 },
  };

  function createFighter(id, name, x, facing, palette) {
    return {
      id,
      name,
      x,
      y: GROUND_Y,
      vx: 0,
      vy: 0,
      facing,
      palette,
      hp: 100,
      trailHp: 100,
      energy: 40,
      stance: "stand", // 'stand' | 'crouch' | 'jump'
      state: "idle",   // 'idle' | 'move' | 'attack' | 'guard' | 'overload' | 'hitstun' | 'ko'
      stateFrames: 0,
      totalStateFrames: 0,
      currentMove: null,
      moveHitApplied: false,
      comboCount: 0,
      comboTimer: 0,
      guardFlash: 0,
      overloadSparks: 0,
      ribbonPhase: Math.random() * 6.28,
    };
  }

  let p1 = createFighter("p1", "武者 · 凯 K-ZERO", 290, 1, {
    primary: "#25f4ee",
    secondary: "#1b76ff",
    glow: "rgba(37, 244, 238, 0.55)",
    cloth: "#e8f4ff",
  });
  let p2 = createFighter("p2", "量子宗师 · 九章 JZ-IV", 830, -1, {
    primary: "#ff3b8d",
    secondary: "#a96eff",
    glow: "rgba(255, 59, 141, 0.55)",
    cloth: "#ffe8f3",
  });

  // Keyboard Input State for Human P1
  const keys = {};
  window.addEventListener("keydown", (e) => {
    if (["ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight", "Space"].includes(e.code)) {
      e.preventDefault();
    }
    const k = e.key.toLowerCase();
    const firstPress = !keys[k];
    keys[k] = true;
    keys[e.code] = true;

    if (firstPress && app.mode === "human_vs_gbs" && !app.paused && match.koBannerTimer === 0) {
      handleHumanAttackTrigger(k);
    }
  });

  window.addEventListener("keyup", (e) => {
    keys[e.key.toLowerCase()] = false;
    keys[e.code] = false;
  });

  function getHumanDirection() {
    const left = keys["a"] || keys["ArrowLeft"];
    const right = keys["d"] || keys["ArrowRight"];
    const up = keys["w"] || keys["ArrowUp"];
    const down = keys["s"] || keys["ArrowDown"];

    // Relative to facing direction (+1 means right is forward)
    let rawX = (right ? 1 : 0) - (left ? 1 : 0);
    const relForward = rawX * p1.facing; // +1 forward, -1 back
    const stanceY = up && !down ? "jump" : (down && !up ? "crouch" : "stand");
    return { rawX, relForward, stanceY };
  }

  function handleHumanAttackTrigger(key) {
    if (["hitstun", "overload", "ko"].includes(p1.state)) return;
    if (p1.state === "attack" && p1.stateFrames > 4) return;

    const { relForward, stanceY } = getHumanDirection();
    const d_fwd = relForward > 0 ? 1 : 0;
    const d_back = relForward < 0 ? 1 : 0;
    const d_jump = (stanceY === "jump" || p1.y < GROUND_Y - 8) ? 1 : 0;
    const d_crouch = (!d_jump && stanceY === "crouch") ? 1 : 0;

    let d_punch = key === "j" || keys["j"] ? 1 : 0;
    let d_kick = key === "k" || keys["k"] ? 1 : 0;
    let d_guard = key === "l" || keys["l"] ? 1 : 0;
    let d_special = (key === "u" || key === "i") ? 1 : 0;

    if (!d_punch && !d_kick && !d_guard && !d_special) return;

    const bits = [d_fwd, d_back, d_jump, d_crouch, d_punch, d_kick, d_guard, d_special];
    const mask = bits.reduce((acc, b, idx) => acc | ((b ? 1 : 0) << idx), 0);
    const action = app.actionTable[mask];
    if (action) {
      executeFighterAction(p1, p2, action, false);
    }
  }

  // API Helpers
  async function apiGet(url) {
    const res = await fetch(url);
    return res.json();
  }

  async function apiPost(url, body) {
    const res = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    return res.json();
  }

  // Execute a decoded KOF action on `actor` against `opponent`
  function executeFighterAction(actor, opponent, rawAction, fromQuantumSample = true) {
    if (actor.hp <= 0 || match.koBannerTimer > 0) return;
    if (["hitstun", "overload", "ko"].includes(actor.state) && actor.stateFrames > 0) {
      return;
    }
    // Allow new quantum pulse if fighter is idle/moving/guarding or near end of recovery
    if (actor.state === "attack" && actor.stateFrames > 3) {
      return;
    }

    let action = { ...rawAction };

    // Energy check for Special moves: if insufficient energy, convert into Close Energy Pulse Palm
    if (action.energy_cost > 0 && actor.energy < action.energy_cost) {
      action = {
        ...action,
        action_id: "energy_palm_fallback",
        name_zh: "聚能脉冲掌 (蓄能)",
        kof_notation: "5D*",
        hit_level: "mid",
        damage: 8,
        range_px: 105,
        startup_frames: 6,
        recovery_frames: 11,
        energy_cost: 0,
        energy_gain: 15,
      };
    }

    actor.energy = Math.max(0, Math.min(100, actor.energy - action.energy_cost + action.energy_gain));
    actor.currentMove = action;
    actor.moveHitApplied = false;

    // Overload stagger!
    if (action.category === "overload") {
      actor.state = "overload";
      actor.stateFrames = 38;
      actor.totalStateFrames = 38;
      actor.overloadSparks = 38;
      actor.vx = 0;
      spawnFloatText(actor.x, actor.y - 125, "⚡量子过载破绽!", "#ff495c");
      spawnParticles(actor.x, actor.y - 60, "#ff495c", 16);
      return;
    }

    // Idle vacuum breath
    if (action.category === "idle") {
      actor.state = "idle";
      actor.stateFrames = 14;
      actor.totalStateFrames = 14;
      actor.stance = "stand";
      if (fromQuantumSample) {
        spawnFloatText(actor.x, actor.y - 115, `真空回气 +${action.energy_gain}`, "#7dd3fc");
        spawnParticles(actor.x, actor.y - 50, "#38bdf8", 7);
      }
      return;
    }

    // Vertical Jump / Crouch transitions
    if (action.stance_y === "jump" && actor.y >= GROUND_Y - 2) {
      actor.vy = -14.8;
      actor.stance = "jump";
    } else if (action.stance_y === "crouch" && actor.y >= GROUND_Y - 2) {
      actor.stance = "crouch";
    } else if (actor.y >= GROUND_Y - 2) {
      actor.stance = "stand";
    }

    // Horizontal momentum along facing direction
    if (action.move_x !== 0) {
      actor.vx = action.move_x * actor.facing * 4.4;
    } else if (actor.y >= GROUND_Y - 2) {
      actor.vx = 0;
    }

    if (action.category === "guard") {
      actor.state = "guard";
      actor.stateFrames = 22;
      actor.totalStateFrames = 22;
      actor.guardFlash = 22;
      if (fromQuantumSample) {
        spawnFloatText(actor.x, actor.y - 112, action.name_zh, "#2ee59d");
      }
      return;
    }

    if (action.category === "move" && action.damage === 0) {
      actor.state = "move";
      actor.stateFrames = 16;
      actor.totalStateFrames = 16;
      return;
    }

    // Attack / Combo / Special
    const totalF = (action.startup_frames || 6) + (action.recovery_frames || 12) + 6;
    actor.state = "attack";
    actor.stateFrames = totalF;
    actor.totalStateFrames = totalF;

    if (action.category === "special" || action.category === "combo") {
      const col = action.category === "special" ? "#d8b4fe" : actor.palette.primary;
      spawnFloatText(actor.x, actor.y - 122, `${action.kof_notation} ${action.name_zh}!`, col);
    }
  }

  // Trigger GBS Sample from Python Backend
  async function triggerGBSSample(fighterKey, forceInspectBanner = false) {
    if (app.pendingSample[fighterKey]) return;
    const actor = fighterKey === "p1" ? p1 : p2;
    const opp = fighterKey === "p1" ? p2 : p1;

    app.pendingSample[fighterKey] = true;
    try {
      const distance = Math.abs(p1.x - p2.x);
      const useAdaptive = fighterKey === "p2" && app.adaptiveAi;
      const payload = {
        fighter: fighterKey,
        adaptive: useAdaptive,
        context: {
          distance,
          opponent_attacking: opp.state === "attack",
          opponent_jumping: opp.y < GROUND_Y - 25,
          own_energy: actor.energy,
          own_hp: actor.hp,
        },
      };
      const data = await apiPost("/api/sample", payload);
      if (!data || !data.shot) return;

      app.bench[fighterKey] = data.analytics;
      app.latestShot[fighterKey] = data.shot;
      app.pulseAnim[fighterKey] = {
        t: 0.0,
        clicks: data.shot.clicks,
      };

      // Log history
      app.shotLog.unshift({
        who: fighterKey.toUpperCase(),
        bits:
          data.shot.clicks.slice(0, 4).join("") +
          "|" +
          data.shot.clicks.slice(4, 8).join(""),
        move: `${data.shot.kof_notation} ${data.shot.name_zh}`,
        prob: (data.shot.sample_prob * 100).toFixed(1) + "%",
      });
      if (app.shotLog.length > 14) app.shotLog.pop();

      if (app.inspectTarget === fighterKey || forceInspectBanner) {
        updateTelemetryUI(fighterKey, data.tactic_label);
        renderProbabilityPanel(fighterKey);
        if (useAdaptive) {
          syncSlidersToConfig(data.analytics.config);
        }
      }

      executeFighterAction(actor, opp, data.shot, true);
    } catch (err) {
      console.error("GBS sample error:", err);
    } finally {
      app.pendingSample[fighterKey] = false;
    }
  }

  // Combat Hit Detection & Projectile Spawning
  function processActiveAttack(attacker, defender) {
    const move = attacker.currentMove;
    if (!move || attacker.moveHitApplied) return;

    const elapsed = attacker.totalStateFrames - attacker.stateFrames;
    const startup = move.startup_frames || 6;
    if (elapsed < startup) return;

    attacker.moveHitApplied = true;

    // Projectile Special Moves
    if (move.hit_level === "projectile") {
      const isDive = move.action_id === "aerial_photon_dive";
      match.projectiles.push({
        owner: attacker.id,
        x: attacker.x + attacker.facing * 48,
        y: attacker.y - (attacker.stance === "jump" ? 65 : 68),
        vx: attacker.facing * (move.action_id === "ex_special_burst" ? 11.5 : 9.2),
        vy: isDive ? 4.6 : 0,
        radius: move.action_id === "ex_special_burst" ? 24 : 18,
        damage: move.damage,
        color: attacker.palette.primary,
        glow: attacker.palette.secondary,
        name: move.name_zh,
        life: 85,
      });
      spawnParticles(attacker.x + attacker.facing * 42, attacker.y - 68, attacker.palette.primary, 12);
      return;
    }

    // Full-screen Gaussian Beam Super!
    if (move.hit_level === "beam") {
      match.beamFlashFrames = 18;
      match.shakeFrames = 12;
      const inFront = (defender.x - attacker.x) * attacker.facing > -10;
      const dist = Math.abs(defender.x - attacker.x);
      if (inFront && dist <= move.range_px) {
        applyHitToDefender(attacker, defender, move, true);
      }
      return;
    }

    // Melee Range & Facing Check
    if (move.damage <= 0) return;
    const dx = (defender.x - attacker.x) * attacker.facing;
    const dy = Math.abs(defender.y - attacker.y);
    if (dx < -18 || dx > move.range_px) return;

    // Vertical evasion rules (KOF authentic!)
    // 1. Crouching dodges high jabs
    if (move.hit_level === "high" && defender.stance === "crouch" && defender.y >= GROUND_Y - 4 && move.action_id !== "uppercut_punch") {
      spawnFloatText(defender.x, defender.y - 88, "潜身闪避!", "#fbbf24");
      return;
    }
    // 2. Jumping dodges low sweeps
    if (move.hit_level === "low" && defender.y < GROUND_Y - 32) {
      spawnFloatText(defender.x, defender.y - 100, "腾空跃过!", "#fbbf24");
      return;
    }
    // 3. Too high vertical separation for grounded mid strike
    if (dy > 96 && move.action_id !== "uppercut_punch") {
      return;
    }

    applyHitToDefender(attacker, defender, move, false);
  }

  function applyHitToDefender(attacker, defender, move, isBeamOrProj) {
    // Check Guard Cancel Counter (hyper-armor parry!)
    if (
      defender.state === "attack" &&
      defender.currentMove &&
      defender.currentMove.action_id === "guard_cancel_counter"
    ) {
      spawnFloatText(defender.x, defender.y - 118, "刚体当身化解!", "#25f4ee");
      spawnParticles(defender.x, defender.y - 65, "#25f4ee", 14);
      defender.energy = Math.min(100, defender.energy + 10);
      return;
    }

    // Check Active Guarding (or holding back in human mode!)
    const humanHoldingBack =
      defender.id === "p1" &&
      app.mode === "human_vs_gbs" &&
      defender.state !== "attack" &&
      defender.state !== "overload" &&
      defender.state !== "hitstun" &&
      getHumanDirection().relForward < 0;

    const isGuarding = defender.state === "guard" || humanHoldingBack;

    if (isGuarding) {
      const defCrouch = defender.stance === "crouch";
      const defAir = defender.y < GROUND_Y - 10;
      let guardBroken = false;

      // Overhead hits crouching guard; Low Sweep hits standing guard (unless Perfect Retreat / Photon Aegis)
      if (move.hit_level === "overhead" && defCrouch) {
        guardBroken = true;
        spawnFloatText(defender.x, defender.y - 115, "中段破蹲防!", "#ffb830");
      } else if (
        move.hit_level === "low" &&
        !defCrouch &&
        !defAir &&
        (!defender.currentMove || defender.currentMove.action_id !== "perfect_retreat_guard")
      ) {
        guardBroken = true;
        spawnFloatText(defender.x, defender.y - 115, "下段破站防!", "#ffb830");
      }

      if (!guardBroken) {
        const perfect =
          defender.currentMove &&
          (defender.currentMove.action_id === "perfect_retreat_guard" ||
            defender.currentMove.action_id === "aerial_guard");
        const chip = perfect ? 0 : Math.max(1, Math.round(move.damage * 0.15));
        defender.hp = Math.max(1, defender.hp - chip);
        defender.energy = Math.min(100, defender.energy + 6);
        defender.vx = -defender.facing * 4.5;
        defender.guardFlash = 14;
        match.hitstopFrames = 3;
        spawnFloatText(
          defender.x,
          defender.y - 105,
          perfect ? "完美零伤格挡!" : `光子护盾 -${chip}`,
          "#2ee59d"
        );
        spawnParticles(defender.x - defender.facing * 18, defender.y - 62, "#2ee59d", 10);
        return;
      }
    }

    // Clean Hit! Check Counter / Overload bonus
    let dmg = move.damage;
    let tag = "";
    if (defender.state === "overload") {
      dmg = Math.round(dmg * 1.28);
      tag = "过载暴击! ";
    } else if (move.action_id === "uppercut_punch" && defender.y < GROUND_Y - 18) {
      dmg = Math.round(dmg * 1.3);
      tag = "对空COUNTER! ";
    } else if (defender.state === "attack") {
      dmg = Math.round(dmg * 1.12);
      tag = "COUNTER! ";
    }

    defender.hp = Math.max(0, defender.hp - dmg);
    defender.energy = Math.min(100, defender.energy + 5);
    attacker.energy = Math.min(100, attacker.energy + 4);

    attacker.comboCount += 1;
    attacker.comboTimer = 75;

    defender.state = defender.hp <= 0 ? "ko" : "hitstun";
    defender.stateFrames = move.hit_level === "low" || dmg >= 18 ? 22 : 15;
    defender.totalStateFrames = defender.stateFrames;
    defender.vx = attacker.facing * (dmg >= 16 ? 7.8 : 5.2);
    if (move.action_id === "uppercut_punch" || dmg >= 20) {
      defender.vy = -7.5;
    }

    match.hitstopFrames = dmg >= 16 ? 6 : 4;
    match.shakeFrames = dmg >= 15 ? 9 : 4;

    const hitX = (attacker.x + defender.x) * 0.5;
    const hitY = defender.y - (defender.stance === "crouch" ? 42 : 68);
    spawnParticles(hitX, hitY, attacker.palette.primary, dmg >= 15 ? 20 : 12);
    spawnFloatText(
      defender.x,
      defender.y - 118,
      `${tag}-${dmg}`,
      tag ? "#ffb830" : "#ffffff"
    );

    if (defender.hp <= 0) {
      triggerKO(attacker);
    }
  }

  function triggerKO(winner) {
    match.koBannerTimer = 150;
    if (winner.id === "p1") {
      match.p1Wins += 1;
      match.koText = "K.O.! 玩家 P1 获胜!";
    } else {
      match.p2Wins += 1;
      match.koText = "K.O.! GBS 量子宗师获胜!";
    }
    match.shakeFrames = 16;
  }

  function resetRound(resetScores = false) {
    if (resetScores) {
      match.round = 1;
      match.p1Wins = 0;
      match.p2Wins = 0;
    } else {
      match.round += 1;
    }
    match.timer = 99;
    match.timerAccumMs = 0;
    match.koBannerTimer = 0;
    match.projectiles = [];
    match.particles = [];
    match.floatTexts = [];

    p1 = createFighter(
      "p1",
      app.mode === "gbs_vs_gbs" ? "P1 量子光路武者" : "武者 · 凯 K-ZERO",
      290,
      1,
      p1.palette
    );
    p2 = createFighter("p2", "量子宗师 · 九章 JZ-IV", 830, -1, p2.palette);
  }

  // Visual Effects Spawners
  function spawnParticles(x, y, color, count) {
    for (let i = 0; i < count; i++) {
      const ang = Math.random() * Math.PI * 2;
      const spd = 2 + Math.random() * 6.5;
      match.particles.push({
        x,
        y,
        vx: Math.cos(ang) * spd,
        vy: Math.sin(ang) * spd - 1.2,
        life: 16 + Math.floor(Math.random() * 14),
        maxLife: 30,
        color,
        size: 2.5 + Math.random() * 3.5,
      });
    }
  }

  function spawnFloatText(x, y, text, color) {
    let targetY = y;
    for (const existing of match.floatTexts) {
      if (Math.abs(existing.x - x) < 120 && Math.abs(existing.y - targetY) < 24) {
        targetY = existing.y - 24;
      }
    }
    match.floatTexts.push({
      x,
      y: Math.max(58, targetY),
      text,
      color,
      life: 44,
    });
  }

  // Physics Update Tick (60 FPS)
  function updateFighterPhysics(f, opp, isHumanControlled) {
    f.ribbonPhase += 0.14;
    if (f.trailHp > f.hp) f.trailHp = Math.max(f.hp, f.trailHp - 0.45);
    if (f.comboTimer > 0) {
      f.comboTimer--;
      if (f.comboTimer === 0) f.comboCount = 0;
    }
    if (f.guardFlash > 0) f.guardFlash--;
    if (f.overloadSparks > 0) f.overloadSparks--;

    // Continuous movement when Human P1 is neutral/moving
    if (isHumanControlled && ["idle", "move", "guard"].includes(f.state) && match.koBannerTimer === 0) {
      const { rawX, relForward, stanceY } = getHumanDirection();
      if (stanceY === "jump" && f.y >= GROUND_Y - 2) {
        f.vy = -14.8;
        f.stance = "jump";
        f.state = "move";
      } else if (f.y >= GROUND_Y - 2) {
        f.stance = stanceY;
      }

      if (keys["l"]) {
        f.state = "guard";
        f.vx = 0;
      } else if (f.stance === "crouch" && f.y >= GROUND_Y - 2) {
        f.vx = 0;
        if (f.state === "guard") f.state = "idle";
      } else if (rawX !== 0) {
        f.vx = rawX * (relForward > 0 ? 4.6 : 3.8);
        f.state = "move";
      } else if (f.y >= GROUND_Y - 2) {
        f.vx = 0;
        f.state = "idle";
      }
    }

    // State countdown
    if (f.stateFrames > 0) {
      f.stateFrames--;
      if (f.state === "attack") {
        processActiveAttack(f, opp);
      }
      if (f.stateFrames === 0 && f.state !== "ko") {
        f.state = "idle";
        f.currentMove = null;
        if (f.y >= GROUND_Y - 2) f.stance = "stand";
      }
    }

    // Apply velocities & gravity
    f.x += f.vx;
    f.y += f.vy;

    if (f.y < GROUND_Y) {
      f.vy += GRAVITY;
      f.stance = "jump";
    } else {
      f.y = GROUND_Y;
      f.vy = 0;
      if (f.stance === "jump") f.stance = "stand";
      // Ground friction when not actively holding move
      if (!isHumanControlled || f.state !== "move") {
        f.vx *= 0.76;
        if (Math.abs(f.vx) < 0.15) f.vx = 0;
      }
    }

    // Stage boundaries
    f.x = Math.max(STAGE_LEFT, Math.min(STAGE_RIGHT, f.x));
  }

  function resolveFighterCollisionAndFacing() {
    // Prevent fighters overlapping completely
    const minSep = 54;
    const dx = p2.x - p1.x;
    if (Math.abs(dx) < minSep && Math.abs(p1.y - p2.y) < 65) {
      const push = (minSep - Math.abs(dx)) * 0.5;
      if (dx >= 0) {
        p1.x = Math.max(STAGE_LEFT, p1.x - push);
        p2.x = Math.min(STAGE_RIGHT, p2.x + push);
      } else {
        p1.x = Math.min(STAGE_RIGHT, p1.x + push);
        p2.x = Math.max(STAGE_LEFT, p2.x - push);
      }
    }
    // Auto-face opponent when grounded and not mid-attack
    if (p1.state !== "attack" && p1.y >= GROUND_Y - 2) {
      p1.facing = p2.x >= p1.x ? 1 : -1;
    }
    if (p2.state !== "attack" && p2.y >= GROUND_Y - 2) {
      p2.facing = p1.x <= p2.x ? -1 : 1;
    }
  }

  function updateProjectilesAndFX() {
    for (let i = match.projectiles.length - 1; i >= 0; i--) {
      const pr = match.projectiles[i];
      pr.x += pr.vx;
      pr.y += pr.vy;
      if (pr.y > GROUND_Y - 18) {
        pr.y = GROUND_Y - 18;
        pr.vy = 0;
      }
      pr.life--;

      // Projectile vs Projectile Quantum Interference Cancellation!
      let cancelled = false;
      for (let j = i - 1; j >= 0; j--) {
        const other = match.projectiles[j];
        if (other.owner !== pr.owner && Math.hypot(pr.x - other.x, pr.y - other.y) < pr.radius + other.radius) {
          spawnParticles((pr.x + other.x) * 0.5, (pr.y + other.y) * 0.5, "#ffffff", 18);
          spawnFloatText((pr.x + other.x) * 0.5, pr.y - 24, "波包干涉湮灭!", "#e2e8f0");
          match.projectiles.splice(i, 1);
          match.projectiles.splice(j, 1);
          i--;
          cancelled = true;
          break;
        }
      }
      if (cancelled) continue;

      const target = pr.owner === "p1" ? p2 : p1;
      const attacker = pr.owner === "p1" ? p1 : p2;
      const targetCenterY = target.y - (target.stance === "crouch" ? 36 : 64);

      if (Math.abs(pr.x - target.x) < pr.radius + 26 && Math.abs(pr.y - targetCenterY) < pr.radius + 42) {
        applyHitToDefender(
          attacker,
          target,
          {
            action_id: "vacuum_wave",
            name_zh: pr.name,
            hit_level: "mid",
            damage: pr.damage,
          },
          true
        );
        match.projectiles.splice(i, 1);
        continue;
      }

      if (pr.life <= 0 || pr.x < 0 || pr.x > arenaCanvas.width) {
        match.projectiles.splice(i, 1);
      }
    }

    for (let i = match.particles.length - 1; i >= 0; i--) {
      const pt = match.particles[i];
      pt.x += pt.vx;
      pt.y += pt.vy;
      pt.vy += 0.18;
      pt.life--;
      if (pt.life <= 0) match.particles.splice(i, 1);
    }

    for (let i = match.floatTexts.length - 1; i >= 0; i--) {
      const ft = match.floatTexts[i];
      ft.y -= 0.85;
      ft.life--;
      if (ft.life <= 0) match.floatTexts.splice(i, 1);
    }
  }

  // =========================================================================
  // RENDERING: KOF FIGHTING ARENA CANVAS
  // =========================================================================
  function renderArena(nowMs) {
    const ctx = arenaCtx;
    const W = arenaCanvas.width;
    const H = arenaCanvas.height;

    ctx.save();
    if (match.shakeFrames > 0) {
      const mag = match.shakeFrames * 0.7;
      ctx.translate((Math.random() - 0.5) * mag * 2, (Math.random() - 0.5) * mag * 2);
    }

    // 1. Cyber Quantum Lab Background
    const sky = ctx.createLinearGradient(0, 0, 0, GROUND_Y);
    sky.addColorStop(0, "#050814");
    sky.addColorStop(0.55, "#0b142b");
    sky.addColorStop(1, "#132142");
    ctx.fillStyle = sky;
    ctx.fillRect(0, 0, W, H);

    // Background optical towers & cryogenic SNSPD rings
    ctx.strokeStyle = "rgba(37, 244, 238, 0.09)";
    ctx.lineWidth = 1.5;
    for (let i = 0; i < 5; i++) {
      const cx = 140 + i * 210;
      ctx.beginPath();
      ctx.arc(cx, 210, 56 + (i % 2) * 18, 0, Math.PI * 2);
      ctx.stroke();
    }

    // Perspective Optical Table Floor
    const floorGrad = ctx.createLinearGradient(0, GROUND_Y, 0, H);
    floorGrad.addColorStop(0, "#152548");
    floorGrad.addColorStop(1, "#060a15");
    ctx.fillStyle = floorGrad;
    ctx.fillRect(0, GROUND_Y, W, H - GROUND_Y);

    ctx.strokeStyle = "rgba(37, 244, 238, 0.28)";
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.moveTo(0, GROUND_Y);
    ctx.lineTo(W, GROUND_Y);
    ctx.stroke();

    // Perspective grid lines
    ctx.strokeStyle = "rgba(94, 168, 255, 0.14)";
    ctx.lineWidth = 1;
    for (let gx = -200; gx <= W + 200; gx += 70) {
      ctx.beginPath();
      ctx.moveTo(W * 0.5 + (gx - W * 0.5) * 0.55, GROUND_Y);
      ctx.lineTo(gx, H);
      ctx.stroke();
    }

    // 2. Super Gaussian Beam Laser Effect (when active)
    if (match.beamFlashFrames > 0) {
      [p1, p2].forEach((f) => {
        if (f.state === "attack" && f.currentMove && f.currentMove.hit_level === "beam") {
          const bx = f.x + f.facing * 35;
          const by = f.y - 48;
          const endX = f.facing > 0 ? W : 0;
          ctx.save();
          ctx.strokeStyle = f.palette.primary;
          ctx.shadowColor = f.palette.primary;
          ctx.shadowBlur = 28;
          ctx.lineWidth = 26 * (match.beamFlashFrames / 18);
          ctx.beginPath();
          ctx.moveTo(bx, by);
          ctx.lineTo(endX, by);
          ctx.stroke();

          ctx.strokeStyle = "#ffffff";
          ctx.lineWidth = 10 * (match.beamFlashFrames / 18);
          ctx.beginPath();
          ctx.moveTo(bx, by);
          ctx.lineTo(endX, by);
          ctx.stroke();
          ctx.restore();
        }
      });
    }

    // 3. Draw Fighters
    drawFighter(ctx, p1, nowMs);
    drawFighter(ctx, p2, nowMs);

    // 4. Draw Squeezed-Vacuum Projectiles
    for (const pr of match.projectiles) {
      ctx.save();
      ctx.translate(pr.x, pr.y);
      ctx.rotate(nowMs * 0.012);
      ctx.shadowColor = pr.color;
      ctx.shadowBlur = 18;
      // Squeezed Wigner ellipse projectile!
      ctx.fillStyle = pr.color;
      ctx.beginPath();
      ctx.ellipse(0, 0, pr.radius * 1.45, pr.radius * 0.62, 0, 0, Math.PI * 2);
      ctx.fill();
      ctx.fillStyle = "#ffffff";
      ctx.beginPath();
      ctx.ellipse(0, 0, pr.radius * 0.8, pr.radius * 0.3, 0, 0, Math.PI * 2);
      ctx.fill();
      ctx.restore();
    }

    // 5. Particles & Floating Combat Text
    for (const pt of match.particles) {
      ctx.globalAlpha = Math.max(0, pt.life / pt.maxLife);
      ctx.fillStyle = pt.color;
      ctx.fillRect(pt.x - pt.size * 0.5, pt.y - pt.size * 0.5, pt.size, pt.size);
    }
    ctx.globalAlpha = 1;

    for (const ft of match.floatTexts) {
      ctx.save();
      ctx.globalAlpha = Math.min(1, ft.life / 18);
      ctx.font = "bold 16px 'Segoe UI', 'Microsoft YaHei', sans-serif";
      ctx.textAlign = "center";
      ctx.fillStyle = "#000";
      ctx.fillText(ft.text, ft.x + 1.5, ft.y + 1.5);
      ctx.fillStyle = ft.color;
      ctx.fillText(ft.text, ft.x, ft.y);
      ctx.restore();
    }

    // 6. Arcade KOF HUD (Health Bars, Round Timer, Energy Gauges, Combos)
    drawHUD(ctx, W, H);

    ctx.restore();
  }

  function drawFighter(ctx, f, nowMs) {
    ctx.save();

    // Ground shadow
    const shadowScale = Math.max(0.4, 1 - (GROUND_Y - f.y) / 220);
    ctx.fillStyle = "rgba(0, 0, 0, 0.45)";
    ctx.beginPath();
    ctx.ellipse(f.x, GROUND_Y + 4, 32 * shadowScale, 8 * shadowScale, 0, 0, Math.PI * 2);
    ctx.fill();

    ctx.translate(f.x, f.y);
    ctx.scale(f.facing, 1);

    const isCrouch = f.stance === "crouch" && f.y >= GROUND_Y - 2;
    const isHit = f.state === "hitstun";
    const isOverload = f.state === "overload";
    const isKO = f.state === "ko";
    const moveId = f.currentMove ? f.currentMove.action_id : "";

    // Quantum Aura Ring underneath GBS-driven character
    if (f.id === "p2" || app.mode === "gbs_vs_gbs") {
      ctx.strokeStyle = f.palette.primary;
      ctx.globalAlpha = 0.35 + 0.15 * Math.sin(nowMs * 0.008);
      ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.ellipse(0, 0, 34, 8, 0, 0, Math.PI * 2);
      ctx.stroke();
      ctx.globalAlpha = 1;
    }

    if (isKO) {
      ctx.rotate(-Math.PI * 0.46);
      ctx.translate(0, -18);
    }

    const hipY = isCrouch ? -34 : -54;
    const shoulderY = isCrouch ? -64 : -92;
    const headY = isCrouch ? -80 : -110;
    const leanX = f.state === "attack" ? 10 : (isHit ? -10 : 0);

    ctx.shadowColor = isOverload ? "#ff495c" : f.palette.primary;
    ctx.shadowBlur = isOverload ? 20 : 10;

    // Headband trailing ribbon
    ctx.strokeStyle = f.palette.primary;
    ctx.lineWidth = 4;
    ctx.lineCap = "round";
    ctx.beginPath();
    ctx.moveTo(leanX - 6, headY - 3);
    ctx.quadraticCurveTo(
      leanX - 26,
      headY - 8 + Math.sin(f.ribbonPhase) * 7,
      leanX - 42,
      headY + 4 + Math.cos(f.ribbonPhase) * 8
    );
    ctx.stroke();

    // Legs
    ctx.strokeStyle = f.palette.cloth;
    ctx.lineWidth = 9;
    ctx.beginPath();
    // Back leg
    ctx.moveTo(leanX - 4, hipY);
    ctx.lineTo(-18, isCrouch ? -14 : -24);
    ctx.lineTo(-22, 0);
    ctx.stroke();

    // Front leg (extends during kick moves!)
    const isKicking =
      f.state === "attack" &&
      ["mid_kick", "fadeaway_kick", "flying_kick", "low_sweep", "ex_combo_rush"].includes(moveId);
    ctx.strokeStyle = isKicking ? f.palette.primary : f.palette.cloth;
    ctx.beginPath();
    ctx.moveTo(leanX + 4, hipY);
    if (isKicking) {
      const kickY = moveId === "low_sweep" ? -8 : hipY - 8;
      const kickX = moveId === "low_sweep" ? 64 : 68;
      ctx.lineTo(30, kickY);
      ctx.lineTo(kickX, kickY);
    } else {
      ctx.lineTo(18, isCrouch ? -14 : -24);
      ctx.lineTo(20, 0);
    }
    ctx.stroke();

    // Kick arc slash trail
    if (isKicking) {
      ctx.strokeStyle = f.palette.primary;
      ctx.lineWidth = 4;
      ctx.beginPath();
      ctx.arc(leanX + 16, hipY, 56, -0.45, 0.45);
      ctx.stroke();
    }

    // Torso
    ctx.strokeStyle = isHit ? "#ffffff" : f.palette.secondary;
    ctx.lineWidth = 15;
    ctx.beginPath();
    ctx.moveTo(leanX * 0.4, hipY);
    ctx.lineTo(leanX, shoulderY);
    ctx.stroke();

    // Chest Quantum Core Emblem
    ctx.fillStyle = f.palette.primary;
    ctx.beginPath();
    ctx.arc(leanX * 0.8 + 3, (hipY + shoulderY) * 0.5, 4.5, 0, Math.PI * 2);
    ctx.fill();

    // Head
    ctx.fillStyle = isHit ? "#ffd6df" : "#f8fafc";
    ctx.beginPath();
    ctx.arc(leanX + 2, headY, 12, 0, Math.PI * 2);
    ctx.fill();
    // Visor
    ctx.fillStyle = f.palette.primary;
    ctx.fillRect(leanX + 3, headY - 4, 10, 4);

    // Arms (extends during punches / specials)
    const isPunching =
      f.state === "attack" &&
      [
        "jab_punch",
        "rush_punch",
        "uppercut_punch",
        "jump_overhead_punch",
        "forward_attack",
        "ex_combo_rush",
        "phantom_dash_slash",
        "energy_palm_fallback",
      ].includes(moveId);

    ctx.strokeStyle = isPunching ? f.palette.primary : f.palette.cloth;
    ctx.lineWidth = 8;
    ctx.beginPath();
    ctx.moveTo(leanX, shoulderY + 4);
    if (isPunching) {
      if (moveId === "uppercut_punch") {
        ctx.lineTo(leanX + 24, shoulderY - 12);
        ctx.lineTo(leanX + 32, shoulderY - 48);
      } else {
        ctx.lineTo(leanX + 30, shoulderY + 2);
        ctx.lineTo(leanX + 64, shoulderY + 1);
      }
    } else {
      ctx.lineTo(leanX + 18, shoulderY + 16);
      ctx.lineTo(leanX + 26, shoulderY + 4);
    }
    ctx.stroke();

    // Glowing Fist spark on punch
    if (isPunching) {
      const fx = moveId === "uppercut_punch" ? leanX + 32 : leanX + 66;
      const fy = moveId === "uppercut_punch" ? shoulderY - 48 : shoulderY + 1;
      ctx.fillStyle = "#ffffff";
      ctx.beginPath();
      ctx.arc(fx, fy, 8, 0, Math.PI * 2);
      ctx.fill();
    }

    // Photon Guard Hexagonal Shield
    if (f.state === "guard" || f.guardFlash > 0) {
      ctx.save();
      ctx.strokeStyle = "#2ee59d";
      ctx.fillStyle = "rgba(46, 229, 157, 0.14)";
      ctx.lineWidth = 2.5;
      ctx.beginPath();
      ctx.arc(16, hipY - 12, 46, -Math.PI * 0.45, Math.PI * 0.45);
      ctx.stroke();
      ctx.fill();
      ctx.restore();
    }

    // Quantum Overload Lightning Arcs
    if (isOverload || f.overloadSparks > 0) {
      ctx.strokeStyle = "#ff495c";
      ctx.lineWidth = 2;
      for (let a = 0; a < 4; a++) {
        ctx.beginPath();
        const sy = -20 - a * 24;
        ctx.moveTo(-24, sy);
        ctx.lineTo(-6 + (Math.random() - 0.5) * 16, sy - 10);
        ctx.lineTo(14 + (Math.random() - 0.5) * 16, sy + 6);
        ctx.lineTo(28, sy - 6);
        ctx.stroke();
      }
    }

    ctx.restore();
  }

  function drawHUD(ctx, W, H) {
    // Health Bar Frames
    const barW = 415;
    const barH = 22;
    const topY = 20;

    // P1 Health Bar (drains towards center)
    ctx.fillStyle = "rgba(8, 13, 26, 0.85)";
    ctx.strokeStyle = "rgba(37, 244, 238, 0.5)";
    ctx.lineWidth = 2;
    ctx.fillRect(45, topY, barW, barH);
    ctx.strokeRect(45, topY, barW, barH);

    const p1TrailW = (p1.trailHp / 100) * barW;
    const p1HpW = (p1.hp / 100) * barW;
    ctx.fillStyle = "#ef4444";
    ctx.fillRect(45 + (barW - p1TrailW), topY + 2, p1TrailW, barH - 4);
    const p1Grad = ctx.createLinearGradient(45, 0, 45 + barW, 0);
    p1Grad.addColorStop(0, "#1b76ff");
    p1Grad.addColorStop(1, "#25f4ee");
    ctx.fillStyle = p1Grad;
    ctx.fillRect(45 + (barW - p1HpW), topY + 2, p1HpW, barH - 4);

    // P2 Health Bar (drains towards center)
    const p2X = W - 45 - barW;
    ctx.fillStyle = "rgba(8, 13, 26, 0.85)";
    ctx.strokeStyle = "rgba(255, 59, 141, 0.5)";
    ctx.fillRect(p2X, topY, barW, barH);
    ctx.strokeRect(p2X, topY, barW, barH);

    const p2TrailW = (p2.trailHp / 100) * barW;
    const p2HpW = (p2.hp / 100) * barW;
    ctx.fillStyle = "#ef4444";
    ctx.fillRect(p2X, topY + 2, p2TrailW, barH - 4);
    const p2Grad = ctx.createLinearGradient(p2X, 0, p2X + barW, 0);
    p2Grad.addColorStop(0, "#ff3b8d");
    p2Grad.addColorStop(1, "#a96eff");
    ctx.fillStyle = p2Grad;
    ctx.fillRect(p2X, topY + 2, p2HpW, barH - 4);

    // Fighter Names & Win Stars
    ctx.font = "bold 13px 'Segoe UI', 'Microsoft YaHei', sans-serif";
    ctx.fillStyle = "#e2e8f0";
    ctx.textAlign = "left";
    ctx.fillText(`${p1.name}   ${"★".repeat(match.p1Wins)}`, 46, topY + 39);
    ctx.textAlign = "right";
    ctx.fillText(`${"★".repeat(match.p2Wins)}   ${p2.name}`, W - 46, topY + 39);

    // Center Arcade Timer
    ctx.fillStyle = "#0b1326";
    ctx.strokeStyle = "rgba(255, 184, 48, 0.65)";
    ctx.beginPath();
    ctx.roundRect(W * 0.5 - 38, 12, 76, 44, 8);
    ctx.fill();
    ctx.stroke();

    ctx.font = "900 26px 'Cascadia Mono', Consolas, monospace";
    ctx.fillStyle = match.timer <= 15 ? "#ff495c" : "#ffb830";
    ctx.textAlign = "center";
    ctx.fillText(String(match.timer).padStart(2, "0"), W * 0.5, 43);

    // Bottom MAX Photon Energy Gauges
    const eW = 250;
    const eH = 12;
    const eY = H - 26;

    // P1 Energy
    ctx.fillStyle = "rgba(7, 11, 22, 0.85)";
    ctx.strokeStyle = "rgba(37, 244, 238, 0.45)";
    ctx.lineWidth = 1.5;
    ctx.fillRect(45, eY, eW, eH);
    ctx.strokeRect(45, eY, eW, eH);
    ctx.fillStyle = p1.energy >= 20 ? "#25f4ee" : "#3b82f6";
    ctx.fillRect(46, eY + 1, ((eW - 2) * p1.energy) / 100, eH - 2);
    ctx.font = "bold 11px 'Cascadia Mono', monospace";
    ctx.fillStyle = "#bae6fd";
    ctx.textAlign = "left";
    ctx.fillText(`PHOTON ENERGY ${Math.round(p1.energy)}%`, 46, eY - 5);

    // P2 Energy
    const e2X = W - 45 - eW;
    ctx.fillStyle = "rgba(7, 11, 22, 0.85)";
    ctx.strokeStyle = "rgba(255, 59, 141, 0.45)";
    ctx.fillRect(e2X, eY, eW, eH);
    ctx.strokeRect(e2X, eY, eW, eH);
    ctx.fillStyle = p2.energy >= 20 ? "#ff3b8d" : "#a96eff";
    const p2Fill = ((eW - 2) * p2.energy) / 100;
    ctx.fillRect(e2X + eW - 1 - p2Fill, eY + 1, p2Fill, eH - 2);
    ctx.fillStyle = "#fbcfe8";
    ctx.textAlign = "right";
    ctx.fillText(`GBS PHOTON ENERGY ${Math.round(p2.energy)}%`, W - 46, eY - 5);

    // Combo Counters
    if (p1.comboCount >= 2) {
      ctx.font = "900 22px 'Segoe UI', sans-serif";
      ctx.fillStyle = "#25f4ee";
      ctx.textAlign = "left";
      ctx.fillText(`${p1.comboCount} HIT COMBO!`, 52, 108);
    }
    if (p2.comboCount >= 2) {
      ctx.font = "900 22px 'Segoe UI', sans-serif";
      ctx.fillStyle = "#ff3b8d";
      ctx.textAlign = "right";
      ctx.fillText(`${p2.comboCount} HIT COMBO!`, W - 52, 108);
    }

    // KO / Round Banner
    if (match.koBannerTimer > 0) {
      ctx.fillStyle = "rgba(5, 8, 18, 0.65)";
      ctx.fillRect(0, H * 0.5 - 48, W, 96);
      ctx.font = "900 36px 'Segoe UI', 'Microsoft YaHei', sans-serif";
      ctx.fillStyle = "#ffb830";
      ctx.textAlign = "center";
      ctx.fillText(match.koText, W * 0.5, H * 0.5 + 12);
    } else if (app.paused) {
      ctx.fillStyle = "rgba(5, 8, 18, 0.55)";
      ctx.fillRect(0, H * 0.5 - 36, W, 72);
      ctx.font = "bold 26px 'Segoe UI', 'Microsoft YaHei', sans-serif";
      ctx.fillStyle = "#25f4ee";
      ctx.textAlign = "center";
      ctx.fillText("已暂停 · 可调节右侧量子光路或点击【单次脉冲触发】实验", W * 0.5, H * 0.5 + 9);
    }
  }

  // =========================================================================
  // RENDERING: LIVE 4-MODE GBS + FOUR 1-TO-2 SPLIT DETECTORS SCHEMATIC
  // =========================================================================
  function renderOpticsSchematic(nowMs) {
    const ctx = opticsCtx;
    const W = opticsCanvas.width;
    const H = opticsCanvas.height;
    const target = app.inspectTarget;
    const stats = app.bench[target];

    ctx.fillStyle = "#060a14";
    ctx.fillRect(0, 0, W, H);

    if (!stats) return;

    const cfg = stats.config;
    const clickProbs = stats.detector_click_probs;
    const bunching = stats.port_bunching;
    const anim = app.pulseAnim[target];
    const latestClicks = anim.clicks || [0, 0, 0, 0, 0, 0, 0, 0];

    const wireY = [52, 120, 188, 256];
    const srcX = 115;
    const meshStartX = 225;
    const layerX = [255, 365, 475, 585];
    const splitX = 720;
    const detX = 875;

    // Column Section Headers
    ctx.font = "bold 11.5px 'Segoe UI', 'Microsoft YaHei', sans-serif";
    ctx.fillStyle = "#7c91ba";
    ctx.textAlign = "center";
    ctx.fillText("① 连续变量压缩真空源 S(r,φ)|0⟩", srcX, 20);
    ctx.fillText("② 四模分束器干涉网络 U(4) (Clements Mesh)", 420, 20);
    ctx.fillText("③ 四个 50:50 一分为二分束器", splitX, 20);
    ctx.fillText("④ 八路单光子阈值探测器 → 角色动作", 980, 20);

    // 1. Draw Main 4 Optical Waveguides
    for (let m = 0; m < 4; m++) {
      ctx.strokeStyle = "rgba(94, 168, 255, 0.32)";
      ctx.lineWidth = 2.2;
      ctx.beginPath();
      ctx.moveTo(srcX + 46, wireY[m]);
      ctx.lineTo(splitX, wireY[m]);
      ctx.stroke();
    }

    // 2. Draw 6 Clements Beam Splitters across 4 layers
    const bsSpecs = [
      { idx: 0, a: 0, b: 1, x: layerX[0], name: "BS₁" },
      { idx: 1, a: 2, b: 3, x: layerX[0], name: "BS₂" },
      { idx: 2, a: 1, b: 2, x: layerX[1], name: "BS₃" },
      { idx: 3, a: 0, b: 1, x: layerX[2], name: "BS₄" },
      { idx: 4, a: 2, b: 3, x: layerX[2], name: "BS₅" },
      { idx: 5, a: 1, b: 2, x: layerX[3], name: "BS₆" },
    ];

    for (const bs of bsSpecs) {
      const ya = wireY[bs.a];
      const yb = wireY[bs.b];
      const ym = (ya + yb) * 0.5;
      const th = cfg.bs_theta[bs.idx];
      const refl = Math.sin(th) ** 2;

      // Diagonal waveguide coupler lines
      ctx.strokeStyle = `rgba(37, 244, 238, ${0.22 + refl * 0.65})`;
      ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.moveTo(bs.x - 28, ya);
      ctx.lineTo(bs.x, ym);
      ctx.lineTo(bs.x + 28, ya);
      ctx.moveTo(bs.x - 28, yb);
      ctx.lineTo(bs.x, ym);
      ctx.lineTo(bs.x + 28, yb);
      ctx.stroke();

      // BS Cube Icon
      ctx.fillStyle = "#0f1a33";
      ctx.strokeStyle = refl > 0.05 ? "#25f4ee" : "#3a4d78";
      ctx.lineWidth = 1.6;
      ctx.fillRect(bs.x - 16, ym - 12, 32, 24);
      ctx.strokeRect(bs.x - 16, ym - 12, 32, 24);

      ctx.beginPath();
      ctx.moveTo(bs.x - 16, ym + 12);
      ctx.lineTo(bs.x + 16, ym - 12);
      ctx.stroke();

      ctx.font = "bold 10px 'Cascadia Mono', monospace";
      ctx.fillStyle = "#cbd5e1";
      ctx.textAlign = "center";
      ctx.fillText(`${bs.name} ${Math.round(refl * 100)}%`, bs.x, ym + 25);
    }

    // 3. Draw 4 Squeezed Vacuum Input Sources (with live Wigner Phase-Space Ellipses!)
    for (let m = 0; m < 4; m++) {
      const y = wireY[m];
      const r = cfg.squeezing_r[m];
      const phi = cfg.squeezing_phi[m];

      ctx.fillStyle = "#0d162c";
      ctx.strokeStyle = r > 0.85 ? "#ffb830" : "#25f4ee";
      ctx.lineWidth = 1.6;
      ctx.beginPath();
      ctx.roundRect(18, y - 22, 142, 44, 8);
      ctx.fill();
      ctx.stroke();

      // Rotated squeezed ellipse icon
      ctx.save();
      ctx.translate(44, y);
      ctx.rotate(phi * 0.5);
      const major = Math.min(20, 8 * Math.exp(r * 0.72));
      const minor = Math.max(2.6, 8 * Math.exp(-r * 0.72));
      ctx.fillStyle = "rgba(37, 244, 238, 0.28)";
      ctx.strokeStyle = "#25f4ee";
      ctx.lineWidth = 1.4;
      ctx.beginPath();
      ctx.ellipse(0, 0, major, minor, 0, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();
      ctx.restore();

      ctx.textAlign = "left";
      ctx.font = "bold 11.5px 'Cascadia Mono', monospace";
      ctx.fillStyle = "#e2e8f0";
      ctx.fillText(`模${m + 1}: r=${r.toFixed(2)}`, 70, y - 4);
      ctx.font = "10.5px 'Cascadia Mono', monospace";
      ctx.fillStyle = "#8e9ec2";
      ctx.fillText(`⟨n⟩=${(Math.sinh(r) ** 2).toFixed(2)}`, 70, y + 13);
    }

    // 4. Draw Four 1-to-2 Splitters (50:50 BS) & 8 Single-Photon Detectors
    const portLabels = [
      ["D1-1 前进攻击", "D1-2 出拳"],
      ["D2-1 后退防守", "D2-2 出腿"],
      ["D3-1 上跳", "D3-2 防守"],
      ["D4-1 下蹲", "D4-2 角色特殊技能"],
    ];

    for (let k = 0; k < 4; k++) {
      const y = wireY[k];
      const yTop = y - 16;
      const yBot = y + 16;
      const click1 = latestClicks[k] === 1;
      const click2 = latestClicks[k + 4] === 1;
      const bothClicked = click1 && click2 && anim.t < 0.95;

      // 1-to-2 Split branching lines
      ctx.strokeStyle = click1 ? "#25f4ee" : "rgba(94, 168, 255, 0.35)";
      ctx.lineWidth = click1 ? 2.6 : 1.6;
      ctx.beginPath();
      ctx.moveTo(splitX, y);
      ctx.lineTo(splitX + 45, yTop);
      ctx.lineTo(detX, yTop);
      ctx.stroke();

      ctx.strokeStyle = click2 ? "#ff3b8d" : "rgba(94, 168, 255, 0.35)";
      ctx.lineWidth = click2 ? 2.6 : 1.6;
      ctx.beginPath();
      ctx.moveTo(splitX, y);
      ctx.lineTo(splitX + 45, yBot);
      ctx.lineTo(detX, yBot);
      ctx.stroke();

      // 50:50 Splitter Node
      ctx.fillStyle = bothClicked ? "#ffb830" : "#13203d";
      ctx.strokeStyle = bothClicked ? "#ffffff" : "#5ea8ff";
      ctx.lineWidth = 1.6;
      ctx.beginPath();
      ctx.arc(splitX, y, 11, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();

      ctx.font = "bold 9px 'Cascadia Mono', monospace";
      ctx.fillStyle = bothClicked ? "#000" : "#dce7ff";
      ctx.textAlign = "center";
      ctx.fillText("1:2", splitX, y + 3);

      // Port Photon Bunching Badge
      const bInfo = bunching[k];
      ctx.font = "10px 'Cascadia Mono', monospace";
      ctx.fillStyle = bothClicked ? "#ffb830" : "#8e9ec2";
      ctx.textAlign = "left";
      ctx.fillText(
        `端${k + 1} 双响:${(bInfo.coincidence_prob * 100).toFixed(1)}% (g²=${bInfo.bunching_ratio.toFixed(1)})`,
        splitX + 48,
        y + 3
      );

      // Draw Detector 1 (Movement / Stance) & Detector 2 (Skill / Attack)
      drawDetectorPill(ctx, detX, yTop, portLabels[k][0], clickProbs[k], click1 && anim.t < 0.92, "#25f4ee");
      drawDetectorPill(ctx, detX, yBot, portLabels[k][1], clickProbs[k + 4], click2 && anim.t < 0.92, "#ff3b8d");

      // Golden Coincidence Bracket when BOTH detectors on port k clicked (n >= 2 bunching!)
      if (bothClicked) {
        ctx.strokeStyle = "#ffb830";
        ctx.lineWidth = 2.4;
        ctx.beginPath();
        ctx.moveTo(detX + 224, yTop);
        ctx.lineTo(detX + 234, yTop);
        ctx.lineTo(detX + 234, yBot);
        ctx.lineTo(detX + 224, yBot);
        ctx.stroke();
      }
    }

    // 5. Animated Photon Pulse Wavepackets traveling through the circuit!
    if (anim.t < 1.0) {
      const px = ( srcX + 48 ) + anim.t * (detX - srcX - 48);
      for (let m = 0; m < 4; m++) {
        if (cfg.squeezing_r[m] < 0.05) continue;
        let py = wireY[m];
        ctx.save();
        ctx.fillStyle = target === "p1" ? "#25f4ee" : "#ff3b8d";
        ctx.shadowColor = ctx.fillStyle;
        ctx.shadowBlur = 14;
        if (px < splitX) {
          ctx.beginPath();
          ctx.arc(px, py, 5.5, 0, Math.PI * 2);
          ctx.fill();
        } else {
          if (latestClicks[m]) {
            ctx.beginPath();
            ctx.arc(px, py - 16, 5, 0, Math.PI * 2);
            ctx.fill();
          }
          if (latestClicks[m + 4]) {
            ctx.beginPath();
            ctx.arc(px, py + 16, 5, 0, Math.PI * 2);
            ctx.fill();
          }
        }
        ctx.restore();
      }
      anim.t = Math.min(1.0, anim.t + 0.048);
    }
  }

  function drawDetectorPill(ctx, x, y, label, prob, fired, accentColor) {
    const w = 220;
    const h = 25;
    ctx.save();
    if (fired) {
      ctx.shadowColor = accentColor;
      ctx.shadowBlur = 14;
      ctx.fillStyle = accentColor === "#25f4ee" ? "rgba(37, 244, 238, 0.28)" : "rgba(255, 59, 141, 0.30)";
      ctx.strokeStyle = accentColor;
      ctx.lineWidth = 2;
    } else {
      ctx.fillStyle = "#0c1428";
      ctx.strokeStyle = "rgba(94, 168, 255, 0.25)";
      ctx.lineWidth = 1.2;
    }
    ctx.beginPath();
    ctx.roundRect(x, y - h * 0.5, w, h, 6);
    ctx.fill();
    ctx.stroke();

    // LED indicator dot
    ctx.fillStyle = fired ? "#ffffff" : "#2c3c63";
    ctx.beginPath();
    ctx.arc(x + 12, y, 4.5, 0, Math.PI * 2);
    ctx.fill();

    ctx.font = "bold 11.5px 'Segoe UI', 'Microsoft YaHei', sans-serif";
    ctx.fillStyle = fired ? "#ffffff" : "#cbd5e1";
    ctx.textAlign = "left";
    ctx.fillText(label, x + 23, y + 4);

    ctx.font = "11px 'Cascadia Mono', monospace";
    ctx.fillStyle = fired ? "#ffb830" : "#8e9ec2";
    ctx.textAlign = "right";
    ctx.fillText(`${(prob * 100).toFixed(1)}%`, x + w - 8, y + 4);
    ctx.restore();
  }

  // =========================================================================
  // UI CONTROLS, SLIDERS, PRESETS & TELEMETRY PANELS
  // =========================================================================
  function buildControlsUI() {
    // 1. Presets Grid (with delegated click listener)
    const presetGrid = document.getElementById("presetGrid");
    presetGrid.innerHTML = "";
    Object.values(app.presets).forEach((pr) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "preset-btn";
      btn.dataset.preset = pr.id;
      const [shortTitle, shortSub] = pr.name.split(" · ");
      btn.innerHTML = `<span class="p-title">${shortTitle}</span><span class="p-sub">${shortSub || pr.desc}</span>`;
      btn.title = pr.desc;
      presetGrid.appendChild(btn);
    });
    presetGrid.onclick = (e) => {
      const btn = e.target.closest(".preset-btn");
      if (btn && btn.dataset.preset) {
        applyPreset(app.inspectTarget, btn.dataset.preset);
      }
    };

    // 2. Squeezing r_1..r_4 & phase sliders
    const sqContainer = document.getElementById("squeezingSliders");
    sqContainer.innerHTML = "";
    const portHints = ["端1 前/拳", "端2 退/腿", "端3 跳/防", "端4 蹲/必杀"];
    for (let m = 0; m < 4; m++) {
      const row = document.createElement("div");
      row.className = "slider-row";
      row.innerHTML = `
        <label title="${portHints[m]}">r${m + 1} (${portHints[m].slice(3)})</label>
        <input type="range" min="0" max="1.45" step="0.02" id="slider_r_${m}" />
        <span class="slider-val" id="val_r_${m}">0.60</span>
      `;
      sqContainer.appendChild(row);
      row.querySelector("input").addEventListener("input", onOpticalSliderChange);
    }

    // 3. Clements Beam Splitters theta_1..theta_6 + phase phi_3 + eta
    const bsContainer = document.getElementById("bsSliders");
    bsContainer.innerHTML = "";
    for (let b = 0; b < 6; b++) {
      const [wa, wb] = app.clementsPairs[b];
      const row = document.createElement("div");
      row.className = "slider-row";
      row.innerHTML = `
        <label title="连接模 ${wa + 1} 与模 ${wb + 1}">BS${b + 1}(${wa + 1}-${wb + 1})</label>
        <input type="range" min="0" max="1.5708" step="0.03" id="slider_bs_${b}" />
        <span class="slider-val" id="val_bs_${b}">0.50</span>
      `;
      bsContainer.appendChild(row);
      row.querySelector("input").addEventListener("input", onOpticalSliderChange);
    }

    // Add relative squeezing phase delta_phi & efficiency eta
    const phiRow = document.createElement("div");
    phiRow.className = "slider-row";
    phiRow.innerHTML = `
      <label title="模3相对压缩相位 φ₃ (π可构造双模纠缠)">相位 φ₃</label>
      <input type="range" min="0" max="6.2832" step="0.08" id="slider_phi2" />
      <span class="slider-val" id="val_phi2">3.14</span>
    `;
    bsContainer.appendChild(phiRow);
    phiRow.querySelector("input").addEventListener("input", onOpticalSliderChange);

    const etaRow = document.createElement("div");
    etaRow.className = "slider-row";
    etaRow.innerHTML = `
      <label title="光路总透射与单光子探测效率 η">效率 η</label>
      <input type="range" min="0.25" max="1.00" step="0.02" id="slider_eta" />
      <span class="slider-val" id="val_eta">0.94</span>
    `;
    bsContainer.appendChild(etaRow);
    etaRow.querySelector("input").addEventListener("input", onOpticalSliderChange);

    // 4. Manual 8-Detector Coincidence Tester
    const detGrid = document.getElementById("manualDetectorsGrid");
    detGrid.innerHTML = "";
    app.detectors.forEach((d, idx) => {
      const btn = document.createElement("button");
      btn.className = "det-toggle" + (app.manualTestBits[idx] ? " on" : "");
      btn.innerHTML = `<strong>${d.code}</strong>${d.label}`;
      btn.addEventListener("click", () => {
        app.manualTestBits[idx] = app.manualTestBits[idx] ? 0 : 1;
        btn.classList.toggle("on", Boolean(app.manualTestBits[idx]));
        updateManualDecoderDisplay();
      });
      detGrid.appendChild(btn);
    });
    updateManualDecoderDisplay();
  }

  function updateManualDecoderDisplay() {
    const mask = app.manualTestBits.reduce((acc, b, idx) => acc | ((b ? 1 : 0) << idx), 0);
    const decoded = app.actionTable[mask];
    if (!decoded) return;
    const stats = app.bench[app.inspectTarget];
    const box = document.getElementById("manualDecodedBox");
    const bitsStr =
      app.manualTestBits.slice(0, 4).join("") + " | " + app.manualTestBits.slice(4, 8).join("");
    box.innerHTML = `
      <div style="display:flex;align-items:center;justify-content:space-between;gap:6px;flex-wrap:wrap">
        <span>样本 <code>[${bitsStr}]</code> → <span class="kof-cmd">${decoded.kof_notation}</span> <strong>${decoded.name_zh}</strong>
        ${decoded.damage > 0 ? `<span style="color:#ffb830"> (伤害 ${decoded.damage})</span>` : ""}</span>
        <button type="button" class="btn btn-small" id="fireDecodedTestBtn">▶ 演练此招</button>
      </div>
      <div style="color:#8e9ec2;font-size:11px;margin-top:3px">${decoded.quantum_tag}</div>
    `;
    const fireBtn = document.getElementById("fireDecodedTestBtn");
    if (fireBtn) {
      fireBtn.onclick = () => {
        const actor = app.inspectTarget === "p1" ? p1 : p2;
        const opp = app.inspectTarget === "p1" ? p2 : p1;
        app.pulseAnim[app.inspectTarget] = { t: 0.0, clicks: [...app.manualTestBits] };
        executeFighterAction(actor, opp, decoded, true);
      };
    }
  }

  let sliderDebounce = null;
  function onOpticalSliderChange() {
    const target = app.inspectTarget;
    // If user manually edits P2 optical sliders, disable adaptive override so user's custom optics stay active!
    if (target === "p2" && app.adaptiveAi) {
      app.adaptiveAi = false;
      document.getElementById("adaptiveAiToggle").checked = false;
    }

    const cur = app.bench[target].config;
    const r = [0, 1, 2, 3].map((m) => parseFloat(document.getElementById(`slider_r_${m}`).value));
    const th = [0, 1, 2, 3, 4, 5].map((b) => parseFloat(document.getElementById(`slider_bs_${b}`).value));
    const phi = [...cur.squeezing_phi];
    phi[2] = parseFloat(document.getElementById("slider_phi2").value);
    const eta = parseFloat(document.getElementById("slider_eta").value);

    // Update numeric labels immediately
    r.forEach((v, m) => (document.getElementById(`val_r_${m}`).textContent = v.toFixed(2)));
    th.forEach((v, b) => (document.getElementById(`val_bs_${b}`).textContent = v.toFixed(2)));
    document.getElementById("val_phi2").textContent = phi[2].toFixed(2);
    document.getElementById("val_eta").textContent = eta.toFixed(2);

    app.activePreset[target] = null;
    highlightActivePreset();

    clearTimeout(sliderDebounce);
    sliderDebounce = setTimeout(async () => {
      const res = await apiPost("/api/configure", {
        fighter: target,
        config: {
          squeezing_r: r,
          squeezing_phi: phi,
          bs_theta: th,
          bs_varphi: cur.bs_varphi,
          eta,
        },
      });
      if (res && res.analytics) {
        app.bench[target] = res.analytics;
        renderProbabilityPanel(target);
      }
    }, 45);
  }

  async function applyPreset(target, presetId) {
    if (target === "p2" && presetId !== "balanced_kof" && app.adaptiveAi) {
      app.adaptiveAi = false;
      document.getElementById("adaptiveAiToggle").checked = false;
    }
    const res = await apiPost("/api/configure", {
      fighter: target,
      preset: presetId,
    });
    if (res && res.analytics) {
      app.bench[target] = res.analytics;
      app.activePreset[target] = presetId;
      if (app.inspectTarget === target) {
        syncSlidersToConfig(res.analytics.config);
        renderProbabilityPanel(target);
        highlightActivePreset();
        document.getElementById("liveTacticBanner").textContent =
          `当前光路：${app.presets[presetId].name}`;
      }
    }
  }

  function syncSlidersToConfig(cfg) {
    for (let m = 0; m < 4; m++) {
      const el = document.getElementById(`slider_r_${m}`);
      if (el) {
        el.value = cfg.squeezing_r[m];
        document.getElementById(`val_r_${m}`).textContent = cfg.squeezing_r[m].toFixed(2);
      }
    }
    for (let b = 0; b < 6; b++) {
      const el = document.getElementById(`slider_bs_${b}`);
      if (el) {
        el.value = cfg.bs_theta[b];
        document.getElementById(`val_bs_${b}`).textContent = cfg.bs_theta[b].toFixed(2);
      }
    }
    const phiEl = document.getElementById("slider_phi2");
    if (phiEl) {
      phiEl.value = cfg.squeezing_phi[2];
      document.getElementById("val_phi2").textContent = cfg.squeezing_phi[2].toFixed(2);
    }
    const etaEl = document.getElementById("slider_eta");
    if (etaEl) {
      etaEl.value = cfg.eta;
      document.getElementById("val_eta").textContent = cfg.eta.toFixed(2);
    }
  }

  function highlightActivePreset() {
    const active = app.activePreset[app.inspectTarget];
    document.querySelectorAll(".preset-btn").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.preset === active);
    });
  }

  function renderProbabilityPanel(target) {
    const stats = app.bench[target];
    if (!stats) return;

    document.getElementById("meanPhotonBadge").textContent =
      `⟨N⟩ = ${stats.mean_total_photons.toFixed(2)}`;
    document.getElementById("editingTargetLabel").textContent =
      target === "p1" ? "当前调节: P1 玩家光路" : "当前调节: P2 人机光路";

    const barsEl = document.getElementById("categoryBars");
    const order = ["combo", "attack", "special", "guard", "move", "idle", "overload"];
    barsEl.innerHTML = order
      .map((cat) => {
        const meta = CATEGORY_META[cat];
        const pct = (stats.category_probs[cat] || 0) * 100;
        return `
          <div class="prob-row">
            <span style="color:${meta.color};font-weight:600">${meta.label}</span>
            <div class="prob-track">
              <div class="prob-fill" style="width:${Math.min(100, pct)}%;background:${meta.color}"></div>
            </div>
            <span class="prob-pct">${pct.toFixed(1)}%</span>
          </div>
        `;
      })
      .join("");

    const topEl = document.getElementById("topMovesList");
    topEl.innerHTML = stats.top_moves
      .slice(0, 5)
      .map(
        (m) => `
        <div class="top-move-item">
          <span><code>${m.kof_notation}</code>${m.name_zh}</span>
          <strong style="font-family:var(--font-mono);color:#e2e8f0">${(m.prob * 100).toFixed(1)}%</strong>
        </div>
      `
      )
      .join("");
  }

  function updateTelemetryUI(target, tacticLabel) {
    const shot = app.latestShot[target];
    if (tacticLabel) {
      document.getElementById("liveTacticBanner").textContent = tacticLabel;
    }
    if (!shot) return;

    const g1 = shot.clicks.slice(0, 4).join(" ");
    const g2 = shot.clicks.slice(4, 8).join(" ");
    document.getElementById("latestBitsDisplay").textContent =
      `${target.toUpperCase()} 探测样本: [${g1} | ${g2}]`;
    document.querySelector("#latestMoveDisplay .kof-cmd").textContent = shot.kof_notation;
    document.getElementById("latestMoveName").textContent = shot.name_zh;
    document.getElementById("latestSampleProb").textContent =
      `P = ${(shot.sample_prob * 100).toFixed(2)}%`;
    document.getElementById("latestQuantumTag").textContent = shot.quantum_tag;

    const histEl = document.getElementById("shotHistory");
    histEl.innerHTML = app.shotLog
      .map(
        (item) => `
        <div class="history-row">
          <span class="${item.who === "P1" ? "who-p1" : "who-p2"}">${item.who} [${item.bits}]</span>
          <span>${item.move}</span>
          <span>${item.prob}</span>
        </div>
      `
      )
      .join("");
  }

  // Bind Topbar & Interactive Buttons
  function bindEvents() {
    document.querySelectorAll("#modeSwitch .seg-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.querySelectorAll("#modeSwitch .seg-btn").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        app.mode = btn.dataset.mode;
        document.getElementById("humanControlsBar").style.display =
          app.mode === "human_vs_gbs" ? "flex" : "none";
        if (app.mode === "gbs_vs_gbs") {
          setInspectTarget("p1");
        } else {
          setInspectTarget("p2");
        }
        resetRound(false);
      });
    });

    document.querySelectorAll("#inspectTargetSwitch .seg-btn").forEach((btn) => {
      btn.addEventListener("click", () => setInspectTarget(btn.dataset.target));
    });

    document.getElementById("adaptiveAiToggle").addEventListener("change", (e) => {
      app.adaptiveAi = e.target.checked;
    });

    document.getElementById("sampleIntervalSelect").addEventListener("change", (e) => {
      app.sampleIntervalMs = parseInt(e.target.value, 10);
    });

    document.getElementById("pauseBtn").addEventListener("click", (e) => {
      app.paused = !app.paused;
      e.target.textContent = app.paused ? "▶ 继续对战" : "⏸ 暂停";
    });

    document.getElementById("resetMatchBtn").addEventListener("click", () => {
      resetRound(true);
    });

    document.getElementById("manualPulseBtn").addEventListener("click", () => {
      triggerGBSSample(app.inspectTarget, true);
    });

    document.querySelectorAll(".pad-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        if (app.mode !== "human_vs_gbs" || match.koBannerTimer > 0) return;
        const actId = btn.dataset.act;
        const found = app.actionTable.find((a) => a.action_id === actId);
        if (found) executeFighterAction(p1, p2, found, false);
      });
    });
  }

  function setInspectTarget(target) {
    app.inspectTarget = target;
    document.querySelectorAll("#inspectTargetSwitch .seg-btn").forEach((b) => {
      b.classList.toggle("active", b.dataset.target === target);
    });
    if (app.bench[target]) {
      syncSlidersToConfig(app.bench[target].config);
      renderProbabilityPanel(target);
      highlightActivePreset();
      updateTelemetryUI(target);
    }
  }

  // Main 60 FPS Game Loop
  let lastFrameMs = performance.now();
  function gameLoop(nowMs) {
    const dt = Math.min(50, nowMs - lastFrameMs);
    lastFrameMs = nowMs;

    if (!app.paused) {
      if (match.beamFlashFrames > 0) match.beamFlashFrames--;
      if (match.shakeFrames > 0) match.shakeFrames--;

      if (match.hitstopFrames > 0) {
        match.hitstopFrames--;
      } else if (match.koBannerTimer > 0) {
        match.koBannerTimer--;
        updateProjectilesAndFX();
        if (match.koBannerTimer === 0) {
          resetRound(false);
        }
      } else {
        // Round countdown timer
        match.timerAccumMs += dt;
        if (match.timerAccumMs >= 1000) {
          match.timerAccumMs -= 1000;
          if (match.timer > 0) {
            match.timer--;
            if (match.timer === 0) {
              triggerKO(p1.hp >= p2.hp ? p1 : p2);
            }
          }
        }

        // Trigger Real-time GBS Single-Photon Samples from Python Engine!
        if (nowMs - match.lastSampleTime.p2 >= app.sampleIntervalMs) {
          match.lastSampleTime.p2 = nowMs;
          triggerGBSSample("p2");
        }
        if (
          app.mode === "gbs_vs_gbs" &&
          nowMs - match.lastSampleTime.p1 >= app.sampleIntervalMs
        ) {
          match.lastSampleTime.p1 = nowMs + 90; // slight offset so visual pulses stagger nicely
          triggerGBSSample("p1");
        }

        updateFighterPhysics(p1, p2, app.mode === "human_vs_gbs");
        updateFighterPhysics(p2, p1, false);
        resolveFighterCollisionAndFacing();
        updateProjectilesAndFX();
      }
    }

    renderArena(nowMs);
    renderOpticsSchematic(nowMs);
    requestAnimationFrame(gameLoop);
  }

  // Bootstrap Application
  async function init() {
    const initData = await apiGet("/api/init");
    app.detectors = initData.detectors;
    app.clementsPairs = initData.clements_pairs;
    app.presets = initData.presets;
    app.actionTable = initData.action_table;
    app.bench.p1 = initData.p1.analytics;
    app.bench.p2 = initData.p2.analytics;

    buildControlsUI();
    bindEvents();
    setInspectTarget("p2");

    requestAnimationFrame(gameLoop);
  }

  init();
})();
