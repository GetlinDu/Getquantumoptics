"""GBS Quantum KOF Fighter Apparatus, 256-Pattern Action Decoder, and Adaptive AI.

Physical architecture:
- 4 input modes prepared in continuous-variable squeezed vacuum states S(r_m * exp(i * phi_m))|0>.
- 4-mode Clements interferometer mesh with 6 tunable beam splitters:
    Layer 1: BS_0 on (0, 1), BS_1 on (2, 3)
    Layer 2: BS_2 on (1, 2)
    Layer 3: BS_3 on (0, 1), BS_4 on (2, 3)
    Layer 4: BS_5 on (1, 2)
- 4 detection ports (k = 0, 1, 2, 3), each split 1-to-2 by a balanced 50:50 beam splitter
  (mixing output mode k with auxiliary vacuum mode k + 4) into 8 threshold single-photon detectors:
    First detector of each port  (modes 0..3): [前进攻击, 后退防守, 上跳, 下蹲]
    Second detector of each port (modes 4..7): [出拳, 出腿, 防守, 角色特殊技能]
"""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any, Optional, Sequence

import numpy as np

from .gaussian import GaussianState


# Clements 4-mode mesh wire pairs for the 6 beam splitters
CLEMENTS_PAIRS: tuple[tuple[int, int], ...] = (
    (0, 1),  # BS 1 (Layer 1 top)
    (2, 3),  # BS 2 (Layer 1 bottom)
    (1, 2),  # BS 3 (Layer 2 center)
    (0, 1),  # BS 4 (Layer 3 top)
    (2, 3),  # BS 5 (Layer 3 bottom)
    (1, 2),  # BS 6 (Layer 4 center)
)

DETECTOR_METADATA: tuple[dict[str, Any], ...] = (
    {"index": 0, "port": 1, "sub": 1, "code": "D1-1", "label": "前进攻击", "role": "身法/突进"},
    {"index": 1, "port": 2, "sub": 1, "code": "D2-1", "label": "后退防守", "role": "身法/退防"},
    {"index": 2, "port": 3, "sub": 1, "code": "D3-1", "label": "上跳", "role": "身法/腾空"},
    {"index": 3, "port": 4, "sub": 1, "code": "D4-1", "label": "下蹲", "role": "身法/潜避"},
    {"index": 4, "port": 1, "sub": 2, "code": "D1-2", "label": "出拳", "role": "武技/拳法"},
    {"index": 5, "port": 2, "sub": 2, "code": "D2-2", "label": "出腿", "role": "武技/腿法"},
    {"index": 6, "port": 3, "sub": 2, "code": "D3-2", "label": "防守", "role": "武技/护盾"},
    {"index": 7, "port": 4, "sub": 2, "code": "D4-2", "label": "角色特殊技能", "role": "武技/必杀"},
)


