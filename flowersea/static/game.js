/* Flowersea v2.0 — KOF/SF Anatomical Fighter Renderer, Holographic Arena & Si3N4 Photonic GBS Visualizer */
(() => {
  "use strict";

  const arenaCanvas = document.getElementById("arenaCanvas");
  const arenaCtx = arenaCanvas.getContext("2d");
  const opticsCanvas = document.getElementById("opticsCanvas");
  const opticsCtx = opticsCanvas.getContext("2d");

  const GROUND_Y = 376;
  const STAGE_LEFT = 72;
  const STAGE_RIGHT = 1048;
  const GRAVITY = 0.82;

  const CATEGORY_META = {
    attack: { label: "基础拳脚", color: "#38bdf8" },
    combo: { label: "聚束/纠缠连招", color: "#00f6ff" },
    special: { label: "特殊必杀技", color: "#b36bff" },
    guard: { label: "光子护盾防守", color: "#1ef2a6" },
    move: { label: "身法位移", color: "#ffbe2e" },
    idle: { label: "真空调息回气", color: "#64748b" },
    overload: { label: "量子过载硬直", color: "#ff3b5c" },
  };

  // Zero-Asset Web Audio Synthesized Arcade & Single-Photon Click SFX
  const sfx = {
    enabled: true,
    ctx: null,
    ensure() {
      if (!this.enabled) return null;
      if (!this.ctx) {
        const AC = window.AudioContext || window.webkitAudioContext;
        if (AC) this.ctx = new AC();
      }
      if (this.ctx && this.ctx.state === "suspended") {
        this.ctx.resume().catch(() => {});
      }
      return this.ctx;
    },
    tone(freqStart, freqEnd, dur, type = "sine", vol = 0.055) {
      const ctx = this.ensure();
      if (!ctx) return;
      const now = ctx.currentTime;
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = type;
      osc.frequency.setValueAtTime(freqStart, now);
      osc.frequency.exponentialRampToValueAtTime(Math.max(20, freqEnd), now + dur);
      gain.gain.setValueAtTime(vol, now);
      gain.gain.exponentialRampToValueAtTime(0.001, now + dur);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start(now);
      osc.stop(now + dur);
    },
    photonClick(count) {
      if (count === 0) return;
      this.tone(760 + count * 110, 1240 + count * 140, 0.042, "sine", 0.022);
    },
    hit(heavy = false) {
      this.tone(heavy ? 195 : 290, 44, heavy ? 0.17 : 0.1, "sawtooth", heavy ? 0.085 : 0.055);
    },
    guard() {
      this.tone(560, 920, 0.09, "triangle", 0.05);
    },
    laser(isBeam = false) {
      this.tone(isBeam ? 980 : 700, isBeam ? 130 : 230, isBeam ? 0.3 : 0.17, "sawtooth", 0.065);
    },
    overload() {
      this.tone(440, 92, 0.23, "square", 0.06);
    },
  };

  // Detect Local Embedded JS Engine (flowersea.html) vs Python HTTP Backend (server.py)
  const LOCAL_ENGINE = window.FlowerseaEngine || null;
  let localP1Device = null;
  let localP2Device = null;
  let localP2Controller = null;

  const app = {
    mode: "human_vs_gbs",
    inspectTarget: "p2",
    adaptiveAi: true,
    sampleIntervalMs: 620,
    paused: false,
    detectors: [],
    clementsPairs: [],
    presets: {},
    actionTable: [],
    activePreset: { p1: "balanced_kof", p2: "balanced_kof" },
    bench: { p1: null, p2: null },
    latestShot: { p1: null, p2: null },
    pulseAnim: {
      p1: { t: 1.0, clicks: [0, 0, 0, 0, 0, 0, 0, 0] },
      p2: { t: 1.0, clicks: [0, 0, 0, 0, 0, 0, 0, 0] },
    },
    manualTestBits: [1, 0, 0, 0, 1, 0, 0, 0],
    shotLog: [],
    pendingSample: { p1: false, p2: false },
  };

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
    superBackdropFrames: 0,
    projectiles: [],
    particles: [],
    shockwaves: [],
    hitSparks: [],
    floatTexts: [],
    lastSampleTime: { p1: 0, p2: 0 },
  };

  // Fighter Profiles (High-Contrast KOF / Street Fighter Iconic Palettes)
  const P1_PROFILE = {
    primary: "#00f6ff",
    secondary: "#1a75ff",
    flame: "#38f9ff",
    skin: "#f3be94",
    skinShade: "#c48458",
    jacket: "#e6f0ff",       // Crisp pearl-white / ice-tinted sleeveless martial Gi top!
    jacketShade: "#9bb3d8",  // Cel-shaded Gi cloth fold shadow
    trim: "#ff2952",         // Iconic crimson headband, lapel accent & gloves
    pants: "#233c70",        // Indigo-steel martial combat trousers (high contrast vs dark stage)
    pantsShade: "#122142",
    pantsRim: "#67e8f9",
    hair: "#121a2e",
    hairTip: "#38bdf8",
    glove: "#e11d48",
    boot: "#172544",
    isBoss: false,
  };

  const P2_PROFILE = {
    primary: "#ff2a85",
    secondary: "#c084fc",
    flame: "#ff47a3",
    skin: "#f0dce9",
    skinShade: "#be9eb5",
    jacket: "#581540",       // High-contrast crimson-violet KOF Boss battle coat!
    jacketShade: "#2d0922",
    trim: "#ffbe2e",         // Royal gold & neon photonic piping
    pants: "#32234d",        // Slate-violet armored trousers
    pantsShade: "#1a102b",
    pantsRim: "#e879f9",
    hair: "#f8fbff",         // Iconic silver-white swept spiky boss hair
    hairTip: "#d8b4fe",
    glove: "#be185d",
    boot: "#241338",
    isBoss: true,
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
      stance: "stand",
      state: "idle",
      stateFrames: 0,
      totalStateFrames: 0,
      currentMove: null,
      moveHitApplied: false,
      comboCount: 0,
      comboTimer: 0,
      guardFlash: 0,
      overloadSparks: 0,
      ribbonPhase: Math.random() * 6.28,
      afterimages: [],
    };
  }

  let p1 = createFighter("p1", "苍炎武神 · 凯 K-ZERO", 285, 1, P1_PROFILE);
  let p2 = createFighter("p2", "九章宗师 · 零式 JZ-IV", 835, -1, P2_PROFILE);

  // Keyboard Controls
  const keys = {};
  window.addEventListener("keydown", (e) => {
    if (["ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight", "Space"].includes(e.code)) {
      e.preventDefault();
    }
    const k = e.key.toLowerCase();
    const firstPress = !keys[k];
    keys[k] = true;
    keys[e.code] = true;
    sfx.ensure();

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
    const rawX = (right ? 1 : 0) - (left ? 1 : 0);
    const relForward = rawX * p1.facing;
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

    const d_punch = key === "j" || keys["j"] ? 1 : 0;
    const d_kick = key === "k" || keys["k"] ? 1 : 0;
    const d_guard = key === "l" || keys["l"] ? 1 : 0;
    const d_special = (key === "u" || key === "i") ? 1 : 0;

    if (!d_punch && !d_kick && !d_guard && !d_special) return;
    const bits = [d_fwd, d_back, d_jump, d_crouch, d_punch, d_kick, d_guard, d_special];
    const mask = bits.reduce((acc, b, idx) => acc | ((b ? 1 : 0) << idx), 0);
    const action = app.actionTable[mask];
    if (action) executeFighterAction(p1, p2, action, false);
  }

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

  // VFX Spawners
  function spawnParticles(x, y, color, count, speedScale = 1.0) {
    for (let i = 0; i < count; i++) {
      const ang = Math.random() * Math.PI * 2;
      const spd = (2.2 + Math.random() * 6.8) * speedScale;
      match.particles.push({
        x,
        y,
        vx: Math.cos(ang) * spd,
        vy: Math.sin(ang) * spd - 1.4,
        life: 16 + Math.floor(Math.random() * 14),
        maxLife: 30,
        color,
        size: 2.4 + Math.random() * 3.8,
      });
    }
  }

  function spawnDust(x, dir) {
    for (let i = 0; i < 7; i++) {
      match.particles.push({
        x: x + (Math.random() - 0.5) * 18,
        y: GROUND_Y - 2,
        vx: -dir * (1.5 + Math.random() * 3.4),
        vy: -0.6 - Math.random() * 1.8,
        life: 14 + Math.floor(Math.random() * 10),
        maxLife: 24,
        color: "rgba(148, 195, 255, 0.55)",
        size: 4 + Math.random() * 5,
      });
    }
  }

  function spawnHitSpark(x, y, color, heavy = false) {
    match.hitSparks.push({
      x,
      y,
      color,
      heavy,
      angle: Math.random() * Math.PI,
      life: heavy ? 14 : 10,
      maxLife: heavy ? 14 : 10,
    });
    match.shockwaves.push({
      x,
      y,
      r: 8,
      maxR: heavy ? 86 : 52,
      color,
      life: heavy ? 15 : 11,
      maxLife: heavy ? 15 : 11,
    });
  }

  function spawnFloatText(x, y, text, color) {
    // Deduplicate repeated status texts (e.g. "真空回气 +7") near the same fighter
    for (const existing of match.floatTexts) {
      if (existing.text === text && Math.abs(existing.x - x) < 130) {
        existing.x = x;
        existing.life = Math.max(existing.life, 36);
        return;
      }
    }
    let targetY = y;
    for (const existing of match.floatTexts) {
      if (Math.abs(existing.x - x) < 130 && Math.abs(existing.y - targetY) < 24) {
        targetY = existing.y - 24;
      }
    }
    match.floatTexts.push({
      x,
      y: Math.max(68, targetY),
      text,
      color,
      life: 40,
    });
  }

  // Execute Decoded KOF Action
  function executeFighterAction(actor, opponent, rawAction, fromQuantumSample = true) {
    if (actor.hp <= 0 || match.koBannerTimer > 0) return;
    if (["hitstun", "overload", "ko"].includes(actor.state) && actor.stateFrames > 0) return;
    if (actor.state === "attack" && actor.stateFrames > 3) return;

    let action = { ...rawAction };
    if (action.energy_cost > 0 && actor.energy < action.energy_cost) {
      action = {
        ...action,
        action_id: "energy_palm_fallback",
        name_zh: "聚能脉冲掌 (蓄能)",
        kof_notation: "5D*",
        hit_level: "mid",
        damage: 8,
        range_px: 108,
        startup_frames: 6,
        recovery_frames: 11,
        energy_cost: 0,
        energy_gain: 15,
      };
    }

    actor.energy = Math.max(0, Math.min(100, actor.energy - action.energy_cost + action.energy_gain));
    actor.currentMove = action;
    actor.moveHitApplied = false;

    if (action.category === "overload") {
      actor.state = "overload";
      actor.stateFrames = 38;
      actor.totalStateFrames = 38;
      actor.overloadSparks = 38;
      actor.vx = 0;
      sfx.overload();
      spawnFloatText(actor.x, actor.y - 142, "⚡量子过载破绽!", "#ff3b5c");
      spawnParticles(actor.x, actor.y - 72, "#ff3b5c", 18);
      return;
    }

    if (action.category === "idle") {
      actor.state = "idle";
      actor.stateFrames = 14;
      actor.totalStateFrames = 14;
      actor.stance = "stand";
      if (fromQuantumSample) {
        spawnFloatText(actor.x, actor.y - 134, `真空回气 +${action.energy_gain}`, "#7dd3fc");
        spawnParticles(actor.x, actor.y - 60, "#00f6ff", 7, 0.7);
      }
      return;
    }

    if (action.stance_y === "jump" && actor.y >= GROUND_Y - 2) {
      actor.vy = -15.2;
      actor.stance = "jump";
      spawnDust(actor.x, actor.facing);
    } else if (action.stance_y === "crouch" && actor.y >= GROUND_Y - 2) {
      actor.stance = "crouch";
    } else if (actor.y >= GROUND_Y - 2) {
      actor.stance = "stand";
    }

    if (action.move_x !== 0) {
      actor.vx = action.move_x * actor.facing * 4.5;
      if (Math.abs(action.move_x) >= 2 && actor.y >= GROUND_Y - 2) {
        spawnDust(actor.x, Math.sign(actor.vx));
      }
    } else if (actor.y >= GROUND_Y - 2) {
      actor.vx = 0;
    }

    if (action.category === "guard") {
      actor.state = "guard";
      actor.stateFrames = 22;
      actor.totalStateFrames = 22;
      actor.guardFlash = 22;
      if (fromQuantumSample) spawnFloatText(actor.x, actor.y - 132, action.name_zh, "#1ef2a6");
      return;
    }

    if (action.category === "move" && action.damage === 0) {
      actor.state = "move";
      actor.stateFrames = 16;
      actor.totalStateFrames = 16;
      return;
    }

    const totalF = (action.startup_frames || 6) + (action.recovery_frames || 12) + 6;
    actor.state = "attack";
    actor.stateFrames = totalF;
    actor.totalStateFrames = totalF;

    if (action.hit_level === "beam") {
      match.superBackdropFrames = 24;
    }

    if (action.category === "special" || action.category === "combo") {
      const col = action.category === "special" ? "#e9d5ff" : actor.palette.primary;
      spawnFloatText(actor.x, actor.y - 142, `${action.kof_notation} ${action.name_zh}!`, col);
    }
  }

  // Trigger GBS Sample (Supports Both Zero-Latency Embedded Engine & Python Backend)
  async function triggerGBSSample(fighterKey, forceInspectBanner = false) {
    if (app.pendingSample[fighterKey]) return;
    const actor = fighterKey === "p1" ? p1 : p2;
    const opp = fighterKey === "p1" ? p2 : p1;
    const distance = Math.abs(p1.x - p2.x);
    const useAdaptive = fighterKey === "p2" && app.adaptiveAi;

    app.pendingSample[fighterKey] = true;
    try {
      let data;
      if (LOCAL_ENGINE) {
        if (useAdaptive) {
          data = localP2Controller.adaptAndSample({
            adaptive: true,
            distance,
            opponent_attacking: opp.state === "attack",
            opponent_jumping: opp.y < GROUND_Y - 25,
            own_energy: actor.energy,
            own_hp: actor.hp,
          });
        } else {
          const dev = fighterKey === "p1" ? localP1Device : localP2Device;
          data = {
            shot: dev.sampleAction(),
            tactic: "manual_circuit",
            tactic_label: "自定义量子光路采样",
            analytics: dev.cachedAnalytics,
          };
        }
      } else {
        data = await apiPost("/api/sample", {
          fighter: fighterKey,
          adaptive: useAdaptive,
          context: {
            distance,
            opponent_attacking: opp.state === "attack",
            opponent_jumping: opp.y < GROUND_Y - 25,
            own_energy: actor.energy,
            own_hp: actor.hp,
          },
        });
      }

      if (!data || !data.shot) return;
      app.bench[fighterKey] = data.analytics;
      app.latestShot[fighterKey] = data.shot;
      app.pulseAnim[fighterKey] = { t: 0.0, clicks: data.shot.clicks };
      sfx.photonClick(data.shot.total_clicks);

      app.shotLog.unshift({
        who: fighterKey.toUpperCase(),
        bits: data.shot.clicks.slice(0, 4).join("") + "|" + data.shot.clicks.slice(4, 8).join(""),
        move: `${data.shot.kof_notation} ${data.shot.name_zh}`,
        prob: (data.shot.sample_prob * 100).toFixed(1) + "%",
      });
      if (app.shotLog.length > 14) app.shotLog.pop();

      if (app.inspectTarget === fighterKey || forceInspectBanner) {
        updateTelemetryUI(fighterKey, data.tactic_label);
        renderProbabilityPanel(fighterKey);
        if (useAdaptive) syncSlidersToConfig(data.analytics.config);
      }

      executeFighterAction(actor, opp, data.shot, true);
    } catch (err) {
      console.error("GBS sample error:", err);
    } finally {
      app.pendingSample[fighterKey] = false;
    }
  }

  // Hit & Guard Resolution
  function processActiveAttack(attacker, defender) {
    const move = attacker.currentMove;
    if (!move || attacker.moveHitApplied) return;
    const elapsed = attacker.totalStateFrames - attacker.stateFrames;
    if (elapsed < (move.startup_frames || 6)) return;

    attacker.moveHitApplied = true;

    if (move.action_id === "uppercut_punch" && attacker.y >= GROUND_Y - 10) {
      attacker.vy = -10.5;
      attacker.vx = attacker.facing * 3.2;
    }

    if (move.hit_level === "projectile") {
      const isDive = move.action_id === "aerial_photon_dive";
      sfx.laser(false);
      match.projectiles.push({
        owner: attacker.id,
        x: attacker.x + attacker.facing * 56,
        y: attacker.y - (attacker.stance === "jump" ? 74 : 78),
        vx: attacker.facing * (move.action_id === "ex_special_burst" ? 11.8 : 9.4),
        vy: isDive ? 4.8 : 0,
        radius: move.action_id === "ex_special_burst" ? 25 : 19,
        damage: move.damage,
        color: attacker.palette.primary,
        secondary: attacker.palette.secondary,
        name: move.name_zh,
        trail: [],
        life: 88,
      });
      spawnHitSpark(attacker.x + attacker.facing * 52, attacker.y - 78, attacker.palette.primary, false);
      return;
    }

    if (move.hit_level === "beam") {
      sfx.laser(true);
      match.beamFlashFrames = 20;
      match.shakeFrames = 14;
      const inFront = (defender.x - attacker.x) * attacker.facing > -10;
      if (inFront && Math.abs(defender.x - attacker.x) <= move.range_px) {
        applyHitToDefender(attacker, defender, move);
      }
      return;
    }

    if (move.damage <= 0) return;
    const dx = (defender.x - attacker.x) * attacker.facing;
    const dy = Math.abs(defender.y - attacker.y);
    if (dx < -20 || dx > move.range_px + 8) return;

    if (
      move.hit_level === "high" &&
      defender.stance === "crouch" &&
      defender.y >= GROUND_Y - 4 &&
      move.action_id !== "uppercut_punch"
    ) {
      spawnFloatText(defender.x, defender.y - 96, "潜身闪避!", "#ffbe2e");
      return;
    }
    if (move.hit_level === "low" && defender.y < GROUND_Y - 32) {
      spawnFloatText(defender.x, defender.y - 110, "腾空跃过!", "#ffbe2e");
      return;
    }
    if (dy > 104 && move.action_id !== "uppercut_punch") return;

    applyHitToDefender(attacker, defender, move);
  }

  function applyHitToDefender(attacker, defender, move) {
    if (defender.state === "attack" && defender.currentMove?.action_id === "guard_cancel_counter") {
      sfx.guard();
      spawnHitSpark(defender.x + defender.facing * 24, defender.y - 82, "#00f6ff", true);
      spawnFloatText(defender.x, defender.y - 135, "刚体当身化解!", "#00f6ff");
      defender.energy = Math.min(100, defender.energy + 10);
      return;
    }

    const humanHoldingBack =
      defender.id === "p1" &&
      app.mode === "human_vs_gbs" &&
      !["attack", "overload", "hitstun"].includes(defender.state) &&
      getHumanDirection().relForward < 0;

    if (defender.state === "guard" || humanHoldingBack) {
      const defCrouch = defender.stance === "crouch";
      const defAir = defender.y < GROUND_Y - 10;
      let guardBroken = false;

      if (move.hit_level === "overhead" && defCrouch) {
        guardBroken = true;
        spawnFloatText(defender.x, defender.y - 132, "中段破蹲防!", "#ffbe2e");
      } else if (
        move.hit_level === "low" &&
        !defCrouch &&
        !defAir &&
        defender.currentMove?.action_id !== "perfect_retreat_guard"
      ) {
        guardBroken = true;
        spawnFloatText(defender.x, defender.y - 132, "下段破站防!", "#ffbe2e");
      }

      if (!guardBroken) {
        sfx.guard();
        const perfect =
          defender.currentMove?.action_id === "perfect_retreat_guard" ||
          defender.currentMove?.action_id === "aerial_guard";
        const chip = perfect ? 0 : Math.max(1, Math.round(move.damage * 0.15));
        defender.hp = Math.max(1, defender.hp - chip);
        defender.energy = Math.min(100, defender.energy + 6);
        defender.vx = -defender.facing * 4.8;
        defender.guardFlash = 16;
        match.hitstopFrames = 3;
        spawnHitSpark(defender.x + defender.facing * 24, defender.y - 76, "#1ef2a6", false);
        spawnFloatText(
          defender.x,
          defender.y - 122,
          perfect ? "完美零伤格挡!" : `相位护盾 -${chip}`,
          "#1ef2a6"
        );
        return;
      }
    }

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

    sfx.hit(dmg >= 15);
    defender.hp = Math.max(0, defender.hp - dmg);
    defender.energy = Math.min(100, defender.energy + 5);
    attacker.energy = Math.min(100, attacker.energy + 4);
    attacker.comboCount += 1;
    attacker.comboTimer = 78;

    defender.state = defender.hp <= 0 ? "ko" : "hitstun";
    defender.stateFrames = move.hit_level === "low" || dmg >= 18 ? 22 : 15;
    defender.totalStateFrames = defender.stateFrames;
    defender.vx = attacker.facing * (dmg >= 16 ? 8.2 : 5.4);
    if (move.action_id === "uppercut_punch" || dmg >= 20) defender.vy = -7.8;

    match.hitstopFrames = dmg >= 16 ? 6 : 4;
    match.shakeFrames = dmg >= 15 ? 10 : 5;

    const hitX = defender.x - defender.facing * 14;
    const hitY = defender.y - (defender.stance === "crouch" ? 48 : 82);
    spawnHitSpark(hitX, hitY, attacker.palette.primary, dmg >= 15);
    spawnParticles(hitX, hitY, attacker.palette.primary, dmg >= 15 ? 22 : 13, 1.15);
    spawnFloatText(defender.x, defender.y - 138, `${tag}-${dmg}`, tag ? "#ffbe2e" : "#ffffff");

    if (defender.hp <= 0) triggerKO(attacker);
  }

  function triggerKO(winner) {
    match.koBannerTimer = 155;
    if (winner.id === "p1") {
      match.p1Wins += 1;
      match.koText = "K.O. // 苍炎武神 P1 获胜!";
    } else {
      match.p2Wins += 1;
      match.koText = "K.O. // 九章量子宗师获胜!";
    }
    match.shakeFrames = 18;
    sfx.tone(520, 160, 0.36, "sawtooth", 0.08);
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
    match.shockwaves = [];
    match.hitSparks = [];
    match.floatTexts = [];

    p1 = createFighter(
      "p1",
      app.mode === "gbs_vs_gbs" ? "苍炎武神 · 凯 (GBS-I)" : "苍炎武神 · 凯 K-ZERO",
      285,
      1,
      P1_PROFILE
    );
    p2 = createFighter("p2", "九章宗师 · 零式 JZ-IV", 835, -1, P2_PROFILE);
  }

  // Fighter Physics & Afterimage Trail Update
  function updateFighterPhysics(f, opp, isHumanControlled, nowMs) {
    f.ribbonPhase += 0.14 + Math.abs(f.vx) * 0.03;
    if (f.trailHp > f.hp) f.trailHp = Math.max(f.hp, f.trailHp - 0.45);
    if (f.comboTimer > 0) {
      f.comboTimer--;
      if (f.comboTimer === 0) f.comboCount = 0;
    }
    if (f.guardFlash > 0) f.guardFlash--;
    if (f.overloadSparks > 0) f.overloadSparks--;

    // Record KOF MAX-mode afterimage trails during high-speed combos & specials
    const moveCat = f.currentMove?.category;
    const emitAfterimage =
      (f.state === "attack" && (moveCat === "combo" || moveCat === "special")) ||
      Math.abs(f.vx) > 5.5;
    if (emitAfterimage && Math.floor(nowMs / 16) % 2 === 0) {
      f.afterimages.push({
        x: f.x,
        y: f.y,
        facing: f.facing,
        pose: computeFighterPose(f, nowMs),
        alpha: 0.42,
      });
      if (f.afterimages.length > 4) f.afterimages.shift();
    }
    for (let i = f.afterimages.length - 1; i >= 0; i--) {
      f.afterimages[i].alpha -= 0.045;
      if (f.afterimages[i].alpha <= 0) f.afterimages.splice(i, 1);
    }

    if (isHumanControlled && ["idle", "move", "guard"].includes(f.state) && match.koBannerTimer === 0) {
      const { rawX, relForward, stanceY } = getHumanDirection();
      if (stanceY === "jump" && f.y >= GROUND_Y - 2) {
        f.vy = -15.2;
        f.stance = "jump";
        f.state = "move";
        spawnDust(f.x, f.facing);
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
        f.vx = rawX * (relForward > 0 ? 4.7 : 3.9);
        f.state = "move";
      } else if (f.y >= GROUND_Y - 2) {
        f.vx = 0;
        f.state = "idle";
      }
    }

    if (f.stateFrames > 0) {
      f.stateFrames--;
      if (f.state === "attack") processActiveAttack(f, opp);
      if (f.stateFrames === 0 && f.state !== "ko") {
        f.state = "idle";
        f.currentMove = null;
        if (f.y >= GROUND_Y - 2) f.stance = "stand";
      }
    }

    const wasAir = f.y < GROUND_Y - 4;
    f.x += f.vx;
    f.y += f.vy;

    if (f.y < GROUND_Y) {
      f.vy += GRAVITY;
      f.stance = "jump";
    } else {
      if (wasAir) spawnDust(f.x, 0);
      f.y = GROUND_Y;
      f.vy = 0;
      if (f.stance === "jump") f.stance = "stand";
      if (!isHumanControlled || f.state !== "move") {
        f.vx *= 0.76;
        if (Math.abs(f.vx) < 0.15) f.vx = 0;
      }
    }

    f.x = Math.max(STAGE_LEFT, Math.min(STAGE_RIGHT, f.x));
  }

  function resolveFighterCollisionAndFacing() {
    const minSep = 58;
    const dx = p2.x - p1.x;
    if (Math.abs(dx) < minSep && Math.abs(p1.y - p2.y) < 72) {
      const push = (minSep - Math.abs(dx)) * 0.5;
      if (dx >= 0) {
        p1.x = Math.max(STAGE_LEFT, p1.x - push);
        p2.x = Math.min(STAGE_RIGHT, p2.x + push);
      } else {
        p1.x = Math.min(STAGE_RIGHT, p1.x + push);
        p2.x = Math.max(STAGE_LEFT, p2.x - push);
      }
    }
    if (p1.state !== "attack" && p1.y >= GROUND_Y - 2) p1.facing = p2.x >= p1.x ? 1 : -1;
    if (p2.state !== "attack" && p2.y >= GROUND_Y - 2) p2.facing = p1.x <= p2.x ? -1 : 1;
  }

  function updateProjectilesAndFX() {
    for (let i = match.projectiles.length - 1; i >= 0; i--) {
      const pr = match.projectiles[i];
      pr.trail.push({ x: pr.x, y: pr.y });
      if (pr.trail.length > 7) pr.trail.shift();

      pr.x += pr.vx;
      pr.y += pr.vy;
      if (pr.y > GROUND_Y - 20) {
        pr.y = GROUND_Y - 20;
        pr.vy = 0;
      }
      pr.life--;

      let cancelled = false;
      for (let j = i - 1; j >= 0; j--) {
        const other = match.projectiles[j];
        if (other.owner !== pr.owner && Math.hypot(pr.x - other.x, pr.y - other.y) < pr.radius + other.radius) {
          const mx = (pr.x + other.x) * 0.5;
          const my = (pr.y + other.y) * 0.5;
          spawnHitSpark(mx, my, "#ffffff", true);
          spawnParticles(mx, my, "#00f6ff", 14);
          spawnParticles(mx, my, "#ff2a85", 14);
          spawnFloatText(mx, my - 26, "波包相消湮灭!", "#e2e8f0");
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
      const targetCenterY = target.y - (target.stance === "crouch" ? 44 : 76);

      if (Math.abs(pr.x - target.x) < pr.radius + 28 && Math.abs(pr.y - targetCenterY) < pr.radius + 48) {
        applyHitToDefender(attacker, target, {
          action_id: "vacuum_wave",
          name_zh: pr.name,
          hit_level: "mid",
          damage: pr.damage,
        });
        match.projectiles.splice(i, 1);
        continue;
      }
      if (pr.life <= 0 || pr.x < -30 || pr.x > arenaCanvas.width + 30) {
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

    for (let i = match.shockwaves.length - 1; i >= 0; i--) {
      const sw = match.shockwaves[i];
      sw.r += (sw.maxR - sw.r) * 0.28;
      sw.life--;
      if (sw.life <= 0) match.shockwaves.splice(i, 1);
    }

    for (let i = match.hitSparks.length - 1; i >= 0; i--) {
      match.hitSparks[i].life--;
      if (match.hitSparks[i].life <= 0) match.hitSparks.splice(i, 1);
    }

    for (let i = match.floatTexts.length - 1; i >= 0; i--) {
      const ft = match.floatTexts[i];
      ft.y -= 0.85;
      ft.life--;
      if (ft.life <= 0) match.floatTexts.splice(i, 1);
    }
  }

  // =========================================================================
  // ANATOMICAL KOF / STREET FIGHTER SKELETAL RIG & CEL-SHADED RENDERER
  // =========================================================================
  function computeFighterPose(f, nowMs) {
    const breath = Math.sin(nowMs * 0.007 + (f.id === "p1" ? 0 : 2.1)) * 2.4;
    const walkCycle = nowMs * 0.016;
    const isCrouch = f.stance === "crouch" && f.y >= GROUND_Y - 2;
    const isAir = f.y < GROUND_Y - 4;
    const moveId = f.currentMove ? f.currentMove.action_id : "";

    // Default Heroic KOF Martial Stance
    const p = {
      hip: { x: -2, y: -68 + breath * 0.6 },
      chest: { x: 2, y: -110 + breath },
      head: { x: 5, y: -129 + breath },
      headTilt: 0.04,
      bShoulder: { x: -10, y: -107 + breath },
      bElbow: { x: -22, y: -84 + breath },
      bWrist: { x: -6, y: -95 + breath },
      fShoulder: { x: 10, y: -106 + breath },
      fElbow: { x: 22, y: -86 + breath },
      fWrist: { x: 34, y: -98 + breath },
      bHip: { x: -9, y: -66 + breath * 0.5 },
      bKnee: { x: -22, y: -35 },
      bAnkle: { x: -28, y: -6 },
      bToe: { x: -16, y: -2 },
      fHip: { x: 7, y: -66 + breath * 0.5 },
      fKnee: { x: 20, y: -35 },
      fAnkle: { x: 24, y: -6 },
      fToe: { x: 38, y: -2 },
      punchFlame: false,
      uppercutVortex: false,
      kickSlash: null,
      twoHandCast: false,
    };

    // Walking / Dashing animation
    if (f.state === "move" && !isAir && !isCrouch && Math.abs(f.vx) > 0.4) {
      const s = Math.sin(walkCycle);
      const c = Math.cos(walkCycle);
      const fwd = f.vx * f.facing > 0;
      const lean = fwd ? 9 : -6;
      p.chest.x += lean;
      p.head.x += lean + 2;
      p.fShoulder.x += lean;
      p.bShoulder.x += lean;
      p.bKnee = { x: -8 + s * 18, y: -34 - Math.max(0, c) * 8 };
      p.bAnkle = { x: -12 + s * 24, y: -6 - Math.max(0, c) * 10 };
      p.bToe = { x: p.bAnkle.x + 13, y: p.bAnkle.y + 4 };
      p.fKnee = { x: 10 - s * 18, y: -34 - Math.max(0, -c) * 8 };
      p.fAnkle = { x: 12 - s * 24, y: -6 - Math.max(0, -c) * 10 };
      p.fToe = { x: p.fAnkle.x + 13, y: p.fAnkle.y + 4 };
    }

    // Crouching Martial Stance
    if (isCrouch) {
      p.hip = { x: -4, y: -40 };
      p.chest = { x: 6, y: -76 };
      p.head = { x: 11, y: -94 };
      p.headTilt = 0.12;
      p.bShoulder = { x: -4, y: -74 };
      p.bElbow = { x: -16, y: -54 };
      p.bWrist = { x: 2, y: -62 };
      p.fShoulder = { x: 13, y: -73 };
      p.fElbow = { x: 24, y: -56 };
      p.fWrist = { x: 35, y: -68 };
      p.bHip = { x: -10, y: -38 };
      p.bKnee = { x: -24, y: -16 };
      p.bAnkle = { x: -18, y: -5 };
      p.bToe = { x: -5, y: -2 };
      p.fHip = { x: 6, y: -38 };
      p.fKnee = { x: 26, y: -20 };
      p.fAnkle = { x: 22, y: -5 };
      p.fToe = { x: 36, y: -2 };
    }

    // Airborne Tucked Martial Jump
    if (isAir && f.state !== "attack") {
      p.hip = { x: 0, y: -66 };
      p.chest = { x: 6, y: -106 };
      p.head = { x: 9, y: -124 };
      p.bKnee = { x: -18, y: -42 };
      p.bAnkle = { x: -26, y: -22 };
      p.bToe = { x: -16, y: -16 };
      p.fKnee = { x: 22, y: -48 };
      p.fAnkle = { x: 14, y: -24 };
      p.fToe = { x: 26, y: -18 };
      p.fElbow = { x: 22, y: -88 };
      p.fWrist = { x: 34, y: -102 };
    }

    // Guard / Block Crossed-Forearm Stance
    if (f.state === "guard") {
      const cy = isCrouch ? -74 : -106;
      p.bElbow = { x: 12, y: cy + 16 };
      p.bWrist = { x: 22, y: cy - 4 };
      p.fElbow = { x: 20, y: cy + 18 };
      p.fWrist = { x: 28, y: cy - 6 };
      p.head.x -= 3;
    }

    // Hitstun Recoil
    if (f.state === "hitstun") {
      p.hip = { x: -8, y: -64 };
      p.chest = { x: -18, y: -104 };
      p.head = { x: -26, y: -121 };
      p.headTilt = -0.32;
      p.fShoulder = { x: -12, y: -102 };
      p.fElbow = { x: 4, y: -84 };
      p.fWrist = { x: 16, y: -92 };
      p.bShoulder = { x: -24, y: -102 };
      p.bElbow = { x: -36, y: -82 };
      p.bWrist = { x: -28, y: -70 };
    }

    // Quantum Overload Stagger
    if (f.state === "overload") {
      const jit = Math.sin(nowMs * 0.06) * 4;
      p.chest = { x: -6 + jit, y: -102 };
      p.head = { x: -8 - jit, y: -122 };
      p.headTilt = -0.22;
      p.fElbow = { x: 24, y: -78 };
      p.fWrist = { x: 32, y: -62 };
      p.bElbow = { x: -26, y: -80 };
      p.bWrist = { x: -34, y: -64 };
    }

    // Attack Poses (KOF / Street Fighter Signature Techniques!)
    if (f.state === "attack") {
      const punches = [
        "jab_punch", "rush_punch", "jump_overhead_punch",
        "forward_attack", "phantom_dash_slash", "energy_palm_fallback",
      ];

      if (moveId === "uppercut_punch") {
        // SHORYUKEN! Rising Dragon Anti-Air Uppercut
        p.hip = { x: 4, y: -68 };
        p.chest = { x: 12, y: -112 };
        p.head = { x: 14, y: -130 };
        p.headTilt = -0.18;
        p.bShoulder = { x: 2, y: -108 };
        p.bElbow = { x: -16, y: -88 };
        p.bWrist = { x: -8, y: -76 };
        p.fShoulder = { x: 18, y: -114 };
        p.fElbow = { x: 26, y: -136 };
        p.fWrist = { x: 24, y: -164 };
        p.fKnee = { x: 26, y: -56 };
        p.fAnkle = { x: 18, y: -30 };
        p.fToe = { x: 28, y: -24 };
        p.bKnee = { x: -12, y: -34 };
        p.bAnkle = { x: -18, y: -4 };
        p.bToe = { x: -8, y: 2 };
        p.punchFlame = true;
        p.uppercutVortex = true;
      } else if (punches.includes(moveId)) {
        // K' / Ryu Lunging Straight / Rush Smash Punch with Hikite Chambered Rear Fist
        const heavy = moveId !== "jab_punch";
        p.hip = { x: 8, y: -64 };
        p.chest = { x: 20, y: -104 };
        p.head = { x: 24, y: -122 };
        p.headTilt = 0.14;
        // Chambered rear fist at ribs
        p.bShoulder = { x: 8, y: -103 };
        p.bElbow = { x: -14, y: -86 };
        p.bWrist = { x: -2, y: -82 };
        // Extended front striking arm
        p.fShoulder = { x: 26, y: -104 };
        p.fElbow = { x: 50, y: -103 };
        p.fWrist = { x: heavy ? 78 : 68, y: isAir ? -86 : -102 };
        if (!isAir) {
          p.bKnee = { x: -18, y: -33 };
          p.bAnkle = { x: -34, y: -6 };
          p.bToe = { x: -22, y: -2 };
          p.fKnee = { x: 30, y: -35 };
          p.fAnkle = { x: 32, y: -6 };
          p.fToe = { x: 46, y: -2 };
        }
        p.punchFlame = heavy;
      } else if (moveId === "low_sweep") {
        // Street Fighter Crouching Roundhouse Sweep (2B)
        p.hip = { x: -6, y: -28 };
        p.chest = { x: -12, y: -62 };
        p.head = { x: -8, y: -80 };
        p.bShoulder = { x: -18, y: -58 };
        p.bElbow = { x: -24, y: -32 };
        p.bWrist = { x: -22, y: -8 }; // Bracing hand near floor!
        p.fShoulder = { x: -4, y: -60 };
        p.fElbow = { x: 12, y: -48 };
        p.fWrist = { x: 26, y: -52 };
        p.bHip = { x: -14, y: -26 };
        p.bKnee = { x: -26, y: -14 };
        p.bAnkle = { x: -16, y: -5 };
        p.bToe = { x: -4, y: -2 };
        p.fHip = { x: 4, y: -24 };
        p.fKnee = { x: 40, y: -14 };
        p.fAnkle = { x: 76, y: -7 };
        p.fToe = { x: 90, y: -10 };
        p.kickSlash = { cx: 34, cy: -14, r: 58, a0: -0.25, a1: 0.45 };
      } else if (moveId === "flying_kick") {
        // KOF Rider / Dragon Flying Jump Kick (8B)
        p.hip = { x: 4, y: -64 };
        p.chest = { x: -6, y: -102 };
        p.head = { x: -4, y: -120 };
        p.bKnee = { x: -16, y: -46 };
        p.bAnkle = { x: -26, y: -30 };
        p.bToe = { x: -16, y: -24 };
        p.fHip = { x: 12, y: -62 };
        p.fKnee = { x: 44, y: -54 };
        p.fAnkle = { x: 78, y: -44 };
        p.fToe = { x: 92, y: -50 };
        p.fElbow = { x: 14, y: -86 };
        p.fWrist = { x: 28, y: -94 };
        p.bElbow = { x: -24, y: -88 };
        p.bWrist = { x: -34, y: -98 };
        p.kickSlash = { cx: 46, cy: -52, r: 52, a0: -0.5, a1: 0.45 };
      } else if (["mid_kick", "fadeaway_kick", "ex_combo_rush"].includes(moveId)) {
        // High-Impact Martial Side / Roundhouse Kick (5B / 4B / AB)
        p.hip = { x: -2, y: -68 };
        p.chest = { x: -12, y: -106 };
        p.head = { x: -10, y: -125 };
        p.bHip = { x: -10, y: -66 };
        p.bKnee = { x: -14, y: -34 };
        p.bAnkle = { x: -16, y: -6 };
        p.bToe = { x: -4, y: -2 };
        p.fHip = { x: 8, y: -68 };
        p.fKnee = { x: 42, y: -74 };
        p.fAnkle = { x: 78, y: -80 };
        p.fToe = { x: 92, y: -88 };
        p.fElbow = { x: 10, y: -88 };
        p.fWrist = { x: 24, y: -96 };
        p.bElbow = { x: -26, y: -88 };
        p.bWrist = { x: -34, y: -78 };
        p.kickSlash = { cx: 32, cy: -74, r: 62, a0: -0.62, a1: 0.42 };
        if (moveId === "ex_combo_rush") p.punchFlame = true;
      } else if (
        ["vacuum_wave", "gaussian_beam_super", "ex_special_burst", "aerial_photon_dive", "photon_reflect_barrier", "guard_cancel_counter"].includes(moveId)
      ) {
        // Hadouken / Haoh Shokoken Two-Handed Quantum Wave Thrust!
        const cy = isCrouch ? -70 : -100;
        const hy = isCrouch ? -38 : -64;
        p.hip = { x: 2, y: hy };
        p.chest = { x: 14, y: cy };
        p.head = { x: 18, y: cy - 19 };
        p.bShoulder = { x: 6, y: cy + 2 };
        p.bElbow = { x: 28, y: cy + 12 };
        p.bWrist = { x: 52, y: cy + 6 };
        p.fShoulder = { x: 18, y: cy + 2 };
        p.fElbow = { x: 36, y: cy + 10 };
        p.fWrist = { x: 56, y: cy + 2 };
        p.twoHandCast = true;
      }
    }

    return p;
  }

  // Sculpted Anatomical Segment Helper (3-Tone Cel-Shading + Rim Light + Ink Outline)
  function drawMuscularLimb(ctx, p1Pt, p2Pt, w1, w2, bulge, fillCol, shadeCol, rimCol) {
    const dx = p2Pt.x - p1Pt.x;
    const dy = p2Pt.y - p1Pt.y;
    const len = Math.hypot(dx, dy) || 1;
    const nx = -dy / len;
    const ny = dx / len;
    const mx = (p1Pt.x + p2Pt.x) * 0.5;
    const my = (p1Pt.y + p2Pt.y) * 0.5;
    const wm = (w1 + w2) * 0.5 + bulge;

    ctx.beginPath();
    ctx.moveTo(p1Pt.x + nx * w1, p1Pt.y + ny * w1);
    ctx.quadraticCurveTo(mx + nx * wm, my + ny * wm, p2Pt.x + nx * w2, p2Pt.y + ny * w2);
    ctx.lineTo(p2Pt.x - nx * w2, p2Pt.y - ny * w2);
    ctx.quadraticCurveTo(mx - nx * (wm * 0.85), my - ny * (wm * 0.85), p1Pt.x - nx * w1, p1Pt.y - ny * w1);
    ctx.closePath();

    ctx.fillStyle = fillCol;
    ctx.fill();

    // Cel-shaded underside shadow band
    ctx.save();
    ctx.clip();
    ctx.fillStyle = shadeCol;
    ctx.beginPath();
    ctx.moveTo(p1Pt.x, p1Pt.y);
    ctx.lineTo(p2Pt.x, p2Pt.y);
    ctx.lineTo(p2Pt.x - nx * (w2 + 6), p2Pt.y - ny * (w2 + 6));
    ctx.lineTo(p1Pt.x - nx * (w1 + 6), p1Pt.y - ny * (w1 + 6));
    ctx.closePath();
    ctx.fill();

    // Cyber rim-light along top edge
    if (rimCol) {
      ctx.strokeStyle = rimCol;
      ctx.lineWidth = 1.8;
      ctx.beginPath();
      ctx.moveTo(p1Pt.x + nx * (w1 - 0.8), p1Pt.y + ny * (w1 - 0.8));
      ctx.quadraticCurveTo(mx + nx * (wm - 0.8), my + ny * (wm - 0.8), p2Pt.x + nx * (w2 - 0.8), p2Pt.y + ny * (w2 - 0.8));
      ctx.stroke();
    }
    ctx.restore();

    // Crisp Dark Anime Ink Outline
    ctx.strokeStyle = "#050811";
    ctx.lineWidth = 1.8;
    ctx.stroke();
  }

  function drawCombatBoot(ctx, ankle, toe, bootCol, accentCol) {
    ctx.save();
    ctx.beginPath();
    ctx.moveTo(ankle.x - 6, ankle.y - 6);
    ctx.lineTo(ankle.x + 6, ankle.y - 5);
    ctx.lineTo(toe.x + 4, toe.y - 2);
    ctx.lineTo(toe.x + 5, toe.y + 3);
    ctx.lineTo(ankle.x - 7, toe.y + 3);
    ctx.closePath();
    ctx.fillStyle = bootCol;
    ctx.fill();
    ctx.strokeStyle = "#050811";
    ctx.lineWidth = 1.6;
    ctx.stroke();

    // Glowing sole & ankle strap
    ctx.strokeStyle = accentCol;
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.moveTo(ankle.x - 6, toe.y + 2.5);
    ctx.lineTo(toe.x + 4, toe.y + 2.5);
    ctx.stroke();
    ctx.restore();
  }

  function drawGlovedFist(ctx, wrist, elbow, gloveCol, accentCol, scale = 1.0, flaming = false, flameCol = "#00f6ff") {
    const ang = Math.atan2(wrist.y - elbow.y, wrist.x - elbow.x);
    ctx.save();
    ctx.translate(wrist.x, wrist.y);
    ctx.rotate(ang);

    if (flaming) {
      ctx.save();
      ctx.shadowColor = flameCol;
      ctx.shadowBlur = 22;
      const grad = ctx.createRadialGradient(4, 0, 2, 0, 0, 26 * scale);
      grad.addColorStop(0, "#ffffff");
      grad.addColorStop(0.45, flameCol);
      grad.addColorStop(1, "rgba(0, 246, 255, 0)");
      ctx.fillStyle = grad;
      ctx.beginPath();
      ctx.moveTo(18 * scale, 0);
      ctx.quadraticCurveTo(2, -22 * scale, -26 * scale, -12 * scale);
      ctx.lineTo(-14 * scale, 0);
      ctx.lineTo(-26 * scale, 12 * scale);
      ctx.quadraticCurveTo(2, 22 * scale, 18 * scale, 0);
      ctx.fill();
      ctx.restore();
    }

    // Armored Knuckle Fighting Glove
    ctx.fillStyle = gloveCol;
    ctx.strokeStyle = "#050811";
    ctx.lineWidth = 1.7;
    ctx.beginPath();
    ctx.roundRect(-5 * scale, -6.5 * scale, 14 * scale, 13 * scale, 4 * scale);
    ctx.fill();
    ctx.stroke();

    // Glowing Knuckle Plate
    ctx.fillStyle = accentCol;
    ctx.fillRect(2 * scale, -4.5 * scale, 4 * scale, 9 * scale);
    ctx.restore();
  }

  function drawFighterRigBody(ctx, f, pose, nowMs, ghostAlpha = null) {
    const pal = f.palette;
    const isHit = f.state === "hitstun" && !ghostAlpha;

    ctx.save();
    if (ghostAlpha !== null) {
      ctx.globalAlpha = ghostAlpha;
    }

    // 1. Flowing Boss Coat-tail / Martial Obi Belt Ribbon (Behind Body)
    const wave1 = Math.sin(f.ribbonPhase) * 9;
    const wave2 = Math.cos(f.ribbonPhase * 1.1) * 11;
    ctx.save();
    ctx.fillStyle = pal.isBoss ? pal.jacket : "#0a0f1d";
    ctx.strokeStyle = pal.primary;
    ctx.lineWidth = 1.4;
    ctx.beginPath();
    ctx.moveTo(pose.hip.x - 4, pose.hip.y - 2);
    if (pal.isBoss) {
      // Dramatic sweeping boss trench-gi coat tail!
      ctx.quadraticCurveTo(pose.hip.x - 28, pose.hip.y + 18 + wave1 * 0.5, pose.hip.x - 46, pose.hip.y + 48 + wave2 * 0.4);
      ctx.lineTo(pose.hip.x - 22, pose.hip.y + 52 + wave1 * 0.4);
      ctx.quadraticCurveTo(pose.hip.x - 8, pose.hip.y + 24, pose.hip.x + 6, pose.hip.y + 4);
    } else {
      // Twin fluttering martial-arts black belt tails
      ctx.quadraticCurveTo(pose.hip.x - 24, pose.hip.y + 8 + wave1 * 0.5, pose.hip.x - 38, pose.hip.y + 24 + wave2 * 0.5);
      ctx.lineTo(pose.hip.x - 32, pose.hip.y + 30 + wave1 * 0.5);
      ctx.quadraticCurveTo(pose.hip.x - 16, pose.hip.y + 14, pose.hip.x + 2, pose.hip.y + 4);
    }
    ctx.closePath();
    ctx.fill();
    ctx.stroke();
    ctx.restore();

    // 2. Back Leg (Darkened for 3D Depth)
    drawMuscularLimb(ctx, pose.bHip, pose.bKnee, 11.5, 9.5, 2.5, pal.pantsShade, "#050814", null);
    drawMuscularLimb(ctx, pose.bKnee, pose.bAnkle, 9.2, 6.4, 2.0, pal.pantsShade, "#04060e", null);
    drawCombatBoot(ctx, pose.bAnkle, pose.bToe, "#080c18", pal.secondary);

    // 3. Back Arm (Darkened for 3D Depth)
    const bUpperCol = pal.isBoss ? pal.jacketShade : pal.skinShade;
    drawMuscularLimb(ctx, pose.bShoulder, pose.bElbow, 8.2, 6.8, 1.8, bUpperCol, "#070b16", null);
    drawMuscularLimb(ctx, pose.bElbow, pose.bWrist, 7.0, 5.5, 1.5, pal.jacketShade, "#050811", pal.secondary);
    drawGlovedFist(ctx, pose.bWrist, pose.bElbow, pal.glove, pal.secondary, 0.92, false);

    // 4. Sculpted Muscular Torso & KOF / Street Fighter Battle Jacket
    ctx.save();
    const hx = pose.hip.x, hy = pose.hip.y;
    const cx = pose.chest.x, cy = pose.chest.y;

    // Base Torso Polygon (Tapered V-Shape)
    ctx.beginPath();
    ctx.moveTo(hx - 12, hy + 2);
    ctx.lineTo(cx - 17, cy - 2);
    ctx.lineTo(cx + 17, cy - 2);
    ctx.lineTo(hx + 12, hy + 2);
    ctx.closePath();
    ctx.fillStyle = isHit ? "#ffffff" : (pal.isBoss ? pal.jacket : pal.skin);
    ctx.fill();

    if (!pal.isBoss && !isHit) {
      // P1 (K-ZERO): Toned muscular pectoral/ab shading + open sleeveless KOF battle vest!
      ctx.fillStyle = pal.skinShade;
      ctx.beginPath();
      ctx.moveTo(cx + 2, cy + 4);
      ctx.lineTo(cx + 12, cy + 14);
      ctx.lineTo(hx + 6, hy);
      ctx.lineTo(hx, hy);
      ctx.closePath();
      ctx.fill();

      // Left & Right Jacket Panels over ribs/shoulders
      ctx.fillStyle = pal.jacket;
      ctx.beginPath();
      ctx.moveTo(hx - 12, hy + 2);
      ctx.lineTo(cx - 18, cy - 3);
      ctx.lineTo(cx + 3, cy - 2);
      ctx.lineTo(hx - 1, hy + 2);
      ctx.closePath();
      ctx.fill();

      ctx.beginPath();
      ctx.moveTo(cx + 10, cy - 2);
      ctx.lineTo(cx + 18, cy - 2);
      ctx.lineTo(hx + 12, hy + 2);
      ctx.lineTo(hx + 7, hy + 2);
      ctx.closePath();
      ctx.fill();

      // Crimson KOF Popped Collar & Cyan Glowing Piping
      ctx.strokeStyle = pal.trim;
      ctx.lineWidth = 3;
      ctx.beginPath();
      ctx.moveTo(cx - 12, cy - 3);
      ctx.lineTo(cx - 8, cy - 11);
      ctx.lineTo(cx + 6, cy - 5);
      ctx.stroke();

      ctx.strokeStyle = pal.primary;
      ctx.lineWidth = 1.6;
      ctx.beginPath();
      ctx.moveTo(cx + 2, cy);
      ctx.lineTo(hx - 1, hy);
      ctx.stroke();
    } else if (pal.isBoss && !isHit) {
      // P2 (JZ-IV): High-collared Obsidian Boss Coat with Gold/Magenta Quantum Circuitry
      ctx.fillStyle = pal.jacketShade;
      ctx.beginPath();
      ctx.moveTo(hx - 12, hy + 2);
      ctx.lineTo(cx - 17, cy - 2);
      ctx.lineTo(cx, cy - 2);
      ctx.lineTo(hx - 2, hy + 2);
      ctx.closePath();
      ctx.fill();

      // High Boss Collar
      ctx.fillStyle = pal.jacket;
      ctx.strokeStyle = pal.trim;
      ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.moveTo(cx - 13, cy - 2);
      ctx.lineTo(cx - 15, cy - 14);
      ctx.lineTo(cx + 8, cy - 9);
      ctx.lineTo(cx + 12, cy - 2);
      ctx.closePath();
      ctx.fill();
      ctx.stroke();

      // Glowing Magenta Reactor Core on Chest
      ctx.fillStyle = pal.primary;
      ctx.shadowColor = pal.primary;
      ctx.shadowBlur = 10;
      ctx.beginPath();
      ctx.moveTo(cx + 6, cy + 9);
      ctx.lineTo(cx + 11, cy + 15);
      ctx.lineTo(cx + 6, cy + 21);
      ctx.lineTo(cx + 1, cy + 15);
      ctx.closePath();
      ctx.fill();
      ctx.shadowBlur = 0;
    }

    // Torso Ink Outline
    ctx.strokeStyle = "#050811";
    ctx.lineWidth = 1.8;
    ctx.beginPath();
    ctx.moveTo(hx - 12, hy + 2);
    ctx.lineTo(cx - 17, cy - 2);
    ctx.lineTo(cx + 17, cy - 2);
    ctx.lineTo(hx + 12, hy + 2);
    ctx.closePath();
    ctx.stroke();

    // Martial Belt & Glowing Quantum Buckle
    ctx.fillStyle = "#090d19";
    ctx.strokeStyle = pal.primary;
    ctx.lineWidth = 1.5;
    ctx.fillRect(hx - 13, hy - 3, 26, 7);
    ctx.strokeRect(hx - 13, hy - 3, 26, 7);
    ctx.fillStyle = pal.trim;
    ctx.fillRect(hx + 2, hy - 2, 7, 5);
    ctx.restore();

    // 5. Detailed Anime / Arcade Head, Chiseled Jaw, Hair Spikes & Flowing Headband
    ctx.save();
    ctx.translate(pose.head.x, pose.head.y);
    ctx.rotate(pose.headTilt);

    // Muscular Neck
    ctx.fillStyle = pal.skinShade;
    ctx.fillRect(-6, 4, 11, 10);

    // Flowing Headband Ribbon (P1 Signature KOF/SF Hachimaki!)
    if (!pal.isBoss) {
      ctx.strokeStyle = pal.trim;
      ctx.lineWidth = 4.5;
      ctx.lineCap = "round";
      ctx.beginPath();
      ctx.moveTo(-10, -4);
      ctx.quadraticCurveTo(-28, -9 + wave1 * 0.7, -48, 2 + wave2 * 0.7);
      ctx.stroke();

      ctx.strokeStyle = pal.primary;
      ctx.lineWidth = 1.6;
      ctx.beginPath();
      ctx.moveTo(-10, -4);
      ctx.quadraticCurveTo(-26, -3 + wave2 * 0.6, -42, 10 + wave1 * 0.6);
      ctx.stroke();
    }

    // Chiseled Face & Jaw Profile
    ctx.fillStyle = isHit ? "#ffe4ec" : pal.skin;
    ctx.strokeStyle = "#050811";
    ctx.lineWidth = 1.7;
    ctx.beginPath();
    ctx.moveTo(-9, -9);
    ctx.lineTo(9, -9);
    ctx.lineTo(11, -1); // Nose bridge
    ctx.lineTo(9.5, 6); // Jaw / Chin
    ctx.lineTo(2, 10);
    ctx.lineTo(-8, 6);
    ctx.closePath();
    ctx.fill();
    ctx.stroke();

    // Cheek/Jaw Shadow
    ctx.fillStyle = pal.skinShade;
    ctx.beginPath();
    ctx.moveTo(-8, -6);
    ctx.lineTo(-1, 8);
    ctx.lineTo(-8, 6);
    ctx.closePath();
    ctx.fill();

    // Fierce Glowing Eye & Brow
    ctx.fillStyle = "#050811";
    ctx.fillRect(3, -5, 6.5, 2); // Angled brow
    ctx.fillStyle = pal.primary;
    ctx.shadowColor = pal.primary;
    ctx.shadowBlur = 8;
    ctx.fillRect(4, -2.8, 4.5, 2.5);
    ctx.shadowBlur = 0;

    // Headband Wrap on Forehead (P1)
    if (!pal.isBoss) {
      ctx.fillStyle = pal.trim;
      ctx.fillRect(-10, -9, 20, 4.2);
      ctx.fillStyle = pal.primary;
      ctx.fillRect(4, -8, 6, 2);
    }

    // Sculpted Spiky KOF / Street Fighter Anime Hair!
    ctx.fillStyle = pal.hair;
    ctx.strokeStyle = pal.hairTip;
    ctx.lineWidth = 1.2;
    ctx.beginPath();
    if (!pal.isBoss) {
      // K' / Kyo dynamic forward & upward dark-cyan spikes
      ctx.moveTo(-11, -7);
      ctx.lineTo(-17, -14);
      ctx.lineTo(-10, -14);
      ctx.lineTo(-13, -22);
      ctx.lineTo(-3, -17);
      ctx.lineTo(2, -24);
      ctx.lineTo(6, -16);
      ctx.lineTo(14, -19);
      ctx.lineTo(10, -9);
      ctx.lineTo(13, -5); // Front bang lock!
      ctx.lineTo(7, -8);
    } else {
      // Igniz / Iori / Akuma swept-back wild silver-white spikes!
      ctx.moveTo(9, -8);
      ctx.lineTo(13, -16);
      ctx.lineTo(4, -15);
      ctx.lineTo(2, -25);
      ctx.lineTo(-5, -17);
      ctx.lineTo(-15, -24);
      ctx.lineTo(-11, -14);
      ctx.lineTo(-21, -15);
      ctx.lineTo(-12, -6);
      ctx.lineTo(-16, 1);
      ctx.lineTo(-8, 3);
    }
    ctx.closePath();
    ctx.fill();
    ctx.stroke();
    ctx.restore();

    // 6. Front Leg (Full Cel-Shaded Gi / Combat Trousers + Rim Highlight)
    drawMuscularLimb(ctx, pose.fHip, pose.fKnee, 12.2, 10.0, 3.0, pal.pants, pal.pantsShade, pal.pantsRim);
    drawMuscularLimb(ctx, pose.fKnee, pose.fAnkle, 9.6, 6.8, 2.2, pal.pants, pal.pantsShade, pal.primary);
    // Knee Pad Accent
    ctx.fillStyle = pal.jacket;
    ctx.strokeStyle = pal.primary;
    ctx.lineWidth = 1.3;
    ctx.beginPath();
    ctx.arc(pose.fKnee.x + 2, pose.fKnee.y, 5.2, 0, Math.PI * 2);
    ctx.fill();
    ctx.stroke();
    drawCombatBoot(ctx, pose.fAnkle, pose.fToe, pal.boot, pal.primary);

    // 7. Crescent Plasma Kick Slash Arc!
    if (pose.kickSlash && ghostAlpha === null) {
      const ks = pose.kickSlash;
      ctx.save();
      ctx.shadowColor = pal.primary;
      ctx.shadowBlur = 20;
      ctx.strokeStyle = pal.primary;
      ctx.lineWidth = 9;
      ctx.lineCap = "round";
      ctx.beginPath();
      ctx.arc(ks.cx, ks.cy, ks.r, ks.a0, ks.a1);
      ctx.stroke();

      ctx.strokeStyle = "#ffffff";
      ctx.lineWidth = 3.5;
      ctx.beginPath();
      ctx.arc(ks.cx, ks.cy, ks.r - 2, ks.a0 + 0.06, ks.a1 - 0.04);
      ctx.stroke();
      ctx.restore();
    }

    // 8. Front Arm (Muscular Deltoid/Bicep + Cyber Bracer + Flaming Gauntlet Fist!)
    const fUpperCol = pal.isBoss ? pal.jacket : pal.skin;
    const fUpperShade = pal.isBoss ? pal.jacketShade : pal.skinShade;
    drawMuscularLimb(ctx, pose.fShoulder, pose.fElbow, 9.2, 7.4, 2.4, fUpperCol, fUpperShade, pal.isBoss ? pal.secondary : "#ffe5cc");
    // Armored Cyber Forearm Bracer
    drawMuscularLimb(ctx, pose.fElbow, pose.fWrist, 8.0, 6.4, 1.8, pal.jacket, pal.jacketShade, pal.primary);
    drawGlovedFist(
      ctx,
      pose.fWrist,
      pose.fElbow,
      pal.glove,
      pal.primary,
      pose.punchFlame ? 1.25 : 1.04,
      pose.punchFlame && ghostAlpha === null,
      pal.flame
    );

    // 9. Rising Dragon Helical Flame Pillar on Uppercut (2A Shoryuken)!
    if (pose.uppercutVortex && ghostAlpha === null) {
      ctx.save();
      ctx.globalCompositeOperation = "lighter";
      const grad = ctx.createLinearGradient(0, 0, 0, -175);
      grad.addColorStop(0, "rgba(0, 246, 255, 0)");
      grad.addColorStop(0.4, pal.primary);
      grad.addColorStop(1, "#ffffff");
      ctx.strokeStyle = grad;
      ctx.lineWidth = 7;
      ctx.beginPath();
      for (let y = -10; y >= -170; y -= 8) {
        const x = 18 + Math.sin(y * 0.09 + nowMs * 0.03) * 18;
        if (y === -10) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
      }
      ctx.stroke();
      ctx.restore();
    }

    // 10. Two-Handed Hadouken Charging Plasma Core
    if (pose.twoHandCast && ghostAlpha === null) {
      ctx.save();
      const pulseR = 14 + Math.sin(nowMs * 0.04) * 4;
      ctx.translate(pose.fWrist.x + 8, pose.fWrist.y + 2);
      ctx.shadowColor = pal.primary;
      ctx.shadowBlur = 24;
      ctx.fillStyle = pal.primary;
      ctx.beginPath();
      ctx.ellipse(0, 0, pulseR * 1.3, pulseR * 0.75, nowMs * 0.02, 0, Math.PI * 2);
      ctx.fill();
      ctx.fillStyle = "#ffffff";
      ctx.beginPath();
      ctx.arc(0, 0, pulseR * 0.48, 0, Math.PI * 2);
      ctx.fill();
      ctx.restore();
    }

    ctx.restore();
  }

  const FIGHTER_SCALE = 1.28;

  function drawAnatomicalFighter(ctx, f, nowMs) {
    // Render KOF MAX Afterimage Ghosts first
    for (const ghost of f.afterimages) {
      ctx.save();
      ctx.translate(ghost.x, ghost.y);
      ctx.scale(ghost.facing * FIGHTER_SCALE, FIGHTER_SCALE);
      ctx.filter = `drop-shadow(0 0 8px ${f.palette.primary})`;
      drawFighterRigBody(ctx, f, ghost.pose, nowMs, ghost.alpha * 0.55);
      ctx.restore();
    }

    ctx.save();
    // Specular Stage Floor Shadow + Holographic Target Reticle Ring
    const shadowScale = Math.max(0.35, 1 - (GROUND_Y - f.y) / 230);
    ctx.fillStyle = "rgba(0, 0, 0, 0.58)";
    ctx.beginPath();
    ctx.ellipse(f.x, GROUND_Y + 4, 46 * shadowScale, 11 * shadowScale, 0, 0, Math.PI * 2);
    ctx.fill();

    if (f.id === "p2" || app.mode === "gbs_vs_gbs") {
      ctx.save();
      ctx.translate(f.x, GROUND_Y + 4);
      ctx.strokeStyle = f.palette.primary;
      ctx.globalAlpha = 0.45 + 0.16 * Math.sin(nowMs * 0.008);
      ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.ellipse(0, 0, 52 * shadowScale, 12.5 * shadowScale, 0, 0, Math.PI * 2);
      ctx.stroke();
      ctx.restore();
    }

    ctx.translate(f.x, f.y);
    ctx.scale(f.facing * FIGHTER_SCALE, FIGHTER_SCALE);

    if (f.state === "ko") {
      ctx.rotate(-Math.PI * 0.47);
      ctx.translate(0, -24);
    }

    const pose = computeFighterPose(f, nowMs);
    drawFighterRigBody(ctx, f, pose, nowMs, null);

    // Holographic Hexagonal AT-Field Photon Shield
    if (f.state === "guard" || f.guardFlash > 0) {
      const sy = f.stance === "crouch" ? -52 : -82;
      ctx.save();
      ctx.translate(26, sy);
      ctx.shadowColor = "#1ef2a6";
      ctx.shadowBlur = 18;
      ctx.strokeStyle = "#1ef2a6";
      ctx.fillStyle = "rgba(30, 242, 166, 0.14)";
      ctx.lineWidth = 2.4;
      ctx.beginPath();
      for (let i = 0; i < 6; i++) {
        const a = (i * Math.PI) / 3 + nowMs * 0.003;
        const px = Math.cos(a) * 26;
        const py = Math.sin(a) * 48;
        if (i === 0) ctx.moveTo(px, py);
        else ctx.lineTo(px, py);
      }
      ctx.closePath();
      ctx.fill();
      ctx.stroke();

      // Outer energy arc
      ctx.lineWidth = 3;
      ctx.beginPath();
      ctx.arc(-8, 0, 54, -Math.PI * 0.42, Math.PI * 0.42);
      ctx.stroke();
      ctx.restore();
    }

    // Quantum Overload Decoherence Lightning Arcs
    if (f.state === "overload" || f.overloadSparks > 0) {
      ctx.save();
      ctx.strokeStyle = "#ff3b5c";
      ctx.shadowColor = "#ff3b5c";
      ctx.shadowBlur = 14;
      ctx.lineWidth = 2.2;
      for (let a = 0; a < 5; a++) {
        const sy = -22 - a * 24;
        ctx.beginPath();
        ctx.moveTo(-28, sy);
        ctx.lineTo(-8 + (Math.random() - 0.5) * 18, sy - 12);
        ctx.lineTo(14 + (Math.random() - 0.5) * 18, sy + 8);
        ctx.lineTo(30, sy - 6);
        ctx.stroke();
      }
      ctx.restore();
    }

    ctx.restore();
  }

  // =========================================================================
  // RENDERING: HIGH-TECH HOLOGRAPHIC QUANTUM ARENA & KOF XV / SF6 SKEWED HUD
  // =========================================================================
  function renderArena(nowMs) {
    const ctx = arenaCtx;
    const W = arenaCanvas.width;
    const H = arenaCanvas.height;

    ctx.save();
    if (match.shakeFrames > 0) {
      const mag = match.shakeFrames * 0.72;
      ctx.translate((Math.random() - 0.5) * mag * 2, (Math.random() - 0.5) * mag * 2);
    }

    // 1. Deep Futuristic Quantum Cleanroom Sky & Backdrop
    const sky = ctx.createLinearGradient(0, 0, 0, GROUND_Y);
    sky.addColorStop(0, "#030611");
    sky.addColorStop(0.5, "#081126");
    sky.addColorStop(1, "#0f2042");
    ctx.fillStyle = sky;
    ctx.fillRect(0, 0, W, H);

    if (match.superBackdropFrames > 0) {
      ctx.fillStyle = "rgba(3, 5, 14, 0.65)";
      ctx.fillRect(0, 0, W, GROUND_Y);
    }

    // 2. Center Rotating Holographic Bloch / Wigner Astrolabe & Cryogenic Quantum Core
    ctx.save();
    ctx.translate(W * 0.5, 206);
    // Outer tech degree ring
    ctx.strokeStyle = "rgba(0, 246, 255, 0.14)";
    ctx.lineWidth = 1.5;
    ctx.beginPath();
    ctx.arc(0, 0, 128, 0, Math.PI * 2);
    ctx.stroke();

    ctx.save();
    ctx.rotate(nowMs * 0.0004);
    ctx.setLineDash([12, 8, 3, 8]);
    ctx.strokeStyle = "rgba(0, 246, 255, 0.24)";
    ctx.beginPath();
    ctx.arc(0, 0, 108, 0, Math.PI * 2);
    ctx.stroke();
    ctx.restore();

    ctx.save();
    ctx.rotate(-nowMs * 0.00065);
    ctx.setLineDash([22, 14]);
    ctx.strokeStyle = "rgba(255, 42, 133, 0.22)";
    ctx.beginPath();
    ctx.arc(0, 0, 84, 0, Math.PI * 2);
    ctx.stroke();
    // Squeezed Wigner Phase-Space Ellipse inside Astrolabe
    ctx.setLineDash([]);
    ctx.strokeStyle = "rgba(0, 246, 255, 0.18)";
    ctx.beginPath();
    ctx.ellipse(0, 0, 74, 28, 0.4, 0, Math.PI * 2);
    ctx.stroke();
    ctx.restore();

    // Side Quantum Cryo-Towers
    ctx.restore();
    for (const tx of [145, 330, 790, 975]) {
      ctx.fillStyle = "rgba(10, 20, 42, 0.55)";
      ctx.strokeStyle = "rgba(0, 246, 255, 0.12)";
      ctx.lineWidth = 1;
      ctx.fillRect(tx - 24, 92, 48, GROUND_Y - 92);
      ctx.strokeRect(tx - 24, 92, 48, GROUND_Y - 92);
      // Vertical laser conduit
      ctx.strokeStyle = tx < 560 ? "rgba(0, 246, 255, 0.24)" : "rgba(255, 42, 133, 0.22)";
      ctx.beginPath();
      ctx.moveTo(tx, 96);
      ctx.lineTo(tx, GROUND_Y);
      ctx.stroke();
    }

    // 3. 3D Perspective Laser-Etched Optical Breadboard Floor
    const floorGrad = ctx.createLinearGradient(0, GROUND_Y, 0, H);
    floorGrad.addColorStop(0, "#13274e");
    floorGrad.addColorStop(0.35, "#0a152e");
    floorGrad.addColorStop(1, "#040711");
    ctx.fillStyle = floorGrad;
    ctx.fillRect(0, GROUND_Y, W, H - GROUND_Y);

    // Horizon Neon Laser Line
    ctx.save();
    ctx.shadowColor = "#00f6ff";
    ctx.shadowBlur = 12;
    ctx.strokeStyle = "rgba(0, 246, 255, 0.65)";
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.moveTo(0, GROUND_Y);
    ctx.lineTo(W, GROUND_Y);
    ctx.stroke();
    ctx.restore();

    // Perspective Grid + Depth Lines
    ctx.strokeStyle = "rgba(0, 246, 255, 0.15)";
    ctx.lineWidth = 1;
    for (let gx = -240; gx <= W + 240; gx += 68) {
      ctx.beginPath();
      ctx.moveTo(W * 0.5 + (gx - W * 0.5) * 0.52, GROUND_Y);
      ctx.lineTo(gx, H);
      ctx.stroke();
    }
    for (const fy of [GROUND_Y + 14, GROUND_Y + 32, GROUND_Y + 54]) {
      ctx.beginPath();
      ctx.moveTo(0, fy);
      ctx.lineTo(W, fy);
      ctx.stroke();
    }

    // 4. Super Gaussian Beam Cannon Full-Stage Plasma Laser!
    if (match.beamFlashFrames > 0) {
      [p1, p2].forEach((f) => {
        if (f.state === "attack" && f.currentMove?.hit_level === "beam") {
          const bx = f.x + f.facing * 52;
          const by = f.y - 68;
          const endX = f.facing > 0 ? W : 0;
          const ratio = match.beamFlashFrames / 20;
          ctx.save();
          ctx.globalCompositeOperation = "lighter";
          ctx.shadowColor = f.palette.primary;
          ctx.shadowBlur = 34;

          ctx.strokeStyle = f.palette.secondary;
          ctx.lineWidth = 44 * ratio;
          ctx.beginPath();
          ctx.moveTo(bx, by);
          ctx.lineTo(endX, by);
          ctx.stroke();

          ctx.strokeStyle = f.palette.primary;
          ctx.lineWidth = 26 * ratio;
          ctx.beginPath();
          ctx.moveTo(bx, by);
          ctx.lineTo(endX, by);
          ctx.stroke();

          ctx.strokeStyle = "#ffffff";
          ctx.lineWidth = 11 * ratio;
          ctx.beginPath();
          ctx.moveTo(bx, by);
          ctx.lineTo(endX, by);
          ctx.stroke();

          // Muzzle Plasma Flare
          ctx.fillStyle = "#ffffff";
          ctx.beginPath();
          ctx.arc(bx, by, 24 * ratio, 0, Math.PI * 2);
          ctx.fill();
          ctx.restore();
        }
      });
    }

    // 5. Render Detailed Anatomical Fighters
    drawAnatomicalFighter(ctx, p1, nowMs);
    drawAnatomicalFighter(ctx, p2, nowMs);

    // 6. Squeezed-Vacuum Helical Plasma Projectiles
    for (const pr of match.projectiles) {
      ctx.save();
      ctx.globalCompositeOperation = "lighter";
      // Helical Comet Tail
      for (let t = 0; t < pr.trail.length; t++) {
        const pt = pr.trail[t];
        const frac = (t + 1) / pr.trail.length;
        ctx.fillStyle = pr.color;
        ctx.globalAlpha = frac * 0.35;
        ctx.beginPath();
        ctx.arc(pt.x, pt.y, pr.radius * frac * 0.85, 0, Math.PI * 2);
        ctx.fill();
      }
      ctx.globalAlpha = 1;
      ctx.translate(pr.x, pr.y);
      ctx.shadowColor = pr.color;
      ctx.shadowBlur = 22;

      // Outer phase-space ring
      ctx.strokeStyle = pr.color;
      ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.arc(0, 0, pr.radius * 1.25, 0, Math.PI * 2);
      ctx.stroke();

      // Rotating Squeezed Wigner Wavepacket Core
      ctx.rotate(nowMs * 0.015);
      ctx.fillStyle = pr.color;
      ctx.beginPath();
      ctx.ellipse(0, 0, pr.radius * 1.5, pr.radius * 0.62, 0, 0, Math.PI * 2);
      ctx.fill();
      ctx.fillStyle = "#ffffff";
      ctx.beginPath();
      ctx.ellipse(0, 0, pr.radius * 0.88, pr.radius * 0.32, 0, 0, Math.PI * 2);
      ctx.fill();
      ctx.restore();
    }

    // 7. Anime Starburst Hit-Sparks, Shockwaves & Particles
    for (const sw of match.shockwaves) {
      ctx.save();
      ctx.globalAlpha = sw.life / sw.maxLife;
      ctx.strokeStyle = sw.color;
      ctx.lineWidth = 2.5;
      ctx.beginPath();
      ctx.arc(sw.x, sw.y, sw.r, 0, Math.PI * 2);
      ctx.stroke();
      ctx.restore();
    }

    for (const hs of match.hitSparks) {
      ctx.save();
      const frac = hs.life / hs.maxLife;
      ctx.translate(hs.x, hs.y);
      ctx.rotate(hs.angle);
      ctx.globalCompositeOperation = "lighter";
      const rays = hs.heavy ? 8 : 6;
      const outer = (hs.heavy ? 46 : 30) * (1.15 - frac * 0.3);
      ctx.fillStyle = hs.color;
      ctx.beginPath();
      for (let i = 0; i < rays * 2; i++) {
        const rad = i % 2 === 0 ? outer : outer * 0.22;
        const a = (i * Math.PI) / rays;
        if (i === 0) ctx.moveTo(Math.cos(a) * rad, Math.sin(a) * rad);
        else ctx.lineTo(Math.cos(a) * rad, Math.sin(a) * rad);
      }
      ctx.closePath();
      ctx.fill();

      ctx.fillStyle = "#ffffff";
      ctx.beginPath();
      ctx.arc(0, 0, (hs.heavy ? 11 : 7) * frac, 0, Math.PI * 2);
      ctx.fill();
      ctx.restore();
    }

    for (const pt of match.particles) {
      ctx.globalAlpha = Math.max(0, pt.life / pt.maxLife);
      ctx.fillStyle = pt.color;
      ctx.beginPath();
      ctx.arc(pt.x, pt.y, pt.size * 0.55, 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.globalAlpha = 1;

    for (const ft of match.floatTexts) {
      ctx.save();
      ctx.globalAlpha = Math.min(1, ft.life / 18);
      ctx.font = "900 16px 'Segoe UI', 'Microsoft YaHei', sans-serif";
      ctx.textAlign = "center";
      ctx.lineWidth = 3.5;
      ctx.strokeStyle = "rgba(4, 7, 18, 0.92)";
      ctx.strokeText(ft.text, ft.x, ft.y);
      ctx.fillStyle = ft.color;
      ctx.fillText(ft.text, ft.x, ft.y);
      ctx.restore();
    }

    // 8. KOF XV / SF6 Skewed Holographic HUD + Fighter Portraits
    drawHUD(ctx, W, H, nowMs);
    ctx.restore();
  }

  function drawFighterPortrait(ctx, x, y, size, fighter, flipX) {
    const pal = fighter.palette;
    ctx.save();
    // Hex-chamfered portrait frame
    ctx.beginPath();
    ctx.moveTo(x + 10, y);
    ctx.lineTo(x + size, y);
    ctx.lineTo(x + size, y + size - 10);
    ctx.lineTo(x + size - 10, y + size);
    ctx.lineTo(x, y + size);
    ctx.lineTo(x, y + 10);
    ctx.closePath();

    const bg = ctx.createLinearGradient(x, y, x + size, y + size);
    bg.addColorStop(0, "rgba(10, 20, 44, 0.95)");
    bg.addColorStop(1, pal.isBoss ? "rgba(68, 16, 62, 0.85)" : "rgba(10, 56, 92, 0.85)");
    ctx.fillStyle = bg;
    ctx.fill();

    ctx.save();
    ctx.clip();
    ctx.translate(x + size * 0.5, y + size * 0.66);
    if (flipX) ctx.scale(-1, 1);

    // Shoulders / Collar in Portrait
    ctx.fillStyle = pal.jacket;
    ctx.beginPath();
    ctx.moveTo(-26, 22);
    ctx.lineTo(-18, 4);
    ctx.lineTo(18, 6);
    ctx.lineTo(24, 22);
    ctx.closePath();
    ctx.fill();
    ctx.strokeStyle = pal.trim;
    ctx.lineWidth = 2.4;
    ctx.stroke();

    // Face Bust
    ctx.fillStyle = pal.skin;
    ctx.beginPath();
    ctx.moveTo(-11, -18);
    ctx.lineTo(12, -18);
    ctx.lineTo(14, -4);
    ctx.lineTo(11, 7);
    ctx.lineTo(2, 11);
    ctx.lineTo(-10, 6);
    ctx.closePath();
    ctx.fill();

    if (!pal.isBoss) {
      ctx.fillStyle = pal.trim;
      ctx.fillRect(-12, -17, 25, 5);
    }

    // Glowing Eye
    ctx.fillStyle = "#050811";
    ctx.fillRect(3, -10, 8, 2.2);
    ctx.fillStyle = pal.primary;
    ctx.shadowColor = pal.primary;
    ctx.shadowBlur = 8;
    ctx.fillRect(4, -7.2, 5.5, 3);
    ctx.shadowBlur = 0;

    // Anime Spiky Hair in Portrait
    ctx.fillStyle = pal.hair;
    ctx.strokeStyle = pal.hairTip;
    ctx.lineWidth = 1.2;
    ctx.beginPath();
    if (!pal.isBoss) {
      ctx.moveTo(-14, -14);
      ctx.lineTo(-22, -24);
      ctx.lineTo(-11, -23);
      ctx.lineTo(-14, -33);
      ctx.lineTo(-2, -26);
      ctx.lineTo(5, -34);
      ctx.lineTo(10, -24);
      ctx.lineTo(19, -26);
      ctx.lineTo(14, -13);
    } else {
      ctx.moveTo(12, -15);
      ctx.lineTo(17, -25);
      ctx.lineTo(5, -24);
      ctx.lineTo(2, -35);
      ctx.lineTo(-8, -25);
      ctx.lineTo(-20, -32);
      ctx.lineTo(-14, -19);
      ctx.lineTo(-24, -18);
      ctx.lineTo(-13, -7);
    }
    ctx.closePath();
    ctx.fill();
    ctx.stroke();
    ctx.restore();

    // Holographic Border
    ctx.strokeStyle = pal.primary;
    ctx.lineWidth = 2;
    ctx.stroke();
    ctx.restore();
  }

  function drawSkewedBar(ctx, x, y, w, h, skew, pct, trailPct, gradColors, borderCol, alignRight) {
    ctx.save();
    ctx.transform(1, 0, skew, 1, 0, 0);
    const sx = x - y * skew;

    ctx.fillStyle = "rgba(5, 10, 22, 0.88)";
    ctx.strokeStyle = borderCol;
    ctx.lineWidth = 2;
    ctx.fillRect(sx, y, w, h);

    const trailW = Math.max(0, Math.min(1, trailPct)) * (w - 4);
    const fillW = Math.max(0, Math.min(1, pct)) * (w - 4);

    // Delayed Red Damage Bar
    ctx.fillStyle = "#ff2e4c";
    if (alignRight) {
      ctx.fillRect(sx + w - 2 - trailW, y + 2, trailW, h - 4);
    } else {
      ctx.fillRect(sx + 2, y + 2, trailW, h - 4);
    }

    // Active Gradient Health/Energy Fill
    const grad = ctx.createLinearGradient(sx, 0, sx + w, 0);
    grad.addColorStop(0, gradColors[0]);
    grad.addColorStop(1, gradColors[1]);
    ctx.fillStyle = grad;
    if (alignRight) {
      ctx.fillRect(sx + w - 2 - fillW, y + 2, fillW, h - 4);
      if (fillW > 2) {
        ctx.fillStyle = "#ffffff";
        ctx.fillRect(sx + w - 2 - fillW, y + 2, 3, h - 4);
      }
    } else {
      ctx.fillRect(sx + 2, y + 2, fillW, h - 4);
      if (fillW > 2) {
        ctx.fillStyle = "#ffffff";
        ctx.fillRect(sx + 2 + fillW - 3, y + 2, 3, h - 4);
      }
    }

    // 10% Segmented Sci-Fi Tick Marks
    ctx.strokeStyle = "rgba(4, 8, 18, 0.55)";
    ctx.lineWidth = 1.2;
    for (let s = 1; s < 10; s++) {
      const tx = sx + (w * s) / 10;
      ctx.beginPath();
      ctx.moveTo(tx, y + 2);
      ctx.lineTo(tx, y + h - 2);
      ctx.stroke();
    }

    ctx.strokeStyle = borderCol;
    ctx.lineWidth = 1.8;
    ctx.strokeRect(sx, y, w, h);
    ctx.restore();
  }

  function drawHUD(ctx, W, H, nowMs) {
    // Portraits
    drawFighterPortrait(ctx, 20, 14, 56, p1, false);
    drawFighterPortrait(ctx, W - 76, 14, 56, p2, true);

    // Skewed KOF XV Health Bars
    const barW = 412;
    const barH = 22;
    const topY = 20;

    drawSkewedBar(
      ctx, 88, topY, barW, barH, -0.32,
      p1.hp / 100, p1.trailHp / 100,
      ["#0066ff", "#00f6ff"],
      p1.hp < 25 && Math.floor(nowMs / 180) % 2 === 0 ? "#ff3b5c" : "rgba(0, 246, 255, 0.75)",
      true
    );

    drawSkewedBar(
      ctx, W - 88 - barW, topY, barW, barH, 0.32,
      p2.hp / 100, p2.trailHp / 100,
      ["#ff2a85", "#b36bff"],
      p2.hp < 25 && Math.floor(nowMs / 180) % 2 === 0 ? "#ff3b5c" : "rgba(255, 42, 133, 0.75)",
      false
    );

    // Fighter Names & Round Win Crystals
    ctx.font = "800 12.5px 'Segoe UI', 'Microsoft YaHei', sans-serif";
    ctx.fillStyle = "#eaf3ff";
    ctx.textAlign = "left";
    ctx.fillText(`${p1.name}   ${"◆".repeat(match.p1Wins)}`, 88, topY + 40);
    ctx.textAlign = "right";
    ctx.fillText(`${"◆".repeat(match.p2Wins)}   ${p2.name}`, W - 88, topY + 40);

    // Center Holographic Hexagonal Timer Module
    ctx.save();
    ctx.translate(W * 0.5, 36);
    ctx.fillStyle = "rgba(6, 12, 26, 0.94)";
    ctx.strokeStyle = "rgba(255, 190, 46, 0.8)";
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.moveTo(-36, -22);
    ctx.lineTo(36, -22);
    ctx.lineTo(44, 0);
    ctx.lineTo(34, 22);
    ctx.lineTo(-34, 22);
    ctx.lineTo(-44, 0);
    ctx.closePath();
    ctx.fill();
    ctx.stroke();

    ctx.font = "700 8.5px 'Cascadia Mono', monospace";
    ctx.fillStyle = "#889ec7";
    ctx.textAlign = "center";
    ctx.fillText(`ROUND ${match.round}`, 0, -9);

    ctx.font = "900 24px 'Cascadia Mono', Consolas, monospace";
    ctx.fillStyle = match.timer <= 15 ? "#ff3b5c" : "#ffbe2e";
    ctx.fillText(String(match.timer).padStart(2, "0"), 0, 14);
    ctx.restore();

    // Bottom Skewed MAX Photon Overdrive Gauges
    const eW = 285, eH = 13, eY = H - 25;
    drawSkewedBar(
      ctx, 32, eY, eW, eH, -0.3,
      p1.energy / 100, p1.energy / 100,
      p1.energy >= 30 ? ["#00a2ff", "#00f6ff"] : ["#1d4ed8", "#38bdf8"],
      "rgba(0, 246, 255, 0.65)", false
    );
    ctx.font = "800 10.5px 'Cascadia Mono', monospace";
    ctx.fillStyle = p1.energy >= 30 ? "#00f6ff" : "#93c5fd";
    ctx.textAlign = "left";
    ctx.fillText(
      `PHOTON OVERDRIVE ${Math.round(p1.energy)}% ${p1.energy >= 30 ? "[MAX READY]" : ""}`,
      32, eY - 5
    );

    drawSkewedBar(
      ctx, W - 32 - eW, eY, eW, eH, 0.3,
      p2.energy / 100, p2.energy / 100,
      p2.energy >= 30 ? ["#ff2a85", "#ffbe2e"] : ["#7e22ce", "#d946ef"],
      "rgba(255, 42, 133, 0.65)", true
    );
    ctx.fillStyle = p2.energy >= 30 ? "#ff8cc6" : "#e9d5ff";
    ctx.textAlign = "right";
    ctx.fillText(
      `${p2.energy >= 30 ? "[MAX READY] " : ""}GBS PHOTON GAUGE ${Math.round(p2.energy)}%`,
      W - 32, eY - 5
    );

    // Stylish Arcade Combo Counters
    if (p1.comboCount >= 2) {
      ctx.save();
      ctx.font = "italic 900 26px 'Segoe UI', sans-serif";
      ctx.fillStyle = "#00f6ff";
      ctx.shadowColor = "#00f6ff";
      ctx.shadowBlur = 12;
      ctx.textAlign = "left";
      ctx.fillText(`${p1.comboCount} HITS`, 34, 114);
      ctx.font = "800 11px 'Cascadia Mono', monospace";
      ctx.fillStyle = "#ffffff";
      ctx.fillText("QUANTUM RUSH COMBO!", 36, 130);
      ctx.restore();
    }
    if (p2.comboCount >= 2) {
      ctx.save();
      ctx.font = "italic 900 26px 'Segoe UI', sans-serif";
      ctx.fillStyle = "#ff2a85";
      ctx.shadowColor = "#ff2a85";
      ctx.shadowBlur = 12;
      ctx.textAlign = "right";
      ctx.fillText(`${p2.comboCount} HITS`, W - 34, 114);
      ctx.font = "800 11px 'Cascadia Mono', monospace";
      ctx.fillStyle = "#ffffff";
      ctx.fillText("GBS ENTANGLED COMBO!", W - 36, 130);
      ctx.restore();
    }

    if (match.koBannerTimer > 0) {
      ctx.fillStyle = "rgba(4, 8, 20, 0.78)";
      ctx.fillRect(0, H * 0.5 - 48, W, 96);
      ctx.strokeStyle = "#ffbe2e";
      ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.moveTo(0, H * 0.5 - 48);
      ctx.lineTo(W, H * 0.5 - 48);
      ctx.moveTo(0, H * 0.5 + 48);
      ctx.lineTo(W, H * 0.5 + 48);
      ctx.stroke();

      ctx.font = "italic 900 36px 'Segoe UI', 'Microsoft YaHei', sans-serif";
      ctx.fillStyle = "#ffbe2e";
      ctx.shadowColor = "#ffbe2e";
      ctx.shadowBlur = 18;
      ctx.textAlign = "center";
      ctx.fillText(match.koText, W * 0.5, H * 0.5 + 12);
      ctx.shadowBlur = 0;
    } else if (app.paused) {
      ctx.fillStyle = "rgba(4, 8, 20, 0.68)";
      ctx.fillRect(0, H * 0.5 - 36, W, 72);
      ctx.font = "bold 24px 'Segoe UI', 'Microsoft YaHei', sans-serif";
      ctx.fillStyle = "#00f6ff";
      ctx.textAlign = "center";
      ctx.fillText("SYSTEM PAUSED // 可在右侧实时重构压缩源与 MZI 分束芯片", W * 0.5, H * 0.5 + 9);
    }
  }

  // =========================================================================
  // RENDERING: Si3N4 INTEGRATED PHOTONIC GBS CHIP & 8×SNSPD DETECTOR ARRAY
  // =========================================================================
  function renderOpticsSchematic(nowMs) {
    const ctx = opticsCtx;
    const W = opticsCanvas.width;
    const H = opticsCanvas.height;
    const target = app.inspectTarget;
    const stats = app.bench[target];

    // Silicon-Nitride Chip Die Background + Micro-Grid
    const bg = ctx.createLinearGradient(0, 0, W, H);
    bg.addColorStop(0, "#040814");
    bg.addColorStop(0.5, "#071024");
    bg.addColorStop(1, "#050a18");
    ctx.fillStyle = bg;
    ctx.fillRect(0, 0, W, H);

    ctx.strokeStyle = "rgba(0, 246, 255, 0.04)";
    ctx.lineWidth = 1;
    for (let gx = 0; gx < W; gx += 28) {
      ctx.beginPath();
      ctx.moveTo(gx, 0);
      ctx.lineTo(gx, H);
      ctx.stroke();
    }
    for (let gy = 0; gy < H; gy += 28) {
      ctx.beginPath();
      ctx.moveTo(0, gy);
      ctx.lineTo(W, gy);
      ctx.stroke();
    }

    if (!stats) return;

    const cfg = stats.config;
    const clickProbs = stats.detector_click_probs;
    const bunching = stats.port_bunching;
    const anim = app.pulseAnim[target];
    const latestClicks = anim.clicks || [0, 0, 0, 0, 0, 0, 0, 0];
    const themeCol = target === "p1" ? "#00f6ff" : "#ff2a85";

    const wireY = [56, 124, 192, 260];
    const srcX = 95;
    const layerX = [258, 368, 478, 588];
    const splitX = 716;
    const detX = 874;

    // Chip Zone Technical Headers
    ctx.font = "800 11px 'Segoe UI', 'Microsoft YaHei', sans-serif";
    ctx.fillStyle = "#7693c8";
    ctx.textAlign = "center";
    ctx.fillText("① 压缩真空源 S(r,φ)|0⟩", srcX, 20);
    ctx.fillText("② 四模可编程 MZI 分束干涉网格 U(4)", 424, 20);
    ctx.fillText("③ 1:2 分束器 (50:50)", splitX, 20);
    ctx.fillText("④ 超导纳米线单光子探测器 (8×SNSPD)", 984, 20);

    // Chip Photonic Waveguides (Double-layered etched waveguide look)
    for (let m = 0; m < 4; m++) {
      const r = cfg.squeezing_r[m];
      ctx.strokeStyle = "rgba(0, 246, 255, 0.14)";
      ctx.lineWidth = 5;
      ctx.beginPath();
      ctx.moveTo(srcX + 68, wireY[m]);
      ctx.lineTo(splitX, wireY[m]);
      ctx.stroke();

      ctx.strokeStyle = r > 0.15 ? "rgba(0, 246, 255, 0.48)" : "rgba(94, 168, 255, 0.25)";
      ctx.lineWidth = 1.8;
      ctx.beginPath();
      ctx.moveTo(srcX + 68, wireY[m]);
      ctx.lineTo(splitX, wireY[m]);
      ctx.stroke();
    }

    // 6 Clements MZI Beam Splitters
    const bsSpecs = [
      { idx: 0, a: 0, b: 1, x: layerX[0], name: "MZI₁" },
      { idx: 1, a: 2, b: 3, x: layerX[0], name: "MZI₂" },
      { idx: 2, a: 1, b: 2, x: layerX[1], name: "MZI₃" },
      { idx: 3, a: 0, b: 1, x: layerX[2], name: "MZI₄" },
      { idx: 4, a: 2, b: 3, x: layerX[2], name: "MZI₅" },
      { idx: 5, a: 1, b: 2, x: layerX[3], name: "MZI₆" },
    ];

    for (const bs of bsSpecs) {
      const ya = wireY[bs.a], yb = wireY[bs.b], ym = (ya + yb) * 0.5;
      const refl = Math.sin(cfg.bs_theta[bs.idx]) ** 2;

      // Smooth S-bend directional coupler waveguides!
      ctx.strokeStyle = `rgba(0, 246, 255, ${0.2 + refl * 0.72})`;
      ctx.lineWidth = 2.2;
      ctx.beginPath();
      ctx.moveTo(bs.x - 34, ya);
      ctx.bezierCurveTo(bs.x - 14, ya, bs.x - 16, ym - 4, bs.x, ym);
      ctx.bezierCurveTo(bs.x + 16, ym - 4, bs.x + 14, ya, bs.x + 34, ya);
      ctx.moveTo(bs.x - 34, yb);
      ctx.bezierCurveTo(bs.x - 14, yb, bs.x - 16, ym + 4, bs.x, ym);
      ctx.bezierCurveTo(bs.x + 16, ym + 4, bs.x + 14, yb, bs.x + 34, yb);
      ctx.stroke();

      // Thermo-Optic Phase Coupler Chip Node
      ctx.fillStyle = "#0b162f";
      ctx.strokeStyle = refl > 0.05 ? "#00f6ff" : "#344973";
      ctx.lineWidth = 1.6;
      ctx.beginPath();
      ctx.roundRect(bs.x - 19, ym - 12, 38, 24, 4);
      ctx.fill();
      ctx.stroke();

      // Mini reflectivity bar inside MZI node
      ctx.fillStyle = "rgba(0, 246, 255, 0.22)";
      ctx.fillRect(bs.x - 15, ym + 5, 30 * refl, 3.5);
      ctx.fillStyle = "#00f6ff";
      ctx.fillRect(bs.x - 15, ym + 5, 30 * refl, 2);

      ctx.font = "bold 9.5px 'Cascadia Mono', monospace";
      ctx.fillStyle = "#e2eeff";
      ctx.textAlign = "center";
      ctx.fillText(`${bs.name}`, bs.x, ym + 1);
      ctx.fillStyle = refl > 0.05 ? "#00f6ff" : "#6f86b5";
      ctx.fillText(`R=${Math.round(refl * 100)}%`, bs.x, ym + 24);
    }

    // 4 Squeezed Vacuum Input Sources with Wigner Phase-Space Scopes
    for (let m = 0; m < 4; m++) {
      const y = wireY[m];
      const r = cfg.squeezing_r[m];
      const phi = cfg.squeezing_phi[m];

      ctx.fillStyle = "rgba(10, 20, 42, 0.95)";
      ctx.strokeStyle = r > 0.85 ? "#ffbe2e" : "rgba(0, 246, 255, 0.6)";
      ctx.lineWidth = 1.5;
      ctx.beginPath();
      ctx.roundRect(14, y - 24, 148, 48, 6);
      ctx.fill();
      ctx.stroke();

      // Phase-Space X/P Crosshair Scope
      const sx = 42;
      ctx.strokeStyle = "rgba(94, 168, 255, 0.22)";
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.arc(sx, y, 18, 0, Math.PI * 2);
      ctx.moveTo(sx - 18, y);
      ctx.lineTo(sx + 18, y);
      ctx.moveTo(sx, y - 18);
      ctx.lineTo(sx, y + 18);
      ctx.stroke();

      ctx.save();
      ctx.translate(sx, y);
      ctx.rotate(phi * 0.5);
      const major = Math.min(18, 7.5 * Math.exp(r * 0.72));
      const minor = Math.max(2.4, 7.5 * Math.exp(-r * 0.72));
      ctx.fillStyle = r > 0.85 ? "rgba(255, 190, 46, 0.3)" : "rgba(0, 246, 255, 0.32)";
      ctx.strokeStyle = r > 0.85 ? "#ffbe2e" : "#00f6ff";
      ctx.lineWidth = 1.5;
      ctx.beginPath();
      ctx.ellipse(0, 0, major, minor, 0, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();
      ctx.restore();

      ctx.textAlign = "left";
      ctx.font = "800 11.5px 'Cascadia Mono', monospace";
      ctx.fillStyle = "#eef5ff";
      ctx.fillText(`Q${m + 1} r=${r.toFixed(2)}`, 68, y - 4);
      ctx.font = "10.5px 'Cascadia Mono', monospace";
      ctx.fillStyle = "#889ec7";
      ctx.fillText(`⟨n⟩=${(Math.sinh(r) ** 2).toFixed(2)}`, 68, y + 13);
    }

    // Four 1-to-2 Splitters & 8 Cryogenic SNSPD Single-Photon Detectors
    const portLabels = [
      ["D1-1 前进攻击", "D1-2 出拳"],
      ["D2-1 后退防守", "D2-2 出腿"],
      ["D3-1 上跳", "D3-2 防守"],
      ["D4-1 下蹲", "D4-2 角色特殊技能"],
    ];

    for (let k = 0; k < 4; k++) {
      const y = wireY[k], yTop = y - 16, yBot = y + 16;
      const click1 = latestClicks[k] === 1;
      const click2 = latestClicks[k + 4] === 1;
      const bothClicked = click1 && click2 && anim.t < 0.95;

      ctx.strokeStyle = click1 ? "#00f6ff" : "rgba(94, 168, 255, 0.34)";
      ctx.lineWidth = click1 ? 2.6 : 1.6;
      ctx.beginPath();
      ctx.moveTo(splitX, y);
      ctx.bezierCurveTo(splitX + 24, y, splitX + 24, yTop, splitX + 48, yTop);
      ctx.lineTo(detX, yTop);
      ctx.stroke();

      ctx.strokeStyle = click2 ? "#ff2a85" : "rgba(94, 168, 255, 0.34)";
      ctx.lineWidth = click2 ? 2.6 : 1.6;
      ctx.beginPath();
      ctx.moveTo(splitX, y);
      ctx.bezierCurveTo(splitX + 24, y, splitX + 24, yBot, splitX + 48, yBot);
      ctx.lineTo(detX, yBot);
      ctx.stroke();

      // 50:50 Y-Splitter Node
      ctx.fillStyle = bothClicked ? "#ffbe2e" : "#101e3c";
      ctx.strokeStyle = bothClicked ? "#ffffff" : "#00f6ff";
      ctx.lineWidth = 1.6;
      ctx.beginPath();
      ctx.arc(splitX, y, 11.5, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();

      ctx.font = "800 9px 'Cascadia Mono', monospace";
      ctx.fillStyle = bothClicked ? "#040814" : "#e2eeff";
      ctx.textAlign = "center";
      ctx.fillText("50:50", splitX, y + 3);

      const bInfo = bunching[k];
      ctx.font = "10px 'Cascadia Mono', monospace";
      ctx.fillStyle = bothClicked ? "#ffbe2e" : "#889ec7";
      ctx.textAlign = "left";
      ctx.fillText(
        `端${k + 1} 聚束:${(bInfo.coincidence_prob * 100).toFixed(1)}% g²=${bInfo.bunching_ratio.toFixed(1)}`,
        splitX + 48, y + 3.5
      );

      drawDetectorPill(ctx, detX, yTop, portLabels[k][0], clickProbs[k], click1 && anim.t < 0.92, "#00f6ff");
      drawDetectorPill(ctx, detX, yBot, portLabels[k][1], clickProbs[k + 4], click2 && anim.t < 0.92, "#ff2a85");

      if (bothClicked) {
        ctx.save();
        ctx.shadowColor = "#ffbe2e";
        ctx.shadowBlur = 10;
        ctx.strokeStyle = "#ffbe2e";
        ctx.lineWidth = 2.5;
        ctx.beginPath();
        ctx.moveTo(detX + 224, yTop);
        ctx.lineTo(detX + 235, yTop);
        ctx.lineTo(detX + 235, yBot);
        ctx.lineTo(detX + 224, yBot);
        ctx.stroke();
        ctx.restore();
      }
    }

    // Animated Laser Photon Wavepackets Racing Through On-Chip Waveguides
    if (anim.t < 1.0) {
      const px = (srcX + 68) + anim.t * (detX - srcX - 68);
      for (let m = 0; m < 4; m++) {
        if (cfg.squeezing_r[m] < 0.05) continue;
        const py = wireY[m];
        ctx.save();
        ctx.globalCompositeOperation = "lighter";
        ctx.fillStyle = themeCol;
        ctx.shadowColor = themeCol;
        ctx.shadowBlur = 16;
        if (px < splitX) {
          ctx.beginPath();
          ctx.ellipse(px, py, 9, 4, 0, 0, Math.PI * 2);
          ctx.fill();
          ctx.fillStyle = "#ffffff";
          ctx.beginPath();
          ctx.arc(px, py, 3, 0, Math.PI * 2);
          ctx.fill();
        } else {
          if (latestClicks[m]) {
            ctx.beginPath();
            ctx.arc(px, py - 16, 5.5, 0, Math.PI * 2);
            ctx.fill();
          }
          if (latestClicks[m + 4]) {
            ctx.beginPath();
            ctx.arc(px, py + 16, 5.5, 0, Math.PI * 2);
            ctx.fill();
          }
        }
        ctx.restore();
      }
      anim.t = Math.min(1.0, anim.t + 0.048);
    }
  }

  function drawDetectorPill(ctx, x, y, label, prob, fired, accentColor) {
    const w = 222, h = 25;
    ctx.save();
    if (fired) {
      ctx.shadowColor = accentColor;
      ctx.shadowBlur = 16;
      ctx.fillStyle = accentColor === "#00f6ff" ? "rgba(0, 246, 255, 0.26)" : "rgba(255, 42, 133, 0.28)";
      ctx.strokeStyle = accentColor;
      ctx.lineWidth = 2;
    } else {
      ctx.fillStyle = "rgba(9, 17, 36, 0.94)";
      ctx.strokeStyle = "rgba(94, 168, 255, 0.24)";
      ctx.lineWidth = 1.2;
    }

    // Chamfered SNSPD Module Pill
    ctx.beginPath();
    ctx.moveTo(x + 5, y - h * 0.5);
    ctx.lineTo(x + w, y - h * 0.5);
    ctx.lineTo(x + w, y + h * 0.5 - 5);
    ctx.lineTo(x + w - 5, y + h * 0.5);
    ctx.lineTo(x, y + h * 0.5);
    ctx.lineTo(x, y - h * 0.5 + 5);
    ctx.closePath();
    ctx.fill();
    ctx.stroke();

    // Probability fill bar background inside detector
    ctx.fillStyle = accentColor === "#00f6ff" ? "rgba(0, 246, 255, 0.09)" : "rgba(255, 42, 133, 0.09)";
    ctx.fillRect(x + 2, y - h * 0.5 + 2, Math.min(w - 4, (w - 4) * prob), h - 4);

    // Status LED
    ctx.fillStyle = fired ? "#ffffff" : accentColor;
    ctx.globalAlpha = fired ? 1.0 : 0.45;
    ctx.beginPath();
    ctx.arc(x + 12, y, 4.2, 0, Math.PI * 2);
    ctx.fill();
    ctx.globalAlpha = 1.0;

    ctx.font = "700 11.5px 'Segoe UI', 'Microsoft YaHei', sans-serif";
    ctx.fillStyle = fired ? "#ffffff" : "#d8e6ff";
    ctx.textAlign = "left";
    ctx.fillText(label, x + 22, y + 4);

    ctx.font = "700 11px 'Cascadia Mono', monospace";
    ctx.fillStyle = fired ? "#ffbe2e" : "#8ba3cf";
    ctx.textAlign = "right";
    ctx.fillText(`${(prob * 100).toFixed(1)}%`, x + w - 8, y + 4);
    ctx.restore();
  }

  // =========================================================================
  // UI CONTROLS, SLIDERS, PRESETS & TELEMETRY
  // =========================================================================
  function buildControlsUI() {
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
      if (btn && btn.dataset.preset) applyPreset(app.inspectTarget, btn.dataset.preset);
    };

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

    const detGrid = document.getElementById("manualDetectorsGrid");
    detGrid.innerHTML = "";
    app.detectors.forEach((d, idx) => {
      const btn = document.createElement("button");
      btn.type = "button";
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
    const box = document.getElementById("manualDecodedBox");
    const bitsStr = app.manualTestBits.slice(0, 4).join("") + " | " + app.manualTestBits.slice(4, 8).join("");
    box.innerHTML = `
      <div style="display:flex;align-items:center;justify-content:space-between;gap:6px;flex-wrap:wrap">
        <span>样本 <code>[${bitsStr}]</code> → <span class="kof-cmd">${decoded.kof_notation}</span> <strong>${decoded.name_zh}</strong>
        ${decoded.damage > 0 ? `<span style="color:#ffbe2e"> (伤害 ${decoded.damage})</span>` : ""}</span>
        <button type="button" class="btn btn-small" id="fireDecodedTestBtn">▶ 演练此招</button>
      </div>
      <div style="color:#889ec7;font-size:11px;margin-top:3px">${decoded.quantum_tag}</div>
    `;
    const fireBtn = document.getElementById("fireDecodedTestBtn");
    if (fireBtn) {
      fireBtn.onclick = () => {
        sfx.ensure();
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

    r.forEach((v, m) => (document.getElementById(`val_r_${m}`).textContent = v.toFixed(2)));
    th.forEach((v, b) => (document.getElementById(`val_bs_${b}`).textContent = v.toFixed(2)));
    document.getElementById("val_phi2").textContent = phi[2].toFixed(2);
    document.getElementById("val_eta").textContent = eta.toFixed(2);

    app.activePreset[target] = null;
    highlightActivePreset();

    const newCfg = { squeezing_r: r, squeezing_phi: phi, bs_theta: th, bs_varphi: cur.bs_varphi, eta };

    if (LOCAL_ENGINE) {
      const dev = target === "p1" ? localP1Device : localP2Device;
      app.bench[target] = dev.configure(newCfg);
      renderProbabilityPanel(target);
      return;
    }

    clearTimeout(sliderDebounce);
    sliderDebounce = setTimeout(async () => {
      const res = await apiPost("/api/configure", { fighter: target, config: newCfg });
      if (res && res.analytics) {
        app.bench[target] = res.analytics;
        renderProbabilityPanel(target);
      }
    }, 45);
  }

  async function applyPreset(target, presetId) {
    if (!app.presets[presetId]) return;
    if (target === "p2" && presetId !== "balanced_kof" && app.adaptiveAi) {
      app.adaptiveAi = false;
      document.getElementById("adaptiveAiToggle").checked = false;
    }

    let analytics;
    if (LOCAL_ENGINE) {
      const dev = target === "p1" ? localP1Device : localP2Device;
      analytics = dev.configure(app.presets[presetId].config);
    } else {
      const res = await apiPost("/api/configure", { fighter: target, preset: presetId });
      analytics = res?.analytics;
    }

    if (analytics) {
      app.bench[target] = analytics;
      app.activePreset[target] = presetId;
      if (app.inspectTarget === target) {
        syncSlidersToConfig(analytics.config);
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
      target === "p1" ? "调节: P1 玩家芯片" : "调节: P2 人机芯片";

    const order = ["combo", "attack", "special", "guard", "move", "idle", "overload"];
    document.getElementById("categoryBars").innerHTML = order
      .map((cat) => {
        const meta = CATEGORY_META[cat];
        const pct = (stats.category_probs[cat] || 0) * 100;
        return `
          <div class="prob-row">
            <span style="color:${meta.color};font-weight:700">${meta.label}</span>
            <div class="prob-track">
              <div class="prob-fill" style="width:${Math.min(100, pct)}%;background:${meta.color};color:${meta.color}"></div>
            </div>
            <span class="prob-pct">${pct.toFixed(1)}%</span>
          </div>
        `;
      })
      .join("");

    document.getElementById("topMovesList").innerHTML = stats.top_moves
      .slice(0, 5)
      .map(
        (m) => `
        <div class="top-move-item">
          <span><code>${m.kof_notation}</code>${m.name_zh}</span>
          <strong style="font-family:var(--font-mono);color:#eef5ff">${(m.prob * 100).toFixed(1)}%</strong>
        </div>
      `
      )
      .join("");
  }

  function updateTelemetryUI(target, tacticLabel) {
    const shot = app.latestShot[target];
    if (tacticLabel) document.getElementById("liveTacticBanner").textContent = tacticLabel;
    if (!shot) return;

    const g1 = shot.clicks.slice(0, 4).join(" ");
    const g2 = shot.clicks.slice(4, 8).join(" ");
    document.getElementById("latestBitsDisplay").textContent =
      `${target.toUpperCase()} SNSPD样本: [${g1} | ${g2}]`;
    document.querySelector("#latestMoveDisplay .kof-cmd").textContent = shot.kof_notation;
    document.getElementById("latestMoveName").textContent = shot.name_zh;
    document.getElementById("latestSampleProb").textContent =
      `P = ${(shot.sample_prob * 100).toFixed(2)}%`;
    document.getElementById("latestQuantumTag").textContent = shot.quantum_tag;

    document.getElementById("shotHistory").innerHTML = app.shotLog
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

  function bindEvents() {
    document.querySelectorAll("#modeSwitch .seg-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        sfx.ensure();
        document.querySelectorAll("#modeSwitch .seg-btn").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        app.mode = btn.dataset.mode;
        document.getElementById("humanControlsBar").style.display =
          app.mode === "human_vs_gbs" ? "flex" : "none";
        setInspectTarget(app.mode === "gbs_vs_gbs" ? "p1" : "p2");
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

    const soundBtn = document.getElementById("soundToggleBtn");
    if (soundBtn) {
      soundBtn.addEventListener("click", () => {
        sfx.enabled = !sfx.enabled;
        soundBtn.textContent = sfx.enabled ? "🔊 音效" : "🔇 静音";
        if (sfx.enabled) sfx.guard();
      });
    }

    document.getElementById("pauseBtn").addEventListener("click", (e) => {
      app.paused = !app.paused;
      e.target.textContent = app.paused ? "▶ 继续对战" : "⏸ 暂停";
    });

    document.getElementById("resetMatchBtn").addEventListener("click", () => resetRound(true));
    document.getElementById("manualPulseBtn").addEventListener("click", () => {
      sfx.ensure();
      triggerGBSSample(app.inspectTarget, true);
    });

    document.querySelectorAll(".pad-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        sfx.ensure();
        if (app.mode !== "human_vs_gbs" || match.koBannerTimer > 0) return;
        const found = app.actionTable.find((a) => a.action_id === btn.dataset.act);
        if (found) executeFighterAction(p1, p2, found, false);
      });
    });
  }

  let lastFrameMs = performance.now();
  function gameLoop(nowMs) {
    const dt = Math.min(50, nowMs - lastFrameMs);
    lastFrameMs = nowMs;

    if (!app.paused) {
      if (match.beamFlashFrames > 0) match.beamFlashFrames--;
      if (match.superBackdropFrames > 0) match.superBackdropFrames--;
      if (match.shakeFrames > 0) match.shakeFrames--;

      if (match.hitstopFrames > 0) {
        match.hitstopFrames--;
      } else if (match.koBannerTimer > 0) {
        match.koBannerTimer--;
        updateProjectilesAndFX();
        if (match.koBannerTimer === 0) resetRound(false);
      } else {
        match.timerAccumMs += dt;
        if (match.timerAccumMs >= 1000) {
          match.timerAccumMs -= 1000;
          if (match.timer > 0) {
            match.timer--;
            if (match.timer === 0) triggerKO(p1.hp >= p2.hp ? p1 : p2);
          }
        }

        if (nowMs - match.lastSampleTime.p2 >= app.sampleIntervalMs) {
          match.lastSampleTime.p2 = nowMs;
          triggerGBSSample("p2");
        }
        if (app.mode === "gbs_vs_gbs" && nowMs - match.lastSampleTime.p1 >= app.sampleIntervalMs) {
          match.lastSampleTime.p1 = nowMs + 90;
          triggerGBSSample("p1");
        }

        updateFighterPhysics(p1, p2, app.mode === "human_vs_gbs", nowMs);
        updateFighterPhysics(p2, p1, false, nowMs);
        resolveFighterCollisionAndFacing();
        updateProjectilesAndFX();
      }
    }

    renderArena(nowMs);
    renderOpticsSchematic(nowMs);
    requestAnimationFrame(gameLoop);
  }

  async function init() {
    if (LOCAL_ENGINE) {
      app.detectors = LOCAL_ENGINE.DETECTOR_METADATA;
      app.clementsPairs = LOCAL_ENGINE.CLEMENTS_PAIRS;
      app.presets = LOCAL_ENGINE.QUANTUM_PRESETS;
      app.actionTable = LOCAL_ENGINE.ACTION_TABLE;
      localP1Device = new LOCAL_ENGINE.GBSFighterDeviceJS(app.presets.balanced_kof.config);
      localP2Device = new LOCAL_ENGINE.GBSFighterDeviceJS(app.presets.balanced_kof.config);
      localP2Controller = new LOCAL_ENGINE.AdaptiveQuantumControllerJS(localP2Device);
      app.bench.p1 = localP1Device.cachedAnalytics;
      app.bench.p2 = localP2Device.cachedAnalytics;
    } else {
      const initData = await apiGet("/api/init");
      app.detectors = initData.detectors;
      app.clementsPairs = initData.clements_pairs;
      app.presets = initData.presets;
      app.actionTable = initData.action_table;
      app.bench.p1 = initData.p1.analytics;
      app.bench.p2 = initData.p2.analytics;
    }

    buildControlsUI();
    bindEvents();
    setInspectTarget("p2");
    requestAnimationFrame(gameLoop);
  }

  init();
})();