def decode_click_mask(mask: int) -> dict[str, Any]:
    """Decode an 8-bit detector click pattern (0..255) into a KOF fighting game action."""
    m = int(mask) & 0xFF
    bits = [(m >> j) & 1 for j in range(8)]
    # First detectors at the 4 ports: movement / stance
    d_fwd, d_back, d_jump, d_crouch = bits[0], bits[1], bits[2], bits[3]
    # Second detectors at the 4 ports: combat techniques
    d_punch, d_kick, d_guard, d_special = bits[4], bits[5], bits[6], bits[7]

    total_clicks = sum(bits)
    port_coincidences = [bool(bits[k] and bits[k + 4]) for k in range(4)]
    same_port_count = sum(port_coincidences)

    # 1. All-zero vacuum outcome
    if total_clicks == 0:
        return {
            "mask": m,
            "clicks": bits,
            "total_clicks": 0,
            "port_coincidences": port_coincidences,
            "action_id": "idle_charge",
            "name_zh": "真空调息",
            "kof_notation": "5",
            "category": "idle",
            "move_x": 0,
            "stance_y": "stand",
            "hit_level": "none",
            "damage": 0,
            "range_px": 0,
            "startup_frames": 6,
            "recovery_frames": 10,
            "energy_cost": 0,
            "energy_gain": 7,
            "quantum_tag": "全真空投影 |0⟩⊗8 · 零光子涨落回气 (+7 能量)",
        }

    # 2. Multi-photon saturation -> Quantum Overload Stagger (>= 5 detectors fire at once)
    if total_clicks >= 5:
        return {
            "mask": m,
            "clicks": bits,
            "total_clicks": total_clicks,
            "port_coincidences": port_coincidences,
            "action_id": "quantum_overload",
            "name_zh": "量子过载硬直",
            "kof_notation": "OVERLOAD",
            "category": "overload",
            "move_x": 0,
            "stance_y": "stand",
            "hit_level": "none",
            "damage": 0,
            "range_px": 0,
            "startup_frames": 18,
            "recovery_frames": 26,
            "energy_cost": 0,
            "energy_gain": 0,
            "quantum_tag": f"多模高光子饱和 ({total_clicks}/8 探测器齐响) · 退相干破绽硬直",
        }

    # 3. Resolve interference in movement detectors (Group 1)
    cancel_x = bool(d_fwd and d_back)
    cancel_y = bool(d_jump and d_crouch)
    net_x = 0 if cancel_x else (1 if d_fwd else (-1 if d_back else 0))
    stance_y = "stand" if cancel_y else ("jump" if d_jump else ("crouch" if d_crouch else "stand"))

    # KOF numpad direction (1..9)
    dir_map = {
        (-1, "crouch"): "1",
        (0, "crouch"): "2",
        (1, "crouch"): "3",
        (-1, "stand"): "4",
        (0, "stand"): "5",
        (1, "stand"): "6",
        (-1, "jump"): "7",
        (0, "jump"): "8",
        (1, "jump"): "9",
    }
    numpad = dir_map[(net_x, stance_y)]

    # Build quantum phenomenon description prefix
    if same_port_count >= 1:
        ports_str = ",".join(str(k + 1) for k, flag in enumerate(port_coincidences) if flag)
        q_prefix = f"端口{ports_str} 多光子聚束 (n≥2)"
    elif (d_fwd or d_back or d_jump or d_crouch) and (d_punch or d_kick or d_guard or d_special):
        q_prefix = "跨端口多模纠缠符合"
    elif cancel_x or cancel_y:
        q_prefix = "反向身法相消干涉"
    else:
        q_prefix = "单光子排斥响应"

    b_count = d_punch + d_kick + d_guard + d_special

    # 4. Pure movement / stance actions (only 1st detectors clicked, no 2nd detector clicked)
    if b_count == 0:
        if net_x == 1 and stance_y == "jump":
            return {
                "mask": m,
                "clicks": bits,
                "total_clicks": total_clicks,
                "port_coincidences": port_coincidences,
                "action_id": "forward_jump_press",
                "name_zh": "前跃突袭撞",
                "kof_notation": "9",
                "category": "move",
                "move_x": 2,
                "stance_y": "jump",
                "hit_level": "overhead",
                "damage": 5,
                "range_px": 78,
                "startup_frames": 8,
                "recovery_frames": 12,
                "energy_cost": 0,
                "energy_gain": 4,
                "quantum_tag": f"{q_prefix} · 前进攻击+上跳合成前跃压制",
            }
        if net_x == -1 and stance_y == "jump":
            return {
                "mask": m,
                "clicks": bits,
                "total_clicks": total_clicks,
                "port_coincidences": port_coincidences,
                "action_id": "back_jump_evade",
                "name_zh": "后跃脱离",
                "kof_notation": "7",
                "category": "move",
                "move_x": -2,
                "stance_y": "jump",
                "hit_level": "none",
                "damage": 0,
                "range_px": 0,
                "startup_frames": 5,
                "recovery_frames": 10,
                "energy_cost": 0,
                "energy_gain": 5,
                "quantum_tag": f"{q_prefix} · 后退防守+上跳空中闪避",
            }
        if net_x == 1 and stance_y == "crouch":
            return {
                "mask": m,
                "clicks": bits,
                "total_clicks": total_clicks,
                "port_coincidences": port_coincidences,
                "action_id": "crouch_slide",
                "name_zh": "潜行突进滑步",
                "kof_notation": "3",
                "category": "attack",
                "move_x": 2,
                "stance_y": "crouch",
                "hit_level": "low",
                "damage": 7,
                "range_px": 98,
                "startup_frames": 7,
                "recovery_frames": 12,
                "energy_cost": 0,
                "energy_gain": 5,
                "quantum_tag": f"{q_prefix} · 前进攻击+下蹲低身突袭",
            }
        if net_x == -1 and stance_y == "crouch":
            return {
                "mask": m,
                "clicks": bits,
                "total_clicks": total_clicks,
                "port_coincidences": port_coincidences,
                "action_id": "crouch_retreat_guard",
                "name_zh": "下段退防",
                "kof_notation": "1",
                "category": "guard",
                "move_x": -1,
                "stance_y": "crouch",
                "hit_level": "none",
                "damage": 0,
                "range_px": 0,
                "startup_frames": 3,
                "recovery_frames": 12,
                "energy_cost": 0,
                "energy_gain": 6,
                "quantum_tag": f"{q_prefix} · 后退防守+下蹲防下段",
            }
        if net_x == 1:
            return {
                "mask": m,
                "clicks": bits,
                "total_clicks": total_clicks,
                "port_coincidences": port_coincidences,
                "action_id": "forward_attack",
                "name_zh": "前进突击",
                "kof_notation": "6",
                "category": "attack",
                "move_x": 2,
                "stance_y": "stand",
                "hit_level": "mid",
                "damage": 6,
                "range_px": 84,
                "startup_frames": 6,
                "recovery_frames": 10,
                "energy_cost": 0,
                "energy_gain": 5,
                "quantum_tag": f"{q_prefix} · 探测端1-1触发疾进体术压制",
            }
        if net_x == -1:
            return {
                "mask": m,
                "clicks": bits,
                "total_clicks": total_clicks,
                "port_coincidences": port_coincidences,
                "action_id": "retreat_guard",
                "name_zh": "后退防守",
                "kof_notation": "4",
                "category": "guard",
                "move_x": -2,
                "stance_y": "stand",
                "hit_level": "none",
                "damage": 0,
                "range_px": 0,
                "startup_frames": 3,
                "recovery_frames": 11,
                "energy_cost": 0,
                "energy_gain": 6,
                "quantum_tag": f"{q_prefix} · 探测端2-1触发后撤减伤残影",
            }
        if stance_y == "jump":
            return {
                "mask": m,
                "clicks": bits,
                "total_clicks": total_clicks,
                "port_coincidences": port_coincidences,
                "action_id": "jump",
                "name_zh": "垂直腾空跳",
                "kof_notation": "8",
                "category": "move",
                "move_x": 0,
                "stance_y": "jump",
                "hit_level": "none",
                "damage": 0,
                "range_px": 0,
                "startup_frames": 4,
                "recovery_frames": 12,
                "energy_cost": 0,
                "energy_gain": 4,
                "quantum_tag": f"{q_prefix} · 探测端3-1触发腾空跃起躲下段/波",
            }
        if stance_y == "crouch":
            return {
                "mask": m,
                "clicks": bits,
                "total_clicks": total_clicks,
                "port_coincidences": port_coincidences,
                "action_id": "crouch",
                "name_zh": "潜身下蹲",
                "kof_notation": "2",
                "category": "move",
                "move_x": 0,
                "stance_y": "crouch",
                "hit_level": "none",
                "damage": 0,
                "range_px": 0,
                "startup_frames": 3,
                "recovery_frames": 10,
                "energy_cost": 0,
                "energy_gain": 5,
                "quantum_tag": f"{q_prefix} · 探测端4-1触发潜身闪避高打点与远程波",
            }
        # Both directions cancelled out completely (e.g. D1-1 + D2-1 or D3-1 + D4-1)
        return {
            "mask": m,
            "clicks": bits,
            "total_clicks": total_clicks,
            "port_coincidences": port_coincidences,
            "action_id": "interference_neutral",
            "name_zh": "相消定身凝气",
            "kof_notation": "5*",
            "category": "idle",
            "move_x": 0,
            "stance_y": "stand",
            "hit_level": "none",
            "damage": 0,
            "range_px": 0,
            "startup_frames": 5,
            "recovery_frames": 9,
            "energy_cost": 0,
            "energy_gain": 9,
            "quantum_tag": "反向探测端同时点击 · 动量相消干涉凝气 (+9 能量)",
        }

    # 5. Multi-technique EX combinations (2 or more second-detectors clicked, total <= 4)
    if d_special and (d_punch or d_kick):
        return {
            "mask": m,
            "clicks": bits,
            "total_clicks": total_clicks,
            "port_coincidences": port_coincidences,
            "action_id": "ex_special_burst",
            "name_zh": "EX 量子爆裂必杀",
            "kof_notation": f"{numpad}AD" if d_punch else f"{numpad}BD",
            "category": "special",
            "move_x": net_x,
            "stance_y": stance_y,
            "hit_level": "beam" if stance_y == "crouch" else "projectile",
            "damage": 24,
            "range_px": 460,
            "startup_frames": 9,
            "recovery_frames": 16,
            "energy_cost": 28,
            "energy_gain": 0,
            "quantum_tag": f"{q_prefix} · 拳脚+特殊技能复合触发 EX 强化必杀",
        }

    if d_guard and d_special:
        return {
            "mask": m,
            "clicks": bits,
            "total_clicks": total_clicks,
            "port_coincidences": port_coincidences,
            "action_id": "photon_reflect_barrier",
            "name_zh": "相位反射镜盾",
            "kof_notation": f"{numpad}CD",
            "category": "special",
            "move_x": net_x,
            "stance_y": stance_y,
            "hit_level": "mid",
            "damage": 16,
            "range_px": 155,
            "startup_frames": 5,
            "recovery_frames": 14,
            "energy_cost": 18,
            "energy_gain": 0,
            "quantum_tag": f"{q_prefix} · 防守+特殊技能激发全方位脉冲护盾",
        }

    if d_guard and (d_punch or d_kick):
        return {
            "mask": m,
            "clicks": bits,
            "total_clicks": total_clicks,
            "port_coincidences": port_coincidences,
            "action_id": "guard_cancel_counter",
            "name_zh": "刚体当身反击",
            "kof_notation": f"{numpad}CD!",
            "category": "combo",
            "move_x": net_x,
            "stance_y": stance_y,
            "hit_level": "mid",
            "damage": 14,
            "range_px": 122,
            "startup_frames": 4,
            "recovery_frames": 13,
            "energy_cost": 0,
            "energy_gain": 6,
            "quantum_tag": f"{q_prefix} · 防守+攻击同步触发 KOF 刚体反击",
        }

    if d_punch and d_kick:
        return {
            "mask": m,
            "clicks": bits,
            "total_clicks": total_clicks,
            "port_coincidences": port_coincidences,
            "action_id": "ex_combo_rush",
            "name_zh": "拳脚乱舞连击",
            "kof_notation": f"{numpad}AB",
            "category": "combo",
            "move_x": 2 if net_x >= 0 else 0,
            "stance_y": stance_y,
            "hit_level": "overhead" if stance_y == "jump" else "mid",
            "damage": 17,
            "range_px": 125,
            "startup_frames": 7,
            "recovery_frames": 15,
            "energy_cost": 0,
            "energy_gain": 8,
            "quantum_tag": f"{q_prefix} · 出拳+出腿双通道符合触发乱舞连段",
        }

    # 6. Single combat technique + resolved stance/movement
    if d_special:
        if stance_y == "crouch":
            # Port 4 same-port two-photon bunching (D4-1 + D4-2)!
            return {
                "mask": m,
                "clicks": bits,
                "total_clicks": total_clicks,
                "port_coincidences": port_coincidences,
                "action_id": "gaussian_beam_super",
                "name_zh": "超必杀·高斯洪流炮",
                "kof_notation": f"{numpad}D",
                "category": "special",
                "move_x": 0,
                "stance_y": "crouch",
                "hit_level": "beam",
                "damage": 26,
                "range_px": 560,
                "startup_frames": 10,
                "recovery_frames": 18,
                "energy_cost": 30,
                "energy_gain": 0,
                "quantum_tag": f"{q_prefix} · 端口4双光子聚束激发贯穿激光炮",
            }
        if net_x == 1:
            return {
                "mask": m,
                "clicks": bits,
                "total_clicks": total_clicks,
                "port_coincidences": port_coincidences,
                "action_id": "phantom_dash_slash",
                "name_zh": "玻色瞬影突斩",
                "kof_notation": "6D",
                "category": "special",
                "move_x": 3,
                "stance_y": stance_y,
                "hit_level": "mid",
                "damage": 21,
                "range_px": 210,
                "startup_frames": 7,
                "recovery_frames": 15,
                "energy_cost": 22,
                "energy_gain": 0,
                "quantum_tag": f"{q_prefix} · 前进+特殊技能触发高速突进斩",
            }
        if stance_y == "jump":
            return {
                "mask": m,
                "clicks": bits,
                "total_clicks": total_clicks,
                "port_coincidences": port_coincidences,
                "action_id": "aerial_photon_dive",
                "name_zh": "空投光子星爆",
                "kof_notation": f"{numpad}D",
                "category": "special",
                "move_x": net_x,
                "stance_y": "jump",
                "hit_level": "projectile",
                "damage": 19,
                "range_px": 380,
                "startup_frames": 8,
                "recovery_frames": 14,
                "energy_cost": 20,
                "energy_gain": 0,
                "quantum_tag": f"{q_prefix} · 上跳+特殊技能空中斜射光子弹",
            }
        return {
            "mask": m,
            "clicks": bits,
            "total_clicks": total_clicks,
            "port_coincidences": port_coincidences,
            "action_id": "vacuum_wave",
            "name_zh": "压缩真空波",
            "kof_notation": f"{numpad}D",
            "category": "special",
            "move_x": net_x,
            "stance_y": "stand",
            "hit_level": "projectile",
            "damage": 18,
            "range_px": 450,
            "startup_frames": 8,
            "recovery_frames": 14,
            "energy_cost": 20,
            "energy_gain": 0,
            "quantum_tag": f"{q_prefix} · 探测端4-2发射远程压缩态光弹",
        }

    if d_punch:
        if net_x == 1 and stance_y == "stand":
            # Port 1 same-port two-photon bunching (D1-1 + D1-2)!
            return {
                "mask": m,
                "clicks": bits,
                "total_clicks": total_clicks,
                "port_coincidences": port_coincidences,
                "action_id": "rush_punch",
                "name_zh": "突进崩拳",
                "kof_notation": "6A",
                "category": "combo",
                "move_x": 2,
                "stance_y": "stand",
                "hit_level": "mid",
                "damage": 15,
                "range_px": 130,
                "startup_frames": 6,
                "recovery_frames": 13,
                "energy_cost": 0,
                "energy_gain": 8,
                "quantum_tag": f"{q_prefix} · 端口1双光子聚束重拳突袭",
            }
        if stance_y == "crouch":
            return {
                "mask": m,
                "clicks": bits,
                "total_clicks": total_clicks,
                "port_coincidences": port_coincidences,
                "action_id": "uppercut_punch",
                "name_zh": "升龙对空勾拳",
                "kof_notation": f"{numpad}A",
                "category": "combo",
                "move_x": net_x,
                "stance_y": "crouch",
                "hit_level": "high",
                "damage": 14,
                "range_px": 108,
                "startup_frames": 5,
                "recovery_frames": 13,
                "energy_cost": 0,
                "energy_gain": 7,
                "quantum_tag": f"{q_prefix} · 下蹲+出拳形成对空升龙克制跳入",
            }
        if stance_y == "jump":
            return {
                "mask": m,
                "clicks": bits,
                "total_clicks": total_clicks,
                "port_coincidences": port_coincidences,
                "action_id": "jump_overhead_punch",
                "name_zh": "跳压破蹲重拳",
                "kof_notation": f"{numpad}A",
                "category": "combo",
                "move_x": net_x * 2,
                "stance_y": "jump",
                "hit_level": "overhead",
                "damage": 13,
                "range_px": 104,
                "startup_frames": 6,
                "recovery_frames": 12,
                "energy_cost": 0,
                "energy_gain": 7,
                "quantum_tag": f"{q_prefix} · 上跳+出拳中段打点破除下蹲防",
            }
        return {
            "mask": m,
            "clicks": bits,
            "total_clicks": total_clicks,
            "port_coincidences": port_coincidences,
            "action_id": "jab_punch",
            "name_zh": "疾风直拳",
            "kof_notation": f"{numpad}A",
            "category": "attack",
            "move_x": net_x,
            "stance_y": "stand",
            "hit_level": "high",
            "damage": 9,
            "range_px": 96,
            "startup_frames": 4,
            "recovery_frames": 9,
            "energy_cost": 0,
            "energy_gain": 6,
            "quantum_tag": f"{q_prefix} · 探测端1-2触发高速轻拳抢帧",
        }

    if d_kick:
        if net_x == -1 and stance_y == "stand":
            # Port 2 same-port two-photon bunching (D2-1 + D2-2)!
            return {
                "mask": m,
                "clicks": bits,
                "total_clicks": total_clicks,
                "port_coincidences": port_coincidences,
                "action_id": "fadeaway_kick",
                "name_zh": "后撤回旋反击腿",
                "kof_notation": "4B",
                "category": "combo",
                "move_x": -2,
                "stance_y": "stand",
                "hit_level": "mid",
                "damage": 14,
                "range_px": 138,
                "startup_frames": 6,
                "recovery_frames": 12,
                "energy_cost": 0,
                "energy_gain": 8,
                "quantum_tag": f"{q_prefix} · 端口2双光子聚束边退边踢牵制",
            }
        if stance_y == "jump":
            return {
                "mask": m,
                "clicks": bits,
                "total_clicks": total_clicks,
                "port_coincidences": port_coincidences,
                "action_id": "flying_kick",
                "name_zh": "凌空飞踢",
                "kof_notation": f"{numpad}B",
                "category": "combo",
                "move_x": 2 if net_x >= 0 else -1,
                "stance_y": "jump",
                "hit_level": "overhead",
                "damage": 16,
                "range_px": 144,
                "startup_frames": 7,
                "recovery_frames": 13,
                "energy_cost": 0,
                "energy_gain": 8,
                "quantum_tag": f"{q_prefix} · 上跳+出腿跨模纠缠远距飞踢",
            }
        if stance_y == "crouch":
            return {
                "mask": m,
                "clicks": bits,
                "total_clicks": total_clicks,
                "port_coincidences": port_coincidences,
                "action_id": "low_sweep",
                "name_zh": "下段扫堂腿",
                "kof_notation": f"{numpad}B",
                "category": "combo",
                "move_x": net_x,
                "stance_y": "crouch",
                "hit_level": "low",
                "damage": 13,
                "range_px": 128,
                "startup_frames": 6,
                "recovery_frames": 13,
                "energy_cost": 0,
                "energy_gain": 7,
                "quantum_tag": f"{q_prefix} · 下蹲+出腿低段扫击破站立防",
            }
        return {
            "mask": m,
            "clicks": bits,
            "total_clicks": total_clicks,
            "port_coincidences": port_coincidences,
            "action_id": "mid_kick",
            "name_zh": "重摆横踢",
            "kof_notation": f"{numpad}B",
            "category": "attack",
            "move_x": net_x,
            "stance_y": "stand",
            "hit_level": "mid",
            "damage": 11,
            "range_px": 122,
            "startup_frames": 6,
            "recovery_frames": 11,
            "energy_cost": 0,
            "energy_gain": 6,
            "quantum_tag": f"{q_prefix} · 探测端2-2中距离横踢压制",
        }

    # Remaining case: d_guard == 1
    if stance_y == "jump":
        # Port 3 same-port two-photon bunching (D3-1 + D3-2)!
        return {
            "mask": m,
            "clicks": bits,
            "total_clicks": total_clicks,
            "port_coincidences": port_coincidences,
            "action_id": "aerial_guard",
            "name_zh": "空中光子绝对护盾",
            "kof_notation": f"{numpad}C",
            "category": "guard",
            "move_x": net_x,
            "stance_y": "jump",
            "hit_level": "none",
            "damage": 0,
            "range_px": 0,
            "startup_frames": 2,
            "recovery_frames": 13,
            "energy_cost": 0,
            "energy_gain": 9,
            "quantum_tag": f"{q_prefix} · 端口3双光子聚束开启空中无敌防",
        }
    if stance_y == "crouch":
        return {
            "mask": m,
            "clicks": bits,
            "total_clicks": total_clicks,
            "port_coincidences": port_coincidences,
            "action_id": "low_guard",
            "name_zh": "下段固防盾",
            "kof_notation": f"{numpad}C",
            "category": "guard",
            "move_x": net_x,
            "stance_y": "crouch",
            "hit_level": "none",
            "damage": 0,
            "range_px": 0,
            "startup_frames": 2,
            "recovery_frames": 12,
            "energy_cost": 0,
            "energy_gain": 8,
            "quantum_tag": f"{q_prefix} · 下蹲+防守完全格挡下段与光弹",
        }
    if net_x == -1:
        return {
            "mask": m,
            "clicks": bits,
            "total_clicks": total_clicks,
            "port_coincidences": port_coincidences,
            "action_id": "perfect_retreat_guard",
            "name_zh": "完美退防结界",
            "kof_notation": "4C",
            "category": "guard",
            "move_x": -1,
            "stance_y": "stand",
            "hit_level": "none",
            "damage": 0,
            "range_px": 0,
            "startup_frames": 2,
            "recovery_frames": 13,
            "energy_cost": 0,
            "energy_gain": 10,
            "quantum_tag": f"{q_prefix} · 后退防守+防守双护盾零伤回能",
        }
    return {
        "mask": m,
        "clicks": bits,
        "total_clicks": total_clicks,
        "port_coincidences": port_coincidences,
        "action_id": "photon_guard",
        "name_zh": "光子相位护盾",
        "kof_notation": f"{numpad}C",
        "category": "guard",
        "move_x": net_x,
        "stance_y": "stand",
        "hit_level": "none",
        "damage": 0,
        "range_px": 0,
        "startup_frames": 2,
        "recovery_frames": 12,
        "energy_cost": 0,
        "energy_gain": 8,
        "quantum_tag": f"{q_prefix} · 探测端3-2展开正面格挡护盾",
    }


@lru_cache(maxsize=1)
def get_action_table() -> tuple[dict[str, Any], ...]:
    """Precompute all 256 click-pattern action descriptors."""
    return tuple(decode_click_mask(mask) for mask in range(256))


@dataclass
class GBSFighterConfig:
    """Optical configuration of the 4-mode GBS + four 1-to-2 split detector device."""

    squeezing_r: list[float] = field(default_factory=lambda: [0.68, 0.56, 0.52, 0.62])
    squeezing_phi: list[float] = field(default_factory=lambda: [0.0, 0.4, 3.14159, 1.5708])
    bs_theta: list[float] = field(
        default_factory=lambda: [0.52, 0.48, 0.64, 0.30, 0.35, 0.42]
    )
    bs_varphi: list[float] = field(default_factory=lambda: [0.0, 0.0, 0.25, 0.0, 0.0, 0.0])
    eta: float = 0.94  # End-to-end optical & SNSPD efficiency in (0, 1]

    def clamped(self) -> "GBSFighterConfig":
        r = [float(np.clip(v, 0.0, 1.65)) for v in (list(self.squeezing_r) + [0.0] * 4)[:4]]
        phi = [float(v) for v in (list(self.squeezing_phi) + [0.0] * 4)[:4]]
        th = [float(np.clip(v, 0.0, np.pi / 2)) for v in (list(self.bs_theta) + [0.0] * 6)[:6]]
        vp = [float(v) for v in (list(self.bs_varphi) + [0.0] * 6)[:6]]
        eta = float(np.clip(self.eta, 0.05, 1.0))
        return GBSFighterConfig(
            squeezing_r=r,
            squeezing_phi=phi,
            bs_theta=th,
            bs_varphi=vp,
            eta=eta,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "squeezing_r": [round(v, 4) for v in self.squeezing_r],
            "squeezing_phi": [round(v, 4) for v in self.squeezing_phi],
            "bs_theta": [round(v, 4) for v in self.bs_theta],
            "bs_varphi": [round(v, 4) for v in self.bs_varphi],
            "eta": round(self.eta, 4),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "GBSFighterConfig":
        base = cls()
        return cls(
            squeezing_r=data.get("squeezing_r", base.squeezing_r),
            squeezing_phi=data.get("squeezing_phi", base.squeezing_phi),
            bs_theta=data.get("bs_theta", base.bs_theta),
            bs_varphi=data.get("bs_varphi", base.bs_varphi),
            eta=data.get("eta", base.eta),
        ).clamped()


class GBSFighterDevice:
    """4-input Squeezed Vacuum -> Clements BS Mesh -> Four 1-to-2 Split Detectors."""

    def __init__(
        self,
        config: Optional[GBSFighterConfig] = None,
        seed: Optional[int] = None,
    ) -> None:
        self.rng = np.random.default_rng(seed)
        self.config = (config or GBSFighterConfig()).clamped()
        self.state_4mode: Optional[GaussianState] = None
        self.state_8mode: Optional[GaussianState] = None
        self.probs: np.ndarray = np.zeros(256, dtype=np.float64)
        self._rebuild()

    def configure(self, config: GBSFighterConfig | dict[str, Any]) -> dict[str, Any]:
        if isinstance(config, dict):
            self.config = GBSFighterConfig.from_dict(config)
        else:
            self.config = config.clamped()
        self._rebuild()
        return self.analytics()

    def _rebuild(self) -> None:
        cfg = self.config
        # Build 8-mode state: modes 0..3 are squeezed signal modes, modes 4..7 are vacuum ports
        # for the four 1-to-2 50:50 detector splitters.
        st = GaussianState(8)

        # 1. Input continuous-variable squeezed vacuum states on modes 0..3
        for m in range(4):
            st.squeeze(m, r=cfg.squeezing_r[m], phi=cfg.squeezing_phi[m])

        # 2. 4-mode Clements beam splitter network on modes 0..3
        for idx, (ma, mb) in enumerate(CLEMENTS_PAIRS):
            st.beamsplitter(ma, mb, theta=cfg.bs_theta[idx], varphi=cfg.bs_varphi[idx])

        # Snapshot 4-mode mean photons before splitting for schematic visualization
        self._port_mean_photons_pre_loss = st.mean_photon_numbers()[:4].copy()

        # 3. End-to-end transmission & detector quantum efficiency
        for m in range(4):
            st.loss(m, cfg.eta)

        # 4. Four 1-to-2 50:50 splitters -> 8 single-photon detectors
        half_pi_4 = float(np.pi / 4.0)
        for k in range(4):
            st.beamsplitter(k, k + 4, theta=half_pi_4, varphi=0.0)

        self.state_8mode = st
        self.probs = st.threshold_probabilities()

    def sample_action(self) -> dict[str, Any]:
        """Draw a single GBS threshold detection sample and decode into a KOF action."""
        mask = int(self.rng.choice(256, p=self.probs))
        table = get_action_table()
        action = dict(table[mask])
        action["sample_prob"] = round(float(self.probs[mask]), 6)
        return action

    def sample_batch(self, count: int = 8) -> list[dict[str, Any]]:
        n = max(1, min(int(count), 64))
        masks = self.rng.choice(256, size=n, p=self.probs)
        table = get_action_table()
        out = []
        for m in masks:
            mi = int(m)
            item = dict(table[mi])
            item["sample_prob"] = round(float(self.probs[mi]), 6)
            out.append(item)
        return out

    def analytics(self) -> dict[str, Any]:
        """Compute marginal detector click rates, bunching correlations, and action distribution."""
        p = self.probs
        masks = np.arange(256, dtype=np.int64)
        bits_matrix = ((masks[:, None] >> np.arange(8)) & 1).astype(np.float64)  # (256, 8)

        # Marginal click probability for each of the 8 threshold detectors
        detector_click_probs = (p @ bits_matrix).tolist()

        # Same-port 2-detector coincidence P(D_{k,1}=1 & D_{k,2}=1)
        port_bunching = []
        for k in range(4):
            coinc = float(np.sum(p * bits_matrix[:, k] * bits_matrix[:, k + 4]))
            indep = detector_click_probs[k] * detector_click_probs[k + 4]
            g2_ratio = coinc / indep if indep > 1e-9 else 0.0
            port_bunching.append(
                {
                    "port": k + 1,
                    "coincidence_prob": round(coinc, 5),
                    "independent_baseline": round(indep, 5),
                    "bunching_ratio": round(g2_ratio, 3),
                    "mean_photons": round(
                        float(self._port_mean_photons_pre_loss[k] * self.config.eta), 4
                    ),
                }
            )

        # Category probabilities & top individual moves
        table = get_action_table()
        category_probs = {
            "idle": 0.0,
            "move": 0.0,
            "attack": 0.0,
            "combo": 0.0,
            "guard": 0.0,
            "special": 0.0,
            "overload": 0.0,
        }
        move_probs: dict[str, dict[str, Any]] = {}
        for mask in range(256):
            prob = float(p[mask])
            info = table[mask]
            cat = info["category"]
            category_probs[cat] += prob
            aid = info["action_id"]
            if aid not in move_probs:
                move_probs[aid] = {
                    "action_id": aid,
                    "name_zh": info["name_zh"],
                    "kof_notation": info["kof_notation"],
                    "category": cat,
                    "prob": 0.0,
                }
            move_probs[aid]["prob"] += prob

        top_moves = sorted(move_probs.values(), key=lambda x: x["prob"], reverse=True)[:8]
        for item in top_moves:
            item["prob"] = round(item["prob"], 5)

        mean_total_photons = float(np.sum(self.state_8mode.mean_photon_numbers()))

        return {
            "config": self.config.to_dict(),
            "mean_total_photons": round(mean_total_photons, 4),
            "detector_click_probs": [round(v, 5) for v in detector_click_probs],
            "port_bunching": port_bunching,
            "category_probs": {k: round(v, 5) for k, v in category_probs.items()},
            "top_moves": top_moves,
        }


QUANTUM_PRESETS: dict[str, dict[str, Any]] = {
    "balanced_kof": {
        "id": "balanced_kof",
        "name": "均衡干涉流 · 标准量子格斗",
        "desc": "四路适度压缩配合 Clements 分束干涉，攻防跳蹲与派生连招均衡，过载率极低。",
        "config": {
            "squeezing_r": [0.68, 0.56, 0.52, 0.62],
            "squeezing_phi": [0.0, 0.4, 3.1416, 1.5708],
            "bs_theta": [0.52, 0.48, 0.64, 0.30, 0.35, 0.42],
            "bs_varphi": [0.0, 0.0, 0.25, 0.0, 0.0, 0.0],
            "eta": 0.94,
        },
    },
    "port1_rush_bunching": {
        "id": "port1_rush_bunching",
        "name": "端口1聚束流 · 突进崩拳压制",
        "desc": "将高压缩光子集中路由至探测端1，利用双光子聚束大幅提升「前进攻击+出拳=突进崩拳」触发率。",
        "config": {
            "squeezing_r": [0.98, 0.28, 0.26, 0.34],
            "squeezing_phi": [0.0, 0.0, 0.0, 0.0],
            "bs_theta": [0.12, 0.20, 0.15, 0.08, 0.15, 0.10],
            "bs_varphi": [0.0, 0.0, 0.0, 0.0, 0.0, 0.0],
            "eta": 0.95,
        },
    },
    "tmsv_aerial_kick": {
        "id": "tmsv_aerial_kick",
        "name": "双模纠缠流 · 凌空飞踢与退防",
        "desc": "在探测端2与3之间制备双模压缩纠缠态 (Δφ=π, 50:50分束)，高频触发跨模连招「凌空飞踢」与「完美退防」。",
        "config": {
            "squeezing_r": [0.22, 0.84, 0.84, 0.25],
            "squeezing_phi": [0.0, 0.0, 3.1416, 0.0],
            "bs_theta": [0.0, 0.0, 0.7854, 0.0, 0.0, 0.0],
            "bs_varphi": [0.0, 0.0, 0.0, 0.0, 0.0, 0.0],
            "eta": 0.95,
        },
    },
    "port4_super_cannon": {
        "id": "port4_super_cannon",
        "name": "端口4蓄能流 · 高斯洪流远程波",
        "desc": "向探测端4汇聚双模光子聚束，强化「压缩真空波」、「下段扫击」与「超必杀·高斯洪流炮」。",
        "config": {
            "squeezing_r": [0.35, 0.32, 0.25, 0.96],
            "squeezing_phi": [0.0, 0.0, 3.1416, 0.0],
            "bs_theta": [0.22, 0.14, 0.20, 0.10, 0.08, 0.12],
            "bs_varphi": [0.0, 0.0, 0.0, 0.0, 0.0, 0.0],
            "eta": 0.95,
        },
    },
    "iron_turtle_guard": {
        "id": "iron_turtle_guard",
        "name": "低压缩固防流 · 真空蓄气当身",
        "desc": "偏低压缩度维持高真空回气概率，光子集中于端口2与3的后退防守、护盾及刚体当身反击，几乎零过载。",
        "config": {
            "squeezing_r": [0.20, 0.64, 0.66, 0.24],
            "squeezing_phi": [0.0, 0.0, 1.5708, 0.0],
            "bs_theta": [0.08, 0.10, 0.55, 0.05, 0.08, 0.20],
            "bs_varphi": [0.0, 0.0, 0.0, 0.0, 0.0, 0.0],
            "eta": 0.94,
        },
    },
    "berserk_high_squeeze": {
        "id": "berserk_high_squeeze",
        "name": "极限高压缩 · 狂暴过载边缘",
        "desc": "四路压缩度 r 拉高至 1.05~1.18，EX 爆裂必杀与乱舞极多，但 ≥5 探测器齐响的「量子过载硬直」风险剧增！",
        "config": {
            "squeezing_r": [1.16, 1.05, 1.02, 1.14],
            "squeezing_phi": [0.0, 1.5708, 3.1416, 0.7854],
            "bs_theta": [0.65, 0.72, 0.78, 0.40, 0.45, 0.52],
            "bs_varphi": [0.2, 0.4, 0.6, 0.0, 0.3, 0.1],
            "eta": 0.96,
        },
    },
}


class AdaptiveQuantumController:
    """Tactical controller that steers the AI fighter's GBS interferometer by combat state."""

    def __init__(self, device: GBSFighterDevice) -> None:
        self.device = device
        self.current_tactic: str = "balanced_kof"

    def adapt_and_sample(self, context: Optional[dict[str, Any]] = None) -> dict[str, Any]:
        """Adjust GBS optical parameters smoothly based on live combat context, then sample."""
        if not context or not context.get("adaptive", True):
            shot = self.device.sample_action()
            return {
                "shot": shot,
                "tactic": "manual_locked",
                "tactic_label": "固定光路采样",
                "analytics": self.device.analytics(),
            }

        dist = float(context.get("distance", 240.0))
        opp_attacking = bool(context.get("opponent_attacking", False))
        opp_jumping = bool(context.get("opponent_jumping", False))
        own_energy = float(context.get("own_energy", 40.0))
        own_hp = float(context.get("own_hp", 100.0))

        # Select quantum optical regime according to KOF spacing & opponent state
        if opp_attacking and dist < 165.0:
            tactic_id = "iron_turtle_guard"
            tactic_label = "敌方近身出招 → 切入【端口2/3 护盾当身光路】"
            cfg = GBSFighterConfig.from_dict(QUANTUM_PRESETS["iron_turtle_guard"]["config"])
            # Slightly boost punch/kick interference for Guard Cancel Counter
            cfg.squeezing_r[0] = 0.42
        elif opp_jumping and dist < 210.0:
            tactic_id = "anti_air_entangle"
            tactic_label = "敌方跳入 → 切入【端口1×4 下蹲升龙纠缠光路】"
            # Entangle Port 1 (punch) and Port 4 (crouch) for crouch + punch anti-air uppercut!
            cfg = GBSFighterConfig(
                squeezing_r=[0.80, 0.20, 0.18, 0.80],
                squeezing_phi=[0.0, 0.0, 0.0, 3.1416],
                bs_theta=[0.0, 0.0, 0.35, 0.15, 0.15, 0.35],
                bs_varphi=[0.0, 0.0, 0.0, 0.0, 0.0, 0.0],
                eta=0.95,
            )
        elif dist > 290.0 and own_energy >= 24.0:
            tactic_id = "port4_super_cannon"
            tactic_label = "远距且能量充沛 → 切入【端口4 压缩真空波/洪流光路】"
            cfg = GBSFighterConfig.from_dict(QUANTUM_PRESETS["port4_super_cannon"]["config"])
        elif dist > 235.0:
            tactic_id = "tmsv_aerial_kick"
            tactic_label = "中远距离差合 → 切入【端口2×3 双模纠缠飞踢光路】"
            cfg = GBSFighterConfig.from_dict(QUANTUM_PRESETS["tmsv_aerial_kick"]["config"])
            cfg.squeezing_r[0] = 0.52  # Add forward momentum probability
        elif dist < 145.0:
            if own_hp < 28.0 and own_energy >= 30.0:
                tactic_id = "desperation_burst"
                tactic_label = "残血近身决死 → 切入【高压缩爆裂光路】"
                cfg = GBSFighterConfig(
                    squeezing_r=[0.92, 0.55, 0.35, 0.92],
                    squeezing_phi=[0.0, 0.5, 3.1416, 1.5708],
                    bs_theta=[0.30, 0.25, 0.45, 0.20, 0.20, 0.30],
                    bs_varphi=[0.0, 0.0, 0.2, 0.0, 0.0, 0.0],
                    eta=0.95,
                )
            else:
                tactic_id = "port1_rush_bunching"
                tactic_label = "近身贴战 → 切入【端口1 突进崩拳聚束光路】"
                cfg = GBSFighterConfig.from_dict(QUANTUM_PRESETS["port1_rush_bunching"]["config"])
                cfg.squeezing_r[1] = 0.48  # Mix in kicks & low sweeps
                cfg.squeezing_r[3] = 0.46
        else:
            tactic_id = "balanced_kof"
            tactic_label = "中距离立回博弈 → 维持【四模均衡干涉光路】"
            cfg = GBSFighterConfig.from_dict(QUANTUM_PRESETS["balanced_kof"]["config"])

        self.current_tactic = tactic_id
        analytics = self.device.configure(cfg)
        shot = self.device.sample_action()
        return {
            "shot": shot,
            "tactic": tactic_id,
            "tactic_label": tactic_label,
            "analytics": analytics,
        }
