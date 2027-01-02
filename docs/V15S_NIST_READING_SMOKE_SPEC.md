# Wave 15S Engineering Specification: NIST/UL FSRI Compartment Fire Dynamics, "Reading Smoke" (VVDC) & Godot 4.8 Metal 4.0 Volumetric Smoke Architecture

**Project:** Portland Fire Station 9 — FMA 09 Simulator (`/Users/anon/Documents/Station9FMA`)  
**Target Wave:** Wave 15S — Physics-Grounded Compartment Smoke Dynamics & True Volumetric Rendering  
**Target Runtime:** Godot 4.8 Forward+ on Apple Silicon Metal 4.0 (`45–60 FPS` budget) + graceful WebGL2 Compatibility / Mobile fallback  
**Primary Existing Upgrade Target:** [`godot_sim/scripts/fire_propagation_engine.gd`](../godot_sim/scripts/fire_propagation_engine.gd) & [`godot_sim/shaders/volumetric_fire_smoke.gdshader`](../godot_sim/shaders/volumetric_fire_smoke.gdshader)

---

## 1. Scientific Foundation & Design Goals

Wave 15S upgrades Station 9's existing cellular fire engine (`FirePropagationEngine`, 5×4 room + 5×4 attic grid) from a visually plausible fire spread simulation into a **tactically faithful, physics-driven "Reading Smoke" training engine** grounded in four authoritative fire-science pillars:

1. **NIST CFAST (NIST SP 1026-1) & NIST FDS:** Two-zone compartment mass/energy/species conservation ODEs, hydrostatic orifice flow across vertical and horizontal vents, Lower Oxygen Limit ($\text{LOL}$) quenching, pyrolysis fuel vapor accumulation, and Mulholland optical smoke extinction ($K_m = 8700\text{ m}^2/\text{kg}$).
2. **Kawagoe / Drysdale / Karlsson & Quintiere / Rockett / Pagni & Joshi:** Ventilation-controlled heat release rate limit ($\dot{Q}_{\max} = 1500\,A_v\sqrt{H_v}\text{ kW}$), bidirectional doorway neutral plane balance, Babrauskas flashover criteria ($T_u \ge 600^\circ\text{C}$ / $\dot{q}''_{\text{floor}} \ge 20\text{ kW/m}^2$), Pagni-Joshi differential-stress glass failure, and Fleischmann gravity-current backdraft mechanics ($v_{gc} = v^*\sqrt{g'H}$).
3. **UL FSRI (Fire Safety Research Institute):** Modern synthetic-furnishing ventilation-limited fire behavior, door-control flow paths, attic/eave/soffit fire extension, rapid ventilation-induced flashover after uncoordinated openings, and exterior/interior water cooling ($2.613\text{ MJ/kg}$, $1700:1$ steam expansion).
4. **Battalion Chief Dave Dodson — *The Art of Reading Smoke* (VVDC):** Translating compartment physics into unmistakable, real-time exterior and interior visual cues across **Volume, Velocity (Laminar vs. Turbulent), Density, and Color** — including brown/tan structural-wood attic smoke at eaves, pressurized pulsing "Black Fire" before backdraft/flashover, bidirectional intake/exhaust flow paths, and the exterior Chief's "Reading Water" shift from dark turbulent smoke to soft, slow white/grey steam.

### Architectural Principle: Zero-Breakage Coupling
Every existing signal, public method, and externally read field on `FirePropagationEngine` (`cells`, `_smoke_fill`, `_bank_down`, `_wind`, `_night`, `_room_mat`, `get_fire_status()`, `get_smoke_neutral_plane_y()`, `is_pos_in_smoke()`, `apply_water_stream()`, etc.) remains **100% backward-compatible** with `main.gd`, `destructible_structure.gd`, `ladders_and_ventilation.gd`, `overhaul_and_ventilation.gd`, `player_controller.gd`, `safety_accountability_system.gd`, and `tactical_tools_tic_gas.gd`.

```mermaid
flowchart LR
    DEST["DestructibleStructureManager<br/>(door_forced, window_shattered,<br/>wall_breached, ceiling_pulled)"] --> FPE["FirePropagationEngine<br/>(5x4x2 Cellular Grid + API)"]
    LAD["LaddersAndVentilation<br/>(register_roof_ventilation)"] --> FPE
    PPV["OverhaulAndVentilation<br/>(PPV Positive Pressure)"] --> FPE
    NOZ["1.75 in Hoseline Stream<br/>(apply_water_stream)"] --> FPE
    WX["WeatherLightingController<br/>(wind, sun, VF request hook)"] <--> FPE

    FPE <--> FZD["FireZoneDynamics<br/>(NIST CFAST 2-Zone ODEs:<br/>ROOM + ATTIC @ 10-60 Hz)"]
    FZD --> VVDC["VVDC Telemetry Vector<br/>(Vol, Vel, Turb, Dens, RGB,<br/>Steam, Puff Hz, Backdraft)"]
    VVDC --> RIG["VolumetricSmokeRig<br/>(Godot 4.8 Metal 4.0)"]
    VVDC --> HUD["Chief Size-Up / TIC / 4-Gas"]

    RIG --> FV["Layer A: 3x FogVolume<br/>(shader_type fog, Forward+ Metal)"]
    RIG --> RM["Layer B: Raymarched OBB +<br/>Multi-Aperture Jets + Wind Plume<br/>(Forward+ & WebGL2 Fallback)"]
```

---

## 2. Real-Time Multi-Zone Compartment Fire Physics (NIST CFAST / FDS / UL FSRI ODEs)

### 2.1 Coupled Multi-Zone State Vector
The solver (`FireZoneDynamics`, stepped at fixed `dt = 0.05 s` inside `FirePropagationEngine._step_fire()` with `MAX_STEPS_PER_FRAME` clamping, or sub-stepped twice per existing `SIM_STEP = 0.1 s` for unconditional ODE stability at 60 FPS) maintains two thermally and hydrostatically coupled zones: **`ZONE_ROOM` (`0`)** and **`ZONE_ATTIC` (`1`)**.

#### Physical Constants (SI Units)

| Symbol | Constant | Value | Reference |
| :--- | :--- | :--- | :--- |
| $T_a$ | Ambient gas temperature | $295.15\text{ K}$ ($22.0^\circ\text{C}$) | Matches `AMBIENT_C = 22.0` |
| $P_0$ | Standard atmospheric pressure | $101{,}325\text{ Pa}$ | ISA sea-level baseline |
| $R_g$ | Specific gas constant (air/flue mix) | $287.05\text{ J/(kg}\cdot\text{K)}$ | Ideal gas law $\rho = P_0 / (R_g T)$ |
| $\rho_a$ | Ambient air density at $22^\circ\text{C}$ | $1.196\text{ kg/m}^3$ | $P_0 / (R_g T_a)$ |
| $c_p$ | Isobaric specific heat of flue gas | $1.08\text{ kJ/(kg}\cdot\text{K)}$ | CFAST hot-layer average |
| $g$ | Gravitational acceleration | $9.81\text{ m/s}^2$ | Standard gravity |
| $C_d$ | Orifice vent discharge coefficient | $0.70$ | NIST SP 1026-1 (CFAST default $0.68\text{–}0.70$) |
| $\Delta H_{O_2}$ | Heat release per kg $\text{O}_2$ consumed | $13{,}100\text{ kJ/kg O}_2$ | Huggett (1980) / Drysdale / CFAST |
| $M_{O_2}/M_{\text{air}}$ | $\text{O}_2$ mass-to-volume fraction ratio | $1.1046$ | $Y_{O_2} = 1.1046 \cdot X_{O_2}$ ($X_{O_2,0} = 0.209 \Rightarrow Y_{O_2,0} = 0.2309$) |
| $\Delta H_{c,\text{syn}}$ | Effective heat of combustion (modern contents) | $21{,}500\text{ kJ/kg}$ | Blend of PUF ($25\text{ MJ/kg}$) + wood ($17\text{ MJ/kg}$) |
| $\Delta H_{c,\text{wood}}$ | Heat of combustion (structural attic wood) | $17{,}200\text{ kJ/kg}$ | Douglas fir / OSB trusses (SFPE) |
| $K_{m,\text{soot}}$ | Specific extinction coefficient (flaming soot) | $8{,}700\text{ m}^2/\text{kg}$ | Mulholland & Croarkin (2000) / FDS default |
| $K_{m,\text{pyr}}$ | Specific extinction coefficient (pyrolysis mist) | $4{,}400\text{ m}^2/\text{kg}$ | Mulholland non-flaming wood/polymer aerosol |
| $h_{w,\text{vap}}$ | Water liquid-to-steam enthalpy ($15^\circ\text{C}\to 100^\circ\text{C}$) | $2{,}613\text{ kJ/kg}$ | $4.186\times 85 + 2257\text{ kJ/kg}$ |
| $E_{\text{steam}}$ | Liquid-to-steam volumetric expansion ratio | $1{,}700$ | Standard $100^\circ\text{C}$ atmospheric expansion |
| $\sigma$ | Stefan-Boltzmann constant | $5.67\times 10^{-8}\text{ W/(m}^2\cdot\text{K}^4)$ | Floor radiative flux for flashover |

#### Exact Per-Zone State Variables (`ZoneState` struct for `ROOM` and `ATTIC`)

| Field Name | Type | Range / Units | Physical Meaning |
| :--- | :--- | :--- | :--- |
| `temp_upper_c` | `float` | `22.0 .. 1150.0` °C | Upper hot gas layer temperature $T_u$ ($T_{u,K} = T_u + 273.15$) |
| `temp_lower_c` | `float` | `22.0 .. 520.0` °C | Lower intake/ambient gas layer temperature $T_l$ |
| `o2_fraction` | `float` | `0.080 .. 0.209` mol/mol | Volume/mole fraction of $\text{O}_2$ in active combustion zone (4-gas readout $= 100\times$) |
| `fuel_pyrolyzate_kg` | `float` | `0.0 .. 45.0` kg | Accumulated unburned hydrocarbon/CO pyrolyzate mass $m_{\text{pyr}}$ in upper layer |
| `soot_mass_kg` | `float` | `0.0 .. 8.0` kg | Suspended carbonaceous/tar particulate mass $m_s$ (drives optical extinction) |
| `wood_smoke_ratio` | `float` | `0.0 .. 1.0` | Fraction of suspended smoke from structural wood pyrolysis (drives Dodson brown/tan color) |
| `hrr_kw` | `float` | `0.0 .. 14000.0` kW | Actual instantaneous chemical Heat Release Rate $\dot{Q}$ |
| `hrr_fuel_demand_kw` | `float` | `0.0 .. 18000.0` kW | Unconstrained fuel-limited demand $\dot{Q}_{\text{fuel}}$ |
| `hrr_vent_max_kw` | `float` | `40.0 .. 16000.0` kW | Kawagoe instantaneous ventilation ceiling $\dot{Q}_{\max}$ |
| `pressure_pa` | `float` | `-250.0 .. 9000.0` Pa | Net compartment gauge overpressure $\Delta P_{\text{comp}}$ (buoyancy + expansion + oscillation + backdraft) |
| `neutral_plane_y` | `float` | `0.05 .. H_zone` m | Height above zone floor where $\Delta P(y) = 0$ (meters) |
| `layer_interface_y` | `float` | `0.0 .. H_zone` m | Thermal smoke layer bottom $z_i$ above zone floor (meters) |
| `water_cooling_kw` | `float` | `0.0 .. 14000.0` kW | Instantaneous thermal extraction rate from applied water streams $\dot{Q}_w$ |
| `steam_fraction` | `float` | `0.0 .. 1.0` | Volumetric fraction of steam aerosol in upper smoke plume ($0=$ pure smoke, $1=$ pure steam) |
| `puff_hz` | `float` | `0.0 .. 0.90` Hz | Active under-ventilated breathing oscillation frequency |
| `puff_phase` | `float` | `0.0 .. TAU` rad | Instantaneous oscillator phase (drives shader & audio pressure pulse) |
| `puff_amp_pa` | `float` | `0.0 .. 28.0` Pa | Amplitude of periodic inhalation/exhalation pressure cycle |
| `regime` | `int` (`enum`) | `0 .. 6` | Active fire behavior regime (`INCIPIENT` .. `SUPPRESSION_STEAM`) |

---

### 2.2 Governing Equations (Distilled 60 FPS ODE Formulation)

Let zone floor area be $A_f = (2\text{\_half.x})(2\text{\_half.y})$, zone height be $H_z$ ($H_{\text{room}} = \text{\_ceiling\_y} - \text{\_floor\_y} \approx 2.65\text{ m}$; $H_{\text{attic}} = \max(0.65(\text{\_peak\_y} - \text{\_ceiling\_y}), 1.2)\text{ m}$), and zone volume be $V_z = A_f H_z$.

#### (1) Equation of State & Buoyancy Stack Pressure
Upper- and lower-layer gas densities follow the ideal gas law at weakly compressible atmospheric pressure (NIST SP 1026-1):

$$\rho_u = \frac{P_0}{R_g (T_u + 273.15)}, \qquad \rho_l = \frac{P_0}{R_g (T_l + 273.15)}, \qquad \Delta\rho = \max(\rho_a - \rho_u, 0)$$

At any elevation $y \in [0, H_z]$ relative to the zone floor, the hydrostatic gauge pressure differential across the exterior envelope is:

$$\Delta P(y) = \Delta P_{\text{buoy}}(y) + \Delta P_{\text{dyn}} + \Delta P_{\text{puff}} + \Delta P_{\text{ppv}} + \Delta P_{\text{bd}}$$

$$\Delta P_{\text{buoy}}(y) = \Delta\rho \cdot g \cdot (y - y_{np})$$

where:
- $\Delta P_{\text{dyn}} = \kappa_P \frac{V_z}{P_0} \text{-scaled expansion} \approx \text{clamp}\!\left(0.0045\,(\dot{Q} - \dot{Q}_{\text{loss}} - \dot{Q}_w), -18, +35\right)\text{ Pa}$ represents transient volumetric thermal expansion / steam contraction,
- $\Delta P_{\text{puff}} = A_{\text{puff}} \sin(\phi_{\text{puff}})$ is the ventilation-limited breathing oscillation (Section 2.3.3),
- $\Delta P_{\text{ppv}} \in [0, 45]\text{ Pa}$ is positive-pressure ventilation fan pressurization from `OverhaulAndVentilationController`,
- $\Delta P_{\text{bd}} \in [0, 8500]\text{ Pa}$ is the transient backdraft deflagration overpressure wave (Section 2.3.5).

#### (2) Effective Ventilation Factor & Bidirectional Orifice Flow (Kawagoe + Prahl-Emmons + Rockett)
Each aperture $k$ in a zone has geometry: type (`door`, `window`, `wall_breach`, `crack`, `eave_soffit`, `gable`, `ridge`, `roof_cut`, `ceiling_void`), open fraction $f_{\text{open},k} \in [0, 1]$, width $W_k$, sill height $y_{\text{bot},k}$, soffit height $y_{\text{top},k}$, height $H_k = y_{\text{top},k} - y_{\text{bot},k}$, and area $A_k = f_{\text{open},k} W_k H_k$.

**Baseline Envelope Leakage:** Even a fully "closed" residential structure has cracks around doors, windows, and eaves:
- Room envelope leakage: $A_{\text{leak,room}} = 0.045\text{ m}^2$, $H_{\text{eff}} = 1.0\text{ m}$ ($A\sqrt{H} \approx 0.045\text{ m}^{5/2}$).
- Attic soffit/ridge natural ventilation: $A_{\text{soffit,total}} = 0.28\text{ m}^2$ (distributed across 4 eaves) + $A_{\text{gable/ridge}} = 0.16\text{ m}^2$.

**Composite Ventilation Factor ($A_v\sqrt{H_v}$):**
$$(A\sqrt{H})_{\text{eff}} = \sum_{k \in \text{horiz}} A_k \sqrt{H_k} \;+\; 0.72 \sum_{j \in \text{roof/vert}} A_j \sqrt{\max(H_z - y_{np}, 0.4)}$$

**Kawagoe Ventilation-Controlled Maximum HRR (kW):**
$$\dot{Q}_{\max} = 1500 \cdot (A\sqrt{H})_{\text{eff}} \quad [\text{kW}]$$
*(Derived from $\dot{m}_{\text{air,max}} \approx 0.50\,A_v\sqrt{H_v}$, $Y_{O_2,0} = 0.231$, $\Delta H_{O_2} = 13{,}100\text{ kJ/kg} \Rightarrow 0.50 \times 0.231 \times 13{,}100 = 1513 \approx 1500\text{ kW}\cdot\text{m}^{-5/2}$.)*

**Neutral Plane Height ($y_{np}$, Rockett 1976 / CFAST Hydrostatic Balance):**
For a compartment with primary vertical opening(s) of sill $y_{\text{bot}}$ and soffit $y_{\text{top}}$ plus roof/ceiling exhaust area $A_{\text{roof}}$:
1. Base single-vent equilibrium ratio:
   $$r_{np} = \frac{1}{1 + \left(\frac{T_u + 273.15}{T_a + 273.15}\right)^{1/3}} \in [0.36, 0.50]$$
2. Roof-vent lift & pressurization shift:
   $$y_{np,\text{target}} = y_{\text{bot}} + r_{np} (y_{\text{top}} - y_{\text{bot}}) + 0.55 H_z \frac{A_{\text{roof}}}{A_{\text{roof}} + A_{\text{horiz}} + 0.25} - 0.022\,\Delta P_{\text{comp}}$$
   Clamped to $[0.12\,H_z,\; 0.92\,H_z]$ (and in sealed under-ventilated rooms where $A_{\text{horiz}} < 0.25\text{ m}^2$, $y_{np}$ drops linearly toward $0.18\,H_z$ as smoke fills floor-to-ceiling!).

**Piecewise Aperture Mass Flow & Velocity (Torricelli / CFAST Slabs):**
For every vertical aperture $k$:
- **Outflow slab** ($y \in [\max(y_{\text{bot},k}, y_{np}),\; y_{\text{top},k}]$, height $h_{\text{out},k}$):
  $$\Delta P_{\text{out},k} = \max\!\left(\Delta\rho\,g\cdot \tfrac{1}{2} h_{\text{out},k} + \Delta P_{\text{comp}},\; 0\right), \qquad v_{\text{out},k} = C_d \sqrt{\frac{2\,\Delta P_{\text{out},k}}{\rho_u}}$$
  $$\dot{m}_{\text{out},k} = \tfrac{2}{3} C_d W_k \rho_u h_{\text{out},k} \sqrt{\frac{2\,\Delta P_{\text{out},k}}{\rho_u}} \cdot \text{shape\_factor}(1.15)$$
- **Inflow slab** ($y \in [y_{\text{bot},k},\; \min(y_{\text{top},k}, y_{np})]$, height $h_{\text{in},k}$):
  $$\Delta P_{\text{in},k} = \max\!\left(\Delta\rho\,g\cdot \tfrac{1}{2} h_{\text{in},k} - \Delta P_{\text{comp}},\; 0\right), \qquad v_{\text{in},k} = C_d \sqrt{\frac{2\,\Delta P_{\text{in},k}}{\rho_a}}$$
  $$\dot{m}_{\text{in},k} = \tfrac{2}{3} C_d W_k \rho_a h_{\text{in},k} \sqrt{\frac{2\,\Delta P_{\text{in},k}}{\rho_a}} \cdot 1.15$$
- **Ceiling / Attic Penetration Exchange** (`ROOM -> ATTIC` through concealed voids + pulled drywall tiles):
  $$A_{\text{ceil}} = 0.08 + N_{\text{open\_tiles}} \cdot 1.44\text{ m}^2, \qquad \Delta P_{r\to a} = \Delta P_{\text{room}}(H_{\text{room}}) - \Delta P_{\text{attic}}(0)$$
  $$\dot{m}_{r\to a} = C_d A_{\text{ceil}} \sqrt{2 \rho_{u,\text{room}} \max(\Delta P_{r\to a}, 0)}$$

*(Note on crawlability compatibility: `FirePropagationEngine.get_smoke_neutral_plane_y()` exposes the visual/physics neutral plane, while `CRAWL_CLEAR_M = 1.08` can still be respected during incipient/vented fires and legitimately drops below `0.92 m` ONLY in full post-flashover or unvented blackout conditions, alerting `PlayerController.update_smoke_exposure()` to require SCBA!)*

#### (3) Combustion, $t^2$ Growth, Oxygen Starvation (CFAST LOL) & Pyrolysis ODEs
1. **Unconstrained Fuel-Limited HRR Demand ($\dot{Q}_{\text{fuel}}$):**
   Coupled to both the NFPA $t^2$ fire growth curve and the active cellular grid burning fraction $B_z = \frac{1}{20}\sum_{i \in z} \text{intensity}_i$:
   $$\dot{Q}_{t^2}(t_b) = \alpha_{\text{eff}} \cdot (t_b \cdot \text{spread\_rate})^2, \qquad \alpha_{\text{eff}} = \begin{cases} 0.0469\text{ kW/s}^2 & \text{Fast modern residential (default)} \\ 0.1876\text{ kW/s}^2 & \text{Ultra-fast synthetic / flashover surge} \\ 0.0117\text{ kW/s}^2 & \text{Medium wood / attic truss} \end{cases}$$
   To stay tightly synchronized with the `5×4` cellular fuel/wetness state (so knocking down 12 of 20 cells drops fire demand proportionally!):
   $$\dot{Q}_{\text{fuel}} = \min\!\left(\dot{Q}_{t^2}(t_b) + 180\cdot \sum_{i\in z} \text{intensity}_i,\;\; \dot{Q}_{\text{cap}} \cdot \bar{F}_z \cdot (1 - 0.85 \bar{W}_z)\right)$$
   where $\bar{F}_z$ is mean remaining fuel in zone $z$, $\bar{W}_z$ is mean wetness, and $\dot{Q}_{\text{cap}} = 7500\text{ kW}$ (single room) / $4500\text{ kW}$ (attic).

2. **Oxygen Quenching Factor (CFAST Smooth Lower Oxygen Limit Ramp):**
   Let $X_{\text{LOL}} = 0.100$ (flaming extinction threshold) and $X_{\text{crit}} = 0.155$ (onset of ventilation starvation):
   $$\chi_{O_2} = \text{smoothstep}(X_{\text{LOL}},\; X_{\text{crit}},\; X_{O_2}) = \text{clamp}\!\left(\frac{X_{O_2} - 0.100}{0.055}, 0, 1\right)^2 \!\left(3 - 2\,\text{clamp}\!\left(\frac{X_{O_2} - 0.100}{0.055}, 0, 1\right)\right)$$
   **Actual Flaming Heat Release Rate:**
   $$\dot{Q} = \min\!\left(\dot{Q}_{\text{fuel}} \cdot \chi_{O_2},\;\; \dot{Q}_{\max} \cdot \left(0.35 + 0.65\,\chi_{O_2}\right)\right) + \dot{Q}_{\text{smolder}}$$
   where $\dot{Q}_{\text{smolder}} = 85\text{ kW} \cdot B_z \cdot \text{smoothstep}(0.075, 0.11, X_{O_2})$ maintains glowing ember bed heat during oxygen starvation!

3. **Oxygen Volume Fraction ODE ($dX_{O_2}/dt$):**
   Let active zone gas mass $m_z = \rho_u V_u + \rho_l V_l$ (with floor clamp $m_z \ge 12\text{ kg}$ for numerical stability):
   $$\frac{dX_{O_2}}{dt} = \frac{1}{m_z} \left[ \dot{m}_{\text{in}} (0.209 - X_{O_2}) \;-\; \frac{\dot{Q}}{1.1046 \cdot \Delta H_{O_2}} \right]$$
   *(Check: at $\dot{Q} = 2000\text{ kW}$, $\dot{m}_{O_2} = 0.153\text{ kg/s}$; in a closed $95\text{ kg}$ room with $\dot{m}_{\text{in}} \approx 0.04\text{ kg/s}$, $dX_{O_2}/dt \approx -0.00145\text{ s}^{-1}$, depleting $0.209 \to 0.130$ in $\sim 54\text{ s}$ — or $\sim 28\text{ s}$ during rapid growth!)*

4. **Unburned Fuel Pyrolyzate Mass ODE ($dm_{\text{pyr}}/dt$):**
   Even when flaming combustion is choked by low $\text{O}_2$, high upper-layer radiation continues thermally decomposing furniture & structural wood above $T_{\text{pyr}} = 210^\circ\text{C}$:
   $$\dot{m}_{\text{pyr,gen}} = k_{\text{pyr}} A_f \bar{F}_z (1 - 0.90\bar{W}_z) \cdot \max\!\left(\frac{T_u - 210.0}{400.0},\; 0\right)^{1.35} \quad [\text{kg/s}]$$
   with $k_{\text{pyr}} = 0.011\text{ kg/(s}\cdot\text{m}^2)$ (producing $\sim 0.33\text{ kg/s}$ fuel vapor in a $30\text{ m}^2$ room at $610^\circ\text{C}$!).
   - Fuel consumed by flaming combustion: $\dot{m}_{f,\text{burn}} = \dot{Q} / \Delta H_c$.
   - Excess unburned pyrolyzate enters the smoke layer and either vents out or accumulates:
   $$\frac{dm_{\text{pyr}}}{dt} = \max\!\left(\dot{m}_{\text{pyr,gen}} - \dot{m}_{f,\text{burn}},\; 0\right) \;-\; \dot{m}_{\text{out}} \frac{m_{\text{pyr}}}{m_u} \;-\; \dot{m}_{\text{bd,burn}}$$
   - **Pyrolyzate Fuel Mass Fraction (Fleischmann/Gottuk Backdraft Criterion):**
     $$Y_f = \frac{m_{\text{pyr}}}{\max(m_u,\; 8.0)}$$
     When $Y_f \ge 0.16$ (for a typical room upper-layer mass $m_u \approx 22\text{ kg}$, that is $m_{\text{pyr}} \ge 3.5\text{ kg}$), the upper smoke layer is **within/above the rich flammability envelope** and primed for backdraft upon sudden air introduction!

5. **Soot & Wood-Pyrolysis Fraction ODE ($dm_s/dt$):**
   Soot yield $y_s$ increases steeply as combustion becomes under-ventilated (Tewarson / NIST FDS equivalence-ratio scaling):
   $$y_s = \begin{cases} 0.025 + 0.095\,(1 - \chi_{O_2}) & \text{ATTIC (structural wood, } y_s \in [0.025, 0.12]) \\ 0.085 + 0.175\,(1 - \chi_{O_2}) & \text{ROOM (modern synthetic PUF + wood, } y_s \in [0.085, 0.26]) \end{cases}$$
   $$\frac{dm_s}{dt} = y_s\,\dot{m}_{\text{pyr,gen}} - \dot{m}_{\text{out}} \frac{m_s}{m_u} - k_{\text{wash}}\,\dot{m}_{w,\text{eff}}\,m_s$$
   **Mulholland Optical Extinction Coefficient ($\sigma_t$, $\text{m}^{-1}$):**
   $$C_s = \frac{m_s}{\max(V_u, 4.0)}, \qquad \sigma_t = \left[K_{m,\text{soot}}(1 - w_{\text{pyr}}) + K_{m,\text{pyr}} w_{\text{pyr}}\right] C_s$$
   *(Directly feeds the Beer-Lambert absorption coefficient in both `FogVolume` and raymarched OBB shaders!)*

#### (4) Energy Balance, Water Suppression & Steam Conversion ODEs
1. **Water Thermal Extraction ($\dot{Q}_w$, UL FSRI / Särdqvist / Grimwood):**
   From `apply_water_stream(origin, dir, delta, nozzle_psi)`:
   - 1.75" nozzle mass flow rate calibrated to Portland Engine 9 pump PSI (`100–125 PSI` $\approx 150\text{ GPM} = 9.46\text{ kg/s}$):
     $$\dot{m}_w = 9.46 \sqrt{\frac{\text{nozzle\_psi}}{125.0}} \quad [\text{kg/s}]$$
   - Droplet vaporization efficiency $\eta_w \in [0.0, 0.48]$ scales with hot-layer temperature and stream hit fraction $f_{\text{hit}} \in [0, 1]$ (fraction of water path inside burning/hot cells):
     $$\eta_w = f_{\text{hit}} \cdot \text{clamp}\!\left(0.14 + 0.34 \cdot \text{smoothstep}(120.0,\; 520.0,\; T_u),\; 0.0,\; 0.48\right)$$
   - Instantaneous cooling power (kW):
     $$\dot{Q}_w = \eta_w \cdot \dot{m}_w \cdot h_{w,\text{vap}} = \eta_w \cdot \dot{m}_w \cdot 2613.0 \quad [\text{kW}]$$
     *(At 125 PSI, $f_{\text{hit}} = 1.0$, $T_u = 550^\circ\text{C}$: $\eta_w = 0.48 \Rightarrow \dot{Q}_w = 11{,}865\text{ kW} \approx 11.9\text{ MW}$, overwhelming a 4.5 MW residential fire in 1.5–3.0 s!)*
   - Vaporized steam mass rate & volumetric expansion rate:
     $$\dot{m}_{\text{steam}} = \eta_w \cdot \dot{m}_w, \qquad \dot{V}_{\text{steam}} = \dot{m}_{\text{steam}} \cdot \frac{1700}{1000} = 1.70\,\dot{m}_{\text{steam}}\; [\text{m}^3/\text{s}]$$

2. **Upper & Lower Layer Temperature ODEs ($dT_u/dt$, $dT_l/dt$):**
   Let wall/ceiling conductive+radiative heat loss coefficient $h_k \approx 0.024\text{ kW/(m}^2\cdot\text{K)}$ (gypsum drywall thermal inertia), radiative fraction $\chi_r = 0.35$, upper-layer boundary contact area $A_{u,\text{wall}}$:
   $$\dot{Q}_{\text{wall}} = h_k A_{u,\text{wall}}(T_u - T_a) + 0.001 \cdot \epsilon_g \sigma A_f \left(T_{u,K}^4 - T_{a,K}^4\right)$$
   $$\dot{Q}_{\text{vent}} = \dot{m}_{\text{out}} c_p (T_u - T_a) + \dot{m}_{r\to a} c_p (T_{u,\text{room}} - T_{u,\text{attic}})$$
   $$\frac{dT_u}{dt} = \frac{(1 - 0.15\chi_r)\dot{Q} + \dot{Q}_{\text{in,from\_below}} - \dot{Q}_{\text{wall}} - \dot{Q}_{\text{vent}} - \dot{Q}_w}{\max(m_u, 10.0) \cdot c_p}$$
   $$\frac{dT_l}{dt} = \frac{0.18\,\chi_r \dot{Q} + h_{\text{mix}}(T_u - T_l) - \dot{m}_{\text{in}} c_p (T_l - T_a) - 0.25\,\dot{Q}_w}{\max(m_l, 12.0) \cdot c_p}$$

3. **Steam Volume Fraction ODE ($df_{\text{steam}}/dt$ — Chief's "Reading Water" Engine):**
   $$\frac{df_{\text{steam}}}{dt} = \frac{\dot{V}_{\text{steam}}}{0.32\,V_u + 6.0}(1 - f_{\text{steam}}) - \left(\frac{\dot{m}_{\text{out}}}{m_u} + 0.18\right) f_{\text{steam}}$$
   *(Numerical check: when a 1.75" line hits a $550^\circ\text{C}$ compartment, $\dot{m}_{\text{steam}} \approx 3.8\text{ kg/s} \Rightarrow \dot{V}_{\text{steam}} \approx 6.5\text{ m}^3/\text{s}$; with $0.32 V_u + 6 \approx 15\text{ m}^3$, $f_{\text{steam}}$ climbs from `0.00 -> 0.72` in **1.9 seconds**!)*

4. **Layer Interface Height ODE ($dz_i/dt$):**
   Driven by Heskestad plume entrainment pumping mass into the upper layer vs. vent exhaust:
   $$\dot{m}_{\text{plume}} = 0.071\,\dot{Q}_c^{1/3}\,z_i^{5/3} \quad (\dot{Q}_c = 0.70\,\dot{Q})$$
   $$\frac{dz_i}{dt} = \frac{\dot{m}_{\text{out}} + \dot{m}_{r\to a} + \dot{m}_{\text{ppv}} - \dot{m}_{\text{plume}}}{\rho_u A_f}$$
   Syncs directly back to `FirePropagationEngine._smoke_fill = clampf((H_room - z_i) / (H_room - 0.45), 0.0, 1.0)`.

---

### 2.3 Exact Ventilation & Flow-Path State Machine (All 6 Regimes + VVDC Mapping)

Every physics tick classifies each zone into an explicit fire behavior regime (`enum FireRegime`), producing deterministic state transitions and Dodson VVDC smoke signatures:

| Regime (`enum`) | Trigger Conditions | Physics Behavior | Dodson VVDC Visual Signature |
| :--- | :--- | :--- | :--- |
| **`0: INCIPIENT`** | Active fire, $T_u < 160^\circ\text{C}$, $X_{O_2} > 0.185$, $\dot{Q} < 250\text{ kW}$ | Open-air fuel-limited heating; moisture driven off contents | **Vol:** Low (`0.15–0.30`) · **Vel:** Slow laminar (`0.4–1.0 m/s`, `turb = 0.12`) · **Dens:** Thin wispy (`σ_t < 0.4 m⁻¹`) · **Col:** White / pale blue-grey (`#D4D9DF`) |
| **`1: FUEL_LIMITED`** | $160^\circ\text{C} \le T_u < 450^\circ\text{C}$, $X_{O_2} \ge 0.140$, open vent or ample $O_2$ | Classic $\alpha t^2$ growth; rising neutral plane stratification | **Vol:** Moderate (`0.35–0.65`) · **Vel:** Buoyant rising (`1.2–2.8 m/s`, `turb = 0.35`) · **Dens:** Medium (`σ_t 0.6–1.8 m⁻¹`) · **Col:** Light-to-medium grey darkening to charcoal (`#7A7D82 -> #363537`) |
| **`2: ATTIC_EAVE_PUSH`** | `ATTIC` $T_u \ge 195^\circ\text{C}$ OR attic burning cells $\ge 1$, prior to roof burn-through | Smoke/heat leaks through ceiling penetrations; structural trusses & rafters pyrolyze at $210\text{–}310^\circ\text{C}$ | **Vol:** Building along entire roofline (`0.45–0.85`) · **Vel:** Pressurized horizontal jet from soffits, eaves, gable louvers & ridge vents (`1.8–4.2 m/s`, `turb = 0.55`) · **Dens:** Thick (`σ_t 1.8–3.2 m⁻¹`) · **Col:** **Distinctive Tan / Structural-Wood Brown** (`#6E4F35 -> #4D331E`, Dodson's structural collapse warning!) |
| **`3: VENT_LIMITED` ("Pumping / Breathing")** | $X_{O_2} < 0.140$ AND $T_u \ge 340^\circ\text{C}$ (typically $450\text{–}700^\circ\text{C}$) AND $A_{\text{open}} < 1.2\text{ m}^2$ | Flaming chokes ($\chi_{O_2} \to 0.15$) while high heat continues heavy pyrolysis ($m_{\text{pyr}} \uparrow$, $Y_f \to 0.16+$). **Pressure oscillator activates at $0.35\text{–}0.85\text{ Hz}$!** | **Vol:** Full box, banked to floor (`0.85–1.0`) · **Vel:** **Rhythmic pulsing/breathing** (`0.35–0.85 Hz` sucking in through cracks then puffing out pressurized jets at `2.0–4.5 m/s`, `turb = 0.78`) · **Dens:** **Ultra-dense opaque** (`σ_t 3.5–6.0 m⁻¹`) · **Col:** **Thick oily black / dark brownish-black ("Black Fire")** (`#141211`) |
| **`4: FLASHOVER` (Ventilation-Induced Growth)** | Room $T_u \ge 600^\circ\text{C}$ OR $\dot{q}''_{\text{floor}} \ge 20\text{ kW/m}^2$ (accelerated within **6–14 s** after opening door/window on `VENT_LIMITED`!) | Sudden $\text{O}_2$ drives $\dot{Q} \to 1500 A_v\sqrt{H_v}$; rollover flame tongues race across ceiling; all un-wetted cells ignite | **Vol:** Massive pressurized volume (`1.0`) · **Vel:** **Roaring turbulent exhaust** out top 2/3 of doors/windows (`4.5–8.5 m/s`, `turb = 0.96`) + crisp bottom 1/3 intake curl! · **Dens:** Thickest black (`σ_t 4.5–7.5 m⁻¹`) with **internal incandescent orange fire glow shining from within!** · **Col:** Jet-black turbulent carbon + molten orange core (`#0E0D0D` + glow) |
| **`5: BACKDRAFT` (Smoke Explosion)** | Compound gate (see §2.3.5): `o2 < 0.135` + `Y_f >= 0.16` + `T_u >= 420°C` + sudden large opening ($\Delta A \ge 1.2\text{ m}^2$) + **no prior roof vent** ($A_{\text{roof}} < 0.8\text{ m}^2$) | **Phase A (`1.5–3.0 s`):** Dramatic floor-level gravity current suction INWARD. **Phase B (`0.4–1.2 s`):** Violent deflagration, `2.5–8.5 kPa` shockwave blows adjacent intact windows, `5–11 m` fireball erupts out opening! **Phase C:** Transitions to `FLASHOVER`. | **Phase A:** Smoke violently **pulled backward** into doorway, eerie sudden quiet before roar! · **Phase B:** **Explosive pressurized rolling orange-white fireball** enveloped in pitch-black vortex ring (`v = 14–22 m/s`) · Adjacent glass shatters outward! |
| **`6: SUPPRESSION_STEAM` ("Reading Water")** | `water_cooling_kw > 0.65 * hrr_kw` AND `steam_fraction >= 0.35` (within **1.5–3.0 s** of 1.75" stream hitting seat of fire!) | Water absorbs `2.613 MJ/kg`, collapses $\dot{Q}$, drops $T_u$ below $260^\circ\text{C}$, floods plume with $1700:1$ condensing steam | **Vol:** Brief volumetric billow then steady decay · **Vel:** **Exit velocity plunges sharply** (`5.5 m/s -> 1.2–2.2 m/s`, `turb: 0.92 -> 0.28`, turbulent churn becomes soft lazy rolling billow) · **Dens:** Softens from opaque soot to translucent vapor · **Col:** **Rapid shift from black/brown to bright white / soft light-grey steam** (`#CFD6DC -> #EAEFF3`) — visible to the Battalion Chief from 60 m away! |

---

### 2.3.1 Thermal Glass Breakage Model (Pagni & Joshi 1991)
Instead of windows failing only when cell intensity arbitrarily exceeds `0.93`, each closed window vent $v$ integrates pane center temperature $T_{g,\text{center}}$ vs. frame-shaded edge temperature $T_{g,\text{edge}}$:
$$\frac{dT_{g,\text{center}}}{dt} = \frac{h_{\text{conv}}(T_{u,\text{local}} - T_{g,\text{center}}) + \epsilon_g \sigma (T_{u,\text{local},K}^4 - T_{g,\text{center},K}^4)}{c_{p,g} \rho_g \delta_g}$$
$$\frac{dT_{g,\text{edge}}}{dt} = 0.14 \frac{dT_{g,\text{center}}}{dt} \quad (\text{frame shading heat sink})$$
with glass thermal mass $c_{p,g}\rho_g\delta_g \approx 8.4\text{ kJ/(m}^2\cdot\text{K)}$ (4 mm residential float glass).
- **Failure Criterion:** Window thermally fractures and vents when $\Delta T_g = T_{g,\text{center}} - T_{g,\text{edge}} \ge \Delta T_{\text{crit}}$ (sampled per window in $[75^\circ\text{C}, 98^\circ\text{C}]$ for residential single/double pane; Pagni & Joshi 1991) OR when overpressure $\Delta P_{\text{comp}} \ge 1{,}800\text{ Pa}$ (backdraft shockwave!).
- **Action:** Calls existing `_open_vent(v)` $\to$ `destructible.trigger_window_blowout(v["pos"])` AND injects $\Delta A_v = 1.43\text{ m}^2$ into `FireZoneDynamics`, triggering bidirectional flow path or backdraft check!

### 2.3.2 Ventilation-Limited Pulsing / "Breathing" Oscillator (`0.35–0.85 Hz`)
When `ZONE_ROOM` enters `REGIME_VENT_LIMITED` ($X_{O_2} < 0.140$, $T_u \ge 340^\circ\text{C}$, restricted venting), hydrodynamic coupling between thermal expansion, periodic oxygen inhalation through cracks, and intermittent combustion bursts locks the compartment into a self-sustained oscillation (Fleischmann / NIST NFRL pulsing compartment regime):
$$f_{\text{breath}} = \text{clamp}\!\left(0.35 + 0.50 \cdot \text{clamp}\!\left(\frac{T_u - 340.0}{340.0}, 0, 1\right) \cdot \sqrt{\frac{80.0}{\max(V_z, 30.0)}},\;\; 0.35,\;\; 0.85\right)\text{ Hz}$$
$$\frac{d\phi_{\text{puff}}}{dt} = 2\pi f_{\text{breath}}, \qquad A_{\text{puff}} = 18.0\text{ Pa} \cdot \text{smoothstep}(0.145, 0.105, X_{O_2}) \cdot \text{smoothstep}(320.0, 480.0, T_u)$$
$$\Delta P_{\text{puff}} = A_{\text{puff}} \cdot \left(\sin\phi_{\text{puff}} + 0.25 \sin(2\phi_{\text{puff}} + 0.4)\right)$$
- **On Negative Half-Cycle ($\Delta P_{\text{puff}} < 0$):** Aperture smoke puffs visibly recoil/pause and cool air is pulled inward through window/door cracks.
- **On Positive Half-Cycle ($\Delta P_{\text{puff}} > 0$):** Sharp pressurized bursts of dense black smoke puff outward from door jambs, window cracks, and eaves, synchronized with low-frequency muffled combustion thump in `_fire_player`!

### 2.3.3 Door-Open Rapid Ventilation-Induced Fire Growth & Flashover (`6–14 s`)
When `destructible_mgr` emits `door_forced`, `window_shattered`, or `wall_breached` on a ventilation-limited room (without triggering backdraft, e.g. $Y_f < 0.16$ or $X_{O_2} \in [0.11, 0.145]$):
1. `register_aperture_opened(pos, normal, area_m2, height_m, kind)` adds the opening immediately to `ZONE_ROOM`.
2. $\dot{Q}_{\max}$ jumps instantaneously from $\sim 120\text{ kW}$ to $1500 \times 1.89\sqrt{2.08} \approx 4{,}100\text{ kW}$.
3. Bidirectional flow path establishes within `0.8 s`: cool intake air floods bottom third ($\dot{m}_{\text{in}} \approx 1.1\text{–}1.4\text{ kg/s}$), rapidly lifting $X_{O_2}$ above $0.14 \to 0.17$.
4. Pre-accumulated $m_{\text{pyr}}$ burns in an **ultra-fast oxygen-recovery surge**:
   $$\dot{Q}_{\text{recovery}} = \min\!\left(\frac{m_{\text{pyr}}}{\tau_{\text{mix}}} \Delta H_c,\;\; \dot{Q}_{\max}\right), \qquad \tau_{\text{mix}} = 5.5\text{ s}$$
5. Upper-layer temperature surges from $\sim 460^\circ\text{C} \to \ge 600^\circ\text{C}$ and floor radiative flux exceeds $20\text{ kW/m}^2$ within **6–14 seconds** (matching UL FSRI's $<10\text{ s}$ transition from untenability to full-room flashover once fresh air reaches the fire seat!).
6. Ceiling rollover flames ignite across `ROOM` cells at $T_u \ge 520^\circ\text{C}$, and `_trigger_flashover()` fires at $T_u \ge 600^\circ\text{C}$ (emitting existing `flashover_started` signal!).

### 2.3.4 Backdraft / Smoke Explosion Trigger & 3-Phase Dynamics
**Exact Trigger Gate** (evaluated inside `register_aperture_opened()` whenever a new horizontal opening adds $\Delta A \ge 1.2\text{ m}^2$):
```gdscript
var backdraft_primed: bool = (
    room.o2_fraction < 0.135
    and room.fuel_pyrolyzate_kg >= maxf(3.2, 0.16 * room.upper_mass_kg)   # Y_f >= 0.16 (Fleischmann/Gottuk)
    and room.temp_upper_c >= 420.0
    and room.roof_vent_area_m2 < 0.80                                     # Vertical roof vent relieves pyrolyzates & prevents backdraft!
)
```
When triggered on aperture $k$:
- **Phase A — Gravity Current Air Inrush (`t_bd in [0.0, T_inrush]`, where $T_{\text{inrush}} = \text{clamp}(L_{\text{room}} / v_{gc},\; 1.5,\; 3.0)\text{ s}$):**
  - Gravity current speed (Fleischmann et al. 1994): $g' = g \frac{\rho_a - \rho_u}{\rho_a}$, $v_{gc} = 0.38\sqrt{g' H_k}$ (augmented by initial negative suction surge $\to 2.2\text{–}3.6\text{ m/s}$).
  - Visual/Audio cue: `backdraft_imminent.emit(aperture_pos, T_inrush)` fires; aperture shader sets `inrush_pull = 1.0`, **visibly sucking smoke backward into the doorway**, silencing crackle into a sharp hissing vacuum draft!
- **Phase B — Premixed Deflagration & Shockwave (`t_bd in [T_inrush, T_inrush + 1.1 s]`):**
  - `backdraft_detonated.emit(aperture_pos, aperture_out, peak_pressure_pa)` fires.
  - Rapid combustion of $0.65\,m_{\text{pyr}}$ releases a transient energy pulse generating overpressure $\Delta P_{\text{bd}}(s) = \Delta P_{\text{peak}} \cdot \sin(\pi s)^2 \cdot e^{-1.8 s}$ with $\Delta P_{\text{peak}} \in [2800, 8200]\text{ Pa}$ ($s \in [0, 1]$).
  - Because $\Delta P_{\text{bd}} > 1800\text{ Pa}$, **all adjacent closed windows blow outward simultaneously** via `destructible.trigger_window_blowout()`!
  - Erupts a volumetric rolling fireball lobe `6–11 m` out the opening at $v_{\text{ej}} = 14\text{–}22\text{ m/s}$ + seismic camera impulse + deep sub-bass boom!
- **Phase C — Post-Backdraft Flashover (`t_bd > T_inrush + 1.1 s`):**
  - $m_{\text{pyr}}$ depleted by 65%, $T_u$ jumps to $820\text{–}980^\circ\text{C}$, and the compartment transitions smoothly into fully ventilated `REGIME_FLASHOVER`.

### 2.3.5 Roof Ventilation & PPV Fan Coupling (Existing Ecosystem Integration)
- **`register_roof_ventilation(world_pos: Vector3, area_m2: float = 1.44)`** (already queried by `ladders_and_ventilation.gd:1025`!):
  - Adds a vertical exhaust vent of area `area_m2` (4×4 ft coffin/trench cut = $1.49\text{ m}^2$) to `ZONE_ATTIC` (and coupled through open ceiling tiles to `ZONE_ROOM`).
  - Immediately raises `roof_vent_area_m2`, **disarming the backdraft trigger** by bleeding unburned $m_{\text{pyr}}$ and excess stack pressure vertically out the roof!
  - Lifts `neutral_plane_y` upward by $0.45\text{–}0.85\text{ m}$, brightening interior visibility and shifting the flow path skyward.
- **`register_ppv_airflow(active: bool, pressure_pa: float = 32.0, flow_m3s: float = 6.5)`** (hooked from `overhaul_and_ventilation.gd`):
  - Injects $\Delta P_{\text{ppv}}$ and clean ambient air mass $\dot{m}_{\text{ppv}} = \rho_a \cdot \text{flow\_m3s}$ into `ZONE_ROOM`, accelerating smoke exhaust out downwind openings and lifting $X_{O_2} \to 0.209$ (while realistically warning that PPV on an unknocked fire accelerates $\dot{Q}$ if water isn't applied!).

---

## 3. True Volumetric Smoke Rendering on Godot 4.8 Metal 4.0 Forward+ (`45–60 FPS` Budget)

### 3.1 Why a Dual-Layer Hybrid Architecture?
Godot 4.8's native `FogVolume` (Forward+ compute froxel grid) provides **unmatched real-time light scattering** — fire `OmniLight3D`s (`light_volumetric_fog_energy = 3.2`), Engine 9 red/blue strobes, headlights, sunlight shafts, and the firefighter's Streamlight beam all scatter physically through localized smoke volumes! However, `FogVolume` alone has three known architectural constraints:
1. Froxel depth caps at `Environment.volumetric_fog_length = 115.0 m` (`weather_lighting.gd:964`), so distant smoke columns visible from blocks away (400–900 m) cannot rely on froxels.
2. Froxel voxel resolution is intentionally soft (great for ambient compartment smoke, doorway spill, and flashlight beams, but too coarse for razor-sharp boiling Kelvin-Helmholtz curls exiting a 1.1 m window or 15 cm soffit slit).
3. `FogVolume` (`shader_type fog`) is **Forward+ / Mobile only — unsupported in WebGL2 (`gl_compatibility`)**.

**Wave 15S Solution — Hybrid 2-Layer Volumetric Pipeline:**
- **Layer A (`FogVolume` + `volumetric_smoke_froxel.gdshader`, Forward+ Metal 4.0 only):** Localized hardware volumetric froxels inside the room, attic/eaves collar, and near-facade rollout spill zone ($\le 115\text{ m}$ from camera), delivering true volumetric light shafts, flashlight beams cutting through swirling smoke, and glowing firelight bouncing inside the room smoke bank.
- **Layer B (`volumetric_smoke_raymarch.gdshader` + upgraded `volumetric_fire_smoke.gdshader`, Forward+ AND WebGL2):**
  1. **Raymarched OBB Volumetric Volumes** (Interior Room Ceiling Layer + Doorway Spill + Rooftop Thermal Plume Core) with **Beer-Lambert absorption**, **Dual-Lobe Henyey-Greenstein solar phase scattering**, **Beer-Powder multiple-scattering**, **depth-buffer soft intersections**, and **dynamic internal orange fire-glow volumetric scattering**.
  2. **Multi-Aperture Instanced Volumetric Emitters** (Eave/Soffit Slits, Gable/Ridge Vents, Window Split Outflow/Intake, Doorway Bidirectional Flow Path + Backdraft Fireball Lobe) rendered via compact `MultiMeshInstance3D` draw calls on `VFX_LAYER = 8` (excluded from Engine 9 side mirrors!).

---

### 3.2 Shared Procedural 3D Curl-FBM Noise Atlas (`128 KB` VRAM!)
Generated once at startup on CPU (`VolumetricSmokeRig._build_curl_fbm_volume()`) as a single seamless `32×32×32` `ImageTexture3D` (`Image.FORMAT_RGBA8` $\Rightarrow 32^3 \times 4 = 131{,}072\text{ bytes} = 128\text{ KB}$ VRAM!):
- **`R` channel:** 3-octave seamless Simplex-Worley inverted billow FBM density ($0.0\text{–}1.0$, crisp billowing cauliflower crowns!).
- **`G, B, A` channels:** Precomputed divergence-free **3D Curl Noise** velocity perturbation $\nabla \times \vec{\Psi}$, mapped from $[-1, 1] \to [0, 1]$!

**Metal 4.0 Win:** Precomputing curl vectors into `GBA` turns expensive 6-tap finite-difference curl math into **1 single hardware trilinear `textureLod()` fetch** per raymarch step or froxel! Zero Apple Silicon ALU/register pressure.

---

### 3.3 Layer A: Native Godot 4.8 `FogVolume` + `volumetric_smoke_froxel.gdshader`

#### WeatherLightingController Integration (`weather_lighting.gd` — 6-Line Hook)
Currently `weather_lighting.gd:940` disables `env.volumetric_fog_enabled` in clear midday weather. Wave 15S adds:
```gdscript
var fire_volumetric_fog_requested: bool = false
```
In `WeatherLightingController.apply_all()`:
- `var vf_weather := (not _web_compat) and (is_raining or fog_f > 0.45 or night_factor > 0.42 or golden_shaft_w > 0.05)`
- `var vf_needed := vf_weather or ((not _web_compat) and fire_volumetric_fog_requested)`
- `env.volumetric_fog_enabled = vf_needed`
- `env.volumetric_fog_density = vf_target_density * vf_ramp if vf_weather else 0.0` *(CRITICAL: zero global fog density in clear midday so ONLY the fire's localized `FogVolume` boxes render fog, preserving crisp PNW skies and locked 60 FPS!)*
- `VolumetricSmokeRig` toggles `fire_volumetric_fog_requested = (active and cam_dist < 130.0 and is_forward_plus)`.

#### 3 Tightly-Bounded `FogVolume` Nodes (`SHAPE_BOX`)
1. **`FV_Room_Smoke`:** Fitted tightly to `(2 * _half.x + 1.2, room_h + 0.4, 2 * _half.y + 1.2)` — interior stratified smoke layer + doorway spill.
2. **`FV_Attic_Eave_Collar`:** Fitted to `(_outer.size.x + 2.8, (_peak_y - _ceiling_y) + 1.2, _outer.size.y + 2.8)` — attic void + overhanging soffit/eave spill collar.
3. **`FV_Facade_Rollout`:** Fitted dynamically around the active venting facade (`size <= 16 × 10 × 12 m`) — captures real headlights, red/blue strobes, and sunbeams scattering through exterior smoke!

*(All three `FogVolume`s remain strictly `visible = false` when no fire is active or camera $> 130\text{ m}$ $\Rightarrow$ `0.00 ms` idle cost!)*

#### Core `volumetric_smoke_froxel.gdshader` Algorithm (`shader_type fog`)
```glsl
shader_type fog;

uniform sampler3D curl_fbm_vol : filter_linear, repeat_enable;
uniform float clock = 0.0;
uniform vec3 wind_vel = vec3(1.5, 0.0, 0.0);
uniform vec3 vvdc_albedo = vec3(0.06, 0.055, 0.052);   // Linear RGB (black -> brown -> grey -> white steam)
uniform float vvdc_density = 0.0;                      // Extinction density mapped from Mulholland sigma_t
uniform float vvdc_turbulence = 0.5;                   // 0=laminar, 1=angry turbulent churn
uniform float vvdc_velocity = 2.0;                     // Exit flow speed (m/s)
uniform float vvdc_steam_mix = 0.0;                    // 0=soot, 1=white steam
uniform float neutral_plane_uvw_y = 0.45;              // Normalized [0..1] neutral plane inside volume
uniform float puff_wave = 0.0;                         // [-1..+1] breathing pulse from FireZoneDynamics
uniform vec4 fire_glow_a = vec4(0.0);                  // xyz world pos, w linear strength
uniform vec4 fire_glow_b = vec4(0.0);

void fog() {
    // Smooth elliptical-box SDF envelope so volume edges never show hard box walls
    vec3 edge = smoothstep(vec3(0.0), vec3(0.14), UVW) * smoothstep(vec3(1.0), vec3(0.86), UVW);
    float env_mask = edge.x * edge.y * edge.z * step(0.0, -SDF);
    if (env_mask <= 0.002 || vvdc_density <= 0.002) {
        DENSITY = 0.0;
        ALBEDO = vec3(0.0);
        EMISSION = vec3(0.0);
    } else {
        // 1st tap: macro FBM + curl displacement vector (GBA)
        vec3 flow = (wind_vel * 0.14 + vec3(0.0, vvdc_velocity * 0.22, 0.0)) * clock;
        vec3 p0 = WORLD_POSITION * 0.18 - flow;
        vec4 s0 = textureLod(curl_fbm_vol, p0, 0.0);
        vec3 curl = (s0.gba * 2.0 - 1.0) * mix(0.06, 0.42, vvdc_turbulence);

        // 2nd tap: curl-warped turbulent detail billow
        float n1 = textureLod(curl_fbm_vol, p0 * 2.15 + curl - vec3(0.0, clock * (0.18 + 0.45 * vvdc_turbulence), 0.0), 0.0).r;
        float billow = clamp(s0.r * 0.60 + n1 * 0.48 - 0.12, 0.0, 1.0);

        // Vertical stratification across neutral plane + breathing pulse modulation
        float np_shift = clamp(neutral_plane_uvw_y - puff_wave * 0.08, 0.05, 0.92);
        float layer_mask = smoothstep(np_shift - 0.12, np_shift + 0.16, UVW.y + (billow - 0.5) * 0.18);
        float d = vvdc_density * env_mask * layer_mask * (0.35 + 1.15 * billow) * (1.0 + 0.22 * puff_wave);

        // Internal incandescent fire glow scattering INSIDE thick dark smoke!
        vec3 da = WORLD_POSITION - fire_glow_a.xyz;
        vec3 db = WORLD_POSITION - fire_glow_b.xyz;
        float g_raw = fire_glow_a.w / (1.0 + dot(da, da) * 0.24) + fire_glow_b.w / (1.0 + dot(db, db) * 0.12);
        float inner_scatter = exp(-d * 0.35) * (0.35 + 1.15 * billow) * (1.0 - 0.65 * vvdc_steam_mix);
        vec3 fire_em = vec3(1.0, 0.30, 0.04) * g_raw * inner_scatter * 0.42;

        DENSITY = d;
        ALBEDO = mix(vvdc_albedo, vec3(0.84, 0.87, 0.90), vvdc_steam_mix);
        EMISSION = fire_em;
    }
}
```
*(2 texture fetches per froxel; `ALBEDO` automatically interacts with `Sun_Directional`, `Fire_Light_0..2`, headlights, and Streamlight flashlight via Godot's froxel lighting compute pass!)*

---

### 3.4 Layer B: Hybrid Raymarched Volumetric Plume Shader (`volumetric_smoke_raymarch.gdshader`)

Used for:
1. **Interior Room / Doorway Raymarched OBB** (upgraded `Fire_RoomSmoke`, always active on WebGL2 and augmenting `FogVolume` with razor-sharp neutral-plane billows on Metal 4.0!).
2. **High-Detail Exterior Rollout & Rooftop Thermal Plume OBB** (covers buoyant thermal column from roof ridge up to 90 m altitude, bent smoothly by `weather_ctrl` wind vector `_wind`!).

#### Radiative Transfer Physics Implemented Per Raymarch Step
At ray sample position $\mathbf{p}_i = \mathbf{o} + \hat{\mathbf{d}}\,t_i$ with step length $\Delta t$ (blue-noise / interleaved gradient noise jittered to eliminate slicing artifacts):

1. **Beer-Lambert Optical Extinction & Transmittance:**
   $$\tau_i = \sigma_t(\mathbf{p}_i)\,\Delta t, \qquad T_{\text{step}} = e^{-\tau_i}$$
2. **Dual-Lobe Henyey-Greenstein Solar Phase Function** ($\mu = \hat{\mathbf{d}}\cdot\hat{\mathbf{l}}_{\text{sun}}$, $g_1 = 0.58$ forward silver-lining lobe, $g_2 = -0.22$ back-scatter lobe, blend $w = 0.72$):
   $$\Phi_{HG}(\mu, g) = \frac{1 - g^2}{4\pi (1 + g^2 - 2g\mu)^{3/2}}, \qquad \Phi_{\text{dual}}(\mu) = w\,\Phi_{HG}(\mu, g_1) + (1 - w)\,\Phi_{HG}(\mu, g_2)$$
3. **Schneider / Beer-Powder Multiple-Scattering Approximation** (1 directional light-march tap toward $\hat{\mathbf{l}}_{\text{sun}}$ at offset $\delta_s = 1.35\text{ m}$ to get local shadow optical depth $\tau_{\text{sun}}$):
   $$L_{\text{sun}}(\mathbf{p}_i) = \mathbf{I}_{\text{sun}} \cdot \underbrace{e^{-\tau_{\text{sun}}}}_{\text{Beer attenuation}} \cdot \underbrace{\left(1 - 0.65\,e^{-2.0\,\tau_{\text{sun}}}\right)}_{\text{Powder multiple-scatter}} \cdot \Phi_{\text{dual}}(\mu)$$
   *(For dark carbonaceous soot `vvdc_albedo ~ 0.04`, we dial single-scatter albedo $\omega_0 \in [0.18, 0.35]$ so black smoke stays menacingly dark while sunlit edges still show dramatic sculpted volumetric relief; as `vvdc_steam_mix -> 1.0`, $\omega_0 \to 0.92$ so steam glows luminous bright white!)*
4. **Dynamic Orange Fire-Glow Internal Scattering (Fire Glowing INSIDE Black Smoke!):**
   Let $d_a = \|\mathbf{p}_i - \mathbf{p}_{\text{fire},a}\|$, and approximate optical depth between sample $\mathbf{p}_i$ and the fire heart as $\tau_{\text{fire}} = \sigma_{t,\text{local}} \cdot \min(d_a, 4.0) \cdot 0.38$:
   $$L_{\text{fire}}(\mathbf{p}_i) = \mathbf{C}_{\text{incand}} \cdot \frac{E_{\text{fire},a}}{1 + 0.22\,d_a^2} \cdot \underbrace{e^{-\tau_{\text{fire}}} \cdot (0.25 + 1.35\,n_{\text{billow}}^2)}_{\text{Glowing molten pockets inside black billows!}}$$
   where $\mathbf{C}_{\text{incand}} = \text{vec3}(1.0, 0.28, 0.035)$ (deep crimson-orange when heavily attenuated through thick soot, shifting warmer amber closer to flame core!).
5. **Energy-Conserving In-Scattering Integration (Frostbite / Sébastien Hillaire):**
   $$\mathbf{S}_i = \left(\omega_0\,\mathbf{A}_{\text{vvdc}} (L_{\text{sun}} + L_{\text{amb}}) + L_{\text{fire}}\right) \cdot \sigma_t(\mathbf{p}_i)$$
   $$\mathbf{L}_{\text{acc}} \mathrel{+}= T_{\text{acc}} \cdot \frac{\mathbf{S}_i - \mathbf{S}_i\,e^{-\tau_i}}{\max(\sigma_t(\mathbf{p}_i), 10^{-4})}, \qquad T_{\text{acc}} \mathrel{*}= e^{-\tau_i}$$
   with early-out break when $T_{\text{acc}} < 0.015$ and smooth depth-buffer soft fade (`clamp((scene_len - t_sample) / soft_m, 0.0, 1.0)`).

---

### 3.5 Concrete Multi-Aperture Emission Geometry & Wind-Driven Plume

To visually deliver Dodson's **Reading Smoke** from every exterior side (Sides Alpha, Bravo, Charlie, Delta) AND inside the structure, `VolumetricSmokeRig` anchors **5 specialized aperture emitter classes** directly to the building frame (`_frame`, `_half`, `_outer`, `_eave_y`, `_peak_y`, `_vents`, `_eaves`):

| # | Aperture Emitter Class | Anchoring Geometry | Physics-Driven Visual Behavior | Draw Call |
| :--- | :--- | :--- | :--- | :--- |
| 1 | **Eave / Soffit Slit Emitters** | 8 slit emitters tucked under all 4 building eaves (`_eave_y - 0.10`, spread along fascia length, `out = ±X, ±Z`) | Driven by `ATTIC` zone pressure & `wood_smoke_ratio`: ejects horizontal sheets of **pressurized tan/brown structural smoke** (`#6E4F35`) curling tightly out from under the soffit before rising over the gutter! | Batched in `MM_ApertureSmoke` |
| 2 | **Gable Louver & Ridge Vent Jets** | 2 gable-end triangular peaks (`±long_axis`, `y = _peak_y - 0.55`) + 3 ridge-line slots (`y = _peak_y - 0.15`) | Driven by `ATTIC` buoyancy $\Delta P_{\text{attic}}$; early attic extension indicator visible blocks away before roof burn-through; turns into roaring vertical exhaust jet on `register_roof_ventilation()`! | Batched in `MM_ApertureSmoke` |
| 3 | **Window Bidirectional Split Emitters** | Each window in `_vents` (sill `y_bot = 0.95`, head `y_top = 2.25`): **Top 2/3 outflow jet** (`y > y_np`) + **Bottom 1/3 intake curl** (`y < y_np`) | Closed window under `VENT_LIMITED`: thin pulsing black crack puffs (`0.35–0.85 Hz`). Open/broken window: roaring high-velocity turbulent exhaust (`v_out` 3–8 m/s) at top header + translucent cool intake wisps curling INWARD across lower sill! | Batched in `MM_ApertureSmoke` + `MM_IntakeCurl` |
| 4 | **Doorway Flow-Path & Backdraft Lobe** | Synced to `DestructibleStructureManager` entry/breach doors (`DOOR_H = 2.08 m`, `W = 0.91 m`): top outflow + bottom intake + dedicated **Backdraft Fireball Mesh** | Shows textbook UL FSRI doorway neutral plane (clear cool air entering lower 35–40%, angry black/orange turbulent smoke rolling out upper 60–65%). On `BACKDRAFT`: Phase A pulls smoke **inward** (`inrush_pull = 1.0`), Phase B expands a high-energy HDR volumetric fireball lobe `6–11 m` outward! | `MM_ApertureSmoke` + `Mesh_BackdraftFireball` (hidden until detonation) |
| 5 | **Wind-Driven Rooftop Buoyancy Plume** | 32-slot VVDC Ring Buffer (`history_rgba[32]`: `R=density`, `G=wood_brown_mix`, `B=steam_fraction`, `A=turbulence`) advected by real `weather_ctrl` `_wind` + Heskestad buoyancy rise! | **Chief's Long-Range Read:** Because each historical puff freezes the `RGBA` VVDC state from the exact second it left the structure, applying water creates an unmistakable **white billowing steam plume emerging cleanly beneath older black smoke still drifting downwind!** | `MM_SmokeColumn` (upgraded `Fire_SmokeColumn`) |

#### Per-Instance Custom Data Encoding (`MM_ApertureSmoke` — Zero Extra Draw Calls!)
All eave, gable, ridge, window-outflow, and doorway-outflow puffs share **one single `MultiMeshInstance3D`** (`160–220` instanced volumetric puffs using curl-FBM relief + Dual-Lobe HG + internal fire scatter):
- `INSTANCE_CUSTOM.x` = slot index `k` (oldest-first stateless ordering $\Rightarrow$ zero CPU sort!)
- `INSTANCE_CUSTOM.y` = packed `source_seed + floor(color_palette_id) * 100.0` (allows attic eaves to emit **brown structural wood smoke** at the exact same instant a broken first-floor window emits **black synthetic smoke** or **white suppression steam**!)
- `INSTANCE_CUSTOM.z` = instantaneous exit strength & density `[0..1.5]` (modulated in real time by `puff_wave` during `VENT_LIMITED`!)
- `INSTANCE_CUSTOM.w` = exit velocity / turbulence factor `[0.2..2.5]` (scales outward jet throw `eject_m` and curl boil speed!)

---

### 3.6 Strict Metal 4.0 Performance Budget & Cross-Platform Fallback Matrix

#### GPU Frame-Time & Draw-Call Budget (Apple Silicon M2, `1600×960` @ `0.82` MetalFX scale, Forward+ Metal 4.0)

| Render Pass / Resource | Draw Calls | GPU Cost (M2 Metal) | VRAM Footprint | Notes |
| :--- | :---: | :---: | :---: | :--- |
| Shared 32³ RGBA8 Curl-FBM `ImageTexture3D` + 40³ R8 Noise | — | — | **0.19 MB** | Generated once at `setup()`; zero runtime texture allocs |
| Layer A: 3× Localized `FogVolume` (`volumetric_smoke_froxel.gdshader`) | 0 mesh draws (compute froxel pass) | **0.42 ms** | ~0.8 MB (Godot froxel grid) | Active ONLY when fire active & cam `< 130 m`; `0.00 ms` otherwise |
| Layer B1: Room & Doorway Raymarched OBB (`12 steps`, depth-tested) | **1** | **0.34 ms** | < 0.01 MB | Early-out at `trans < 0.015`, IGN jittered, `VFX_LAYER = 8` |
| Layer B2: Multi-Aperture Smoke (`MM_ApertureSmoke` — eaves, gables, ridge, windows, doors) | **1** | **0.26 ms** | 0.02 MB | 180 instanced quads, 2 curl-FBM taps + HG phase + fire glow |
| Layer B3: Bidirectional Window/Door Intake Curl (`MM_IntakeCurl`) | **1** | **0.06 ms** | 0.01 MB | 32 lightweight translucent intake ribbons/wisps |
| Layer B4: Wind-Advected Rooftop Column (`Fire_SmokeColumn`, 4-ch VVDC history) | **1** | **0.22 ms** | 0.01 MB | 92 stateless oldest-first puffs, visible up to 900 m |
| Existing Flames (`Fire_Flames`) + Steam (`Fire_Steam`) + Embers + Water + Puddles + Sparks | **6** | **0.32 ms** | 0.06 MB | Unchanged existing MultiMeshes & GPUParticles |
| Backdraft Fireball Lobe (`Mesh_BackdraftFireball`, transient 1.4 s only!) | **0 (1 during blast)** | **0.00 ms** (0.14 ms burst) | < 0.01 MB | Hidden outside backdraft Phase B |
| **TOTAL WAVE 15S FIRE & VOLUMETRIC SMOKE BUDGET** | **10 draws** (`11` in blast) | **1.62 ms** (idle `0.00 ms`) | **1.09 MB** | **Strictly within `<= 12` draws, `< 1.8 ms` GPU, `45–60 FPS`!** |

#### Tiered Platform & WebGL2 Compatibility Fallback (`MobilePerfTier` + `RenderingServer.get_rendering_method()`)

| Runtime Tier | Renderer | Layer A (`FogVolume`) | Layer B Room OBB Steps | Aperture Puffs | VVDC Fidelity (Color, Pumping, Backdraft, Steam) |
| :--- | :--- | :--- | :---: | :---: | :--- |
| `DESKTOP_METAL` | Forward+ Metal 4.0 | **ON** (3 volumes, `<= 130 m`) | 14 steps + sun shadow tap | Full (180 + 32 intake) | **100%** (Full froxel light shafts + OBB + apertures) |
| `IOS_PRO` | Mobile / Metal | **OFF** (avoids mobile froxel pass) | 10 steps (no sun tap) | 120 + 20 intake | **100%** (All VVDC cues preserved!) |
| `IOS_STANDARD` | Mobile / Metal | **OFF** | 8 steps | 80 + 12 intake | **100%** |
| `WEB_DESKTOP` | Compatibility (WebGL2) | **OFF** (`shader_type fog` never instantiated!) | 10 steps (static `for` bound) | 110 + 16 intake | **100%** (Zero WebGL2 compile warnings!) |
| `WEB_TABLET / WEB_MOBILE` | Compatibility (WebGL2) | **OFF** | 8 steps (static `for` bound) | 64 + 8 intake | **100%** |

**WebGL2 Safety Rules for Shaders:**
- Never `load()` `volumetric_smoke_froxel.gdshader` when `RenderingServer.get_rendering_method() == "gl_compatibility"` or `OS.has_feature("web")`.
- Use constant loop limits (`for (int i = 0; i < 14; i++) { if (i >= ray_steps) break; ... }`) in `volumetric_smoke_raymarch.gdshader`.
- All 3D textures use `Image.FORMAT_RGBA8` with `mipmaps = false` (`textureLod(..., 0.0)`), which is universally supported in WebGL2 (`TEXTURE_3D` is core in OpenGL ES 3.0 / WebGL2!).

---

## 4. Backward-Compatible Upgrade Contract for `FirePropagationEngine`

### 4.1 Preserved Existing Public API (DO NOT BREAK)
- **Signals:** `structure_ignited(address, pos)`, `attic_extension(pos)`, `flashover_started(pos)`, `fire_extinguished(address)`, `hydrant_supply_lost()`
- **Methods:** `setup(wd, wx, destructible_ref, instances)`, `ignite_structure_at(world_pos, label, seed_attic)`, `reset_fire()`, `step_simulation(seconds)`, `apply_water_stream(origin, dir, delta, nozzle_psi, crew)`, `stream_ballistics(psi)`, `connect_nearest_hydrant(...)`, `disconnect_hydrant()`, `get_fire_status()`, `get_fire_center()`, `get_active_compartment_info()`, `get_buildings_near(p, radius)`, `get_smoke_neutral_plane_y()`, `is_pos_in_smoke(world_pos)`
- **Externally Touched Properties:** `cells`, `spread_rate`, `hydrant_connected`, `_smoke_fill`, `_bank_down`, `_wind`, `_night`, `_room_mat`

### 4.2 New Wave 15S Signals, Methods & Enriched Telemetry
- **New Signals:**
  - `signal fire_regime_changed(zone_name: String, old_regime: String, new_regime: String)`
  - `signal backdraft_imminent(aperture_pos: Vector3, inrush_sec: float)`
  - `signal backdraft_detonated(aperture_pos: Vector3, outward_dir: Vector3, peak_pressure_pa: float)`
  - `signal water_steam_conversion(steam_fraction: float, hrr_drop_pct: float)`
- **New Public Methods:**
  - `func register_roof_ventilation(world_pos: Vector3, area_m2: float = 1.49) -> void` *(auto-called by existing `ladders_and_ventilation.gd:1025`!)*
  - `func register_aperture_opened(world_pos: Vector3, outward_normal: Vector3, area_m2: float, height_m: float, kind: String = "door") -> void`
  - `func register_ppv_airflow(active: bool, pressure_pa: float = 32.0, flow_m3s: float = 6.5) -> void`
  - `func get_reading_smoke_telemetry() -> Dictionary` *(returns full per-zone ODE state + Dodson VVDC descriptor: `regime`, `temp_upper_c`, `temp_lower_c`, `o2_fraction`, `fuel_pyrolyzate_kg`, `fuel_mass_fraction`, `hrr_kw`, `hrr_vent_max_kw`, `pressure_pa`, `neutral_plane_y`, `water_cooling_kw`, `steam_fraction`, `puff_hz`, `backdraft_primed`, `vvdc_volume`, `vvdc_velocity_mps`, `vvdc_turbulence`, `vvdc_density_sigma`, `vvdc_color_label`, `vvdc_albedo_rgb`)*
  - `func configure_scenario_preset(preset_name: String) -> void` *(deterministic training/test presets: `"incipient"`, `"attic_eave_push"`, `"vent_limited_pumping"`, `"backdraft_primed"`, `"flashover_vented"`)*
- **New Additive Keys in `get_fire_status()`:** `regime`, `o2_pct`, `hrr_kw`, `hrr_max_kw`, `temp_upper_c`, `pressure_pa`, `steam_fraction`, `puff_hz`, `backdraft_primed`, `vvdc_summary` (e.g., `"HEAVY TURBULENT BLACK — PRESSURIZED PUMPING"` or `"SOFT WHITE STEAM — WATER ON FIRE"`).

---

## 5. 5-Agent Parallel Implementation Plan for Wave 15S

### 5.1 Strict Zero-Overlap File Ownership Matrix

| Agent Role | Owned Files (Exclusive Write Lock) | Dependencies / Interface Contract | Deliverable Definition of Done |
| :--- | :--- | :--- | :--- |
| **Agent 1: `V15S-PHYSICS`**<br/>*(NIST Two-Zone ODE Solver)* | **NEW:** `godot_sim/scripts/fire_zone_dynamics.gd` | Zero scene/node dependencies (`extends RefCounted`, `class_name FireZoneDynamics`). Exposes `ZoneState`, `Aperture`, `step(dt, cell_summary, water_kw, water_hit_frac)`, `register_aperture_opened(...)`, `register_roof_ventilation(...)`, `register_ppv(...)`, `get_vvdc_telemetry()`, `apply_preset(...)`. | Deterministic pure-math ODE engine passing all 6 physics curves headless at 10 Hz / 60 Hz with zero NaN/Inf instability and exact §2.2–2.3 thresholds. |
| **Agent 2: `V15S-SHADERS`**<br/>*(Metal 4.0 Fog & Raymarch Shaders)* | **NEW:** `godot_sim/shaders/volumetric_smoke_froxel.gdshader`<br/>**NEW:** `godot_sim/shaders/volumetric_smoke_raymarch.gdshader`<br/>**EDIT:** `godot_sim/shaders/volumetric_fire_smoke.gdshader` | Uniform contract defined in §3.3–3.5 (`curl_fbm_vol`, `vvdc_*`, `history_rgba[32]`, `inrush_pull`, `backdraft_blast`, `fire_glow_a/b`). Preserves existing `mode 0/1/2` & `shape 0/1/2/3` backward defaults in `volumetric_fire_smoke.gdshader`. | Zero shader compile errors on Metal 4.0 Forward+ AND WebGL2 Compatibility; Beer-Lambert + Dual-Lobe HG + Powder + internal orange fire glow verified visually. |
| **Agent 3: `V15S-APERTURES`**<br/>*(Volumetric Rig & Weather Fog Hook)* | **NEW:** `godot_sim/scripts/volumetric_smoke_rig.gd`<br/>**EDIT:** `godot_sim/scripts/weather_lighting.gd` *(6-line `fire_volumetric_fog_requested` hook only!)* | Consumes `FireZoneDynamics` telemetry dict + building geometry (`frame`, `half`, `outer`, `eave_y`, `peak_y`, `vents`, `eaves`). Manages 32³ Curl-FBM `ImageTexture3D`, 3× `FogVolume`, OBB raymarch box, `MM_ApertureSmoke`, `MM_IntakeCurl`, `Mesh_BackdraftFireball`, and `MobilePerfTier` / WebGL2 renderer switch. | `<= 10` total fire+smoke draw calls (`11` in backdraft blast), `< 1.8 ms` M2 Metal GPU cost, `< 1.5 MB` VRAM, `0.00 ms` idle cost, clean `gl_compatibility` fallback. |
| **Agent 4: `V15S-INTEGRATION`**<br/>*(Engine Coupling, Destructibles, PPV, TIC & HUD)* | **EDIT:** `godot_sim/scripts/fire_propagation_engine.gd`<br/>**EDIT:** `godot_sim/scripts/main.gd` *(wiring & CLI test flag only)*<br/>**EDIT:** `godot_sim/scripts/overhaul_and_ventilation.gd` *(PPV pressure hook only)*<br/>**EDIT:** `godot_sim/scripts/tactical_tools_tic_gas.gd` *(live O2/CO readout from zone physics)* | Connects `FireZoneDynamics` + `VolumetricSmokeRig` inside `FirePropagationEngine`; wires `destructible` signals (`door_forced`, `window_shattered`, `wall_breached`, `ceiling_pulled`); implements `register_roof_ventilation()`; links `apply_water_stream()` to `water_cooling_kw` & `steam_fraction`; upgrades `_fire_player` audio for pumping thump & backdraft boom. | 100% existing signals/methods intact; all existing showcase & combat calls work identically; door/window/roof/water/PPV events dynamically alter smoke physics in real time. |
| **Agent 5: `V15S-QA`**<br/>*(6-Scenario Verification & Perf/Visual Audit)* | **NEW:** `godot_sim/scripts/v15s_reading_smoke_verify.gd`<br/>**NEW:** `scripts/verify_v15s_smoke_physics.py` | Runs deterministic headless ODE tests + live rendered 6-scenario verification captures + Metal frame-time / draw-call profiling + contact-sheet visual review for Chief's Reading Smoke accuracy. | Automated PASS/FAIL JSON report for all 6 scenarios + negative control + performance budget check (`>= 45 FPS`, `<= 12` draws, `< 1.8 ms` GPU). |

#### Parallel Execution Phasing
- **Phase 1 (Fully Parallel — Agents 1, 2, 3 simultaneously):** Zero cross-file conflicts! Agent 1 builds `fire_zone_dynamics.gd`, Agent 2 builds all 3 shaders against the frozen uniform contract in §3.3–3.5, Agent 3 builds `volumetric_smoke_rig.gd` + `weather_lighting.gd` hook.
- **Phase 2 (Agent 4 Integration):** Wires Agents 1+2+3 into `fire_propagation_engine.gd`, `main.gd`, `overhaul_and_ventilation.gd`, and `tactical_tools_tic_gas.gd`.
- **Phase 3 (Agent 5 Verification + Critique Loop):** Executes all 6 quantitative scenarios + visual inspection of captured exterior/interior screenshots across regimes, filing surgical tuning deltas back to Agents 1–3 if any VVDC visual cue or timing bound misses target.

---

### 5.2 Rigorous Quantitative Verification Scenarios (Acceptance Gate)

Every scenario is executed deterministically on a standard Portland residence (`1713 SE 39th Ave` training house, `spread_rate = 1.0`) with fixed RNG seed `9009` and `weather_ctrl` at `wind_speed_mph = 8.0`, `wind_dir_deg = 215.0`.

| ID | Scenario Name | Setup & Timed Stimulus | Quantitative Physics Pass Bounds | Expected Visual VVDC & Chief Read |
| :--- | :--- | :--- | :--- | :--- |
| **S1** | **Incipient $\to$ Fuel-Limited Growth** | `ignite_structure_at(..., seed_attic=false)`, 1 window open (`1.43 m²`), step `t = 0 -> 18 s`. | At `t = 6 s`: `regime == INCIPIENT`, `T_u < 160°C`, `O2 > 0.195`, `hrr_kw < 250 kW`. At `t = 18 s`: `regime == FUEL_LIMITED`, `T_u in [180, 380]°C`, `O2 >= 0.160`, `neutral_plane_y > 1.35 m`. | Wispy white/light-grey laminar rising smoke at `t = 6 s` transitioning cleanly to thicker grey buoyant plume at `t = 18 s`. |
| **S2** | **Attic Extension & Eave/Soffit Structural Push** | `ignite_structure_at(..., seed_attic=true)`, all room doors/windows closed, step `t = 0 -> 28 s`. | `attic_extension` signal emitted; `ATTIC` `T_u >= 210°C`, `wood_smoke_ratio >= 0.65`, `pressure_pa > 3.5 Pa`, `eave_outflow_mps in [1.5, 4.5] m/s`, `room.flashed == false`. | Pressurized **tan/brown structural-wood smoke** (`#6E4F35`) jetting horizontally out **all 4 soffits/eaves, gable louvers, and ridge vents** before any roof flames appear. |
| **S3** | **Ventilation-Limited Oxygen Starvation & Breathing** | Closed room (`A_open = 0.045 m²` leakage only), step `t = 0 -> 65 s` (or preset `"vent_limited_pumping"` + step `15 s`). | `regime == VENT_LIMITED`, `o2_fraction in [0.095, 0.138]`, `temp_upper_c in [450, 700]°C`, `fuel_pyrolyzate_kg >= 3.2 kg` (`Y_f >= 0.16`), `puff_hz in [0.35, 0.85] Hz`, `pressure_pa` oscillates across positive/negative cycles with `>= 4` clean cycles in `10 s`. | Thick opaque pitch-black smoke banked down near floor; **visibly rhythmic pulsing/pumping** puffs emerging from window/door cracks synced with muffled breathing audio. |
| **S4** | **Uncoordinated Door Opening $\to$ Bidirectional Flow Path $\to$ Flashover** | Start from `VENT_LIMITED` with `Y_f = 0.11` (sub-backdraft) and `o2 = 0.125`, `T_u = 480°C`. Trigger `door_forced` (`A = 1.89 m²`, `H = 2.08 m`) at `t = 0 s`, step `0 -> 16 s`. | Within `1.5 s`: bidirectional flow active (`v_in > 1.2 m/s` at bottom 1/3, `v_out > 3.5 m/s` at top 2/3, `neutral_plane_y in [0.65, 1.05] m`). Within **`6.0–14.0 s`**: `temp_upper_c >= 600°C`, `flashover_started` emitted, `hrr_kw >= 2600 kW` (bounded by `1500 A sqrt(H) ≈ 4100 kW`). | Dramatic cool air intake curl across door sill + roaring black turbulent smoke with **incandescent orange fire glowing inside thick black smoke**, accelerating into full rollover & window flames in `6–14 s`. |
| **S5** | **Backdraft / Smoke Explosion (+ Vertical Vent Negative Control)** | **S5a (Positive):** Start primed (`o2 = 0.115`, `Y_f = 0.19`, `T_u = 510°C`, `roof_vent = 0`). Trigger `door_forced` at `t = 0 s`.<br/>**S5b (Control):** Identical primed state, call `register_roof_ventilation(pos, 1.49)` at `t = -4 s`, then `door_forced` at `t = 0 s`. | **S5a:** `backdraft_imminent` emitted with `inrush_sec in [1.5, 3.0] s`; inward airflow reversal during Phase A; `backdraft_detonated` emitted at `t = inrush_sec` with `peak_pressure_pa in [2500, 8500] Pa`; `>= 1` intact adjacent window blown out.<br/>**S5b:** `backdraft_detonated` **NOT** emitted! Smoke vents cleanly skyward; `Y_f` drops `< 0.14` before door opens. | **S5a:** Smoke visibly sucked BACK into open doorway for `~2.2 s`, followed by explosive rolling pressurized fireball erupting `6–10 m` outward + adjacent window glass shattering!<br/>**S5b:** Tall buoyant smoke jet out roof cut; safe doorway entry without explosion. |
| **S6** | **Chief's External "Reading Water" Cue** | Start in active vented `FLASHOVER` (`T_u = 680°C`, `hrr_kw ≈ 3800 kW`, `steam_fraction = 0.0`, `v_out ≈ 5.5 m/s`, black turbulent smoke). Apply `apply_water_stream(..., nozzle_psi=125.0)` into fire seat for `4.0 s`. | Within **`1.5–3.0 s`**: `water_cooling_kw >= 4500 kW`, `hrr_kw` drops by `>= 55%`, `steam_fraction >= 0.60`, `v_out` drops by `>= 40%`, `vvdc_turbulence` drops `< 0.40`, `vvdc_albedo_rgb.r >= 0.62`, `water_steam_conversion` signal emitted. | Viewed from `45 m` outside on Side Alpha: angry high-velocity black turbulent smoke visibly softens and shifts to **billowing bright white/light-grey low-velocity steam** within `2.5 s`, while the older dark smoke plume visibly detaches and drifts downwind! |

---

## 6. Reference Bibliography
- **NIST Special Publication 1026-1 (Peacock, Forney, Reneke):** *CFAST — Consolidated Fire and Smoke Transport Technical Reference Guide* (Two-zone conservation ODEs, orifice flow slabs, Lower Oxygen Limit).
- **NIST FDS Technical Reference Guide (McGrattan et al.):** Pyrolysis, soot yields, and radiative extinction modeling.
- **Mulholland, G. W. & Croarkin, C. (2000):** *Specific Extinction Coefficient of Flame Generated Smoke*, Fire and Materials ($K_m = 8700\text{ m}^2/\text{kg}$).
- **Kawagoe, K. (1958); Drysdale, D. (2011); Karlsson, B. & Quintiere, J. (2000):** *Enclosure Fire Dynamics* ($\dot{Q}_{\max} = 1500\,A_v\sqrt{H_v}\text{ kW}$, $\Delta H_{O_2} = 13.1\text{ MJ/kg}$, Babrauskas flashover criteria).
- **Prahl, J. & Emmons, H. W. (1975); Rockett, J. A. (1976):** *Fire Induced Gas Flow in an Enclosure* (Bidirectional orifice neutral plane).
- **Pagni, P. J. & Joshi, A. A. (1991):** *Glass Breaking in Fires*, IAFSS ($\Delta T \approx 70\text{–}90^\circ\text{C}$ edge-shaded differential thermal failure).
- **Fleischmann, C. M., Pagni, P. J., & Williamson, R. B. (1994); Gottuk, D. T. et al. (1999):** *Backdraft Phenomena* ($v_{gc} = v^*\sqrt{g'H}$, critical fuel mass fraction $Y_f \ge 0.16$, compartment pulsing oscillations).
- **UL FSRI (Kerber, Madrzykowski et al.):** *Impact of Ventilation on Fire Behavior in Legacy and Contemporary Residential Construction*, *Study of Residential Attic Fire Mitigation Tactics and Exterior Fire Spread Hazards*, and *Interior vs. Exterior Fire Attack Studies* (Door control, flow paths, eave attacks, water cooling & reading steam).
- **Dodson, D. (2007/2018):** *The Art of Reading Smoke* (VVDC: Volume, Velocity, Density, Color; brown structural-wood smoke; laminar vs. turbulent "Black Fire").
- **Godot 4.8 Documentation:** `FogVolume`, `shader_type fog` froxel compute pipeline, `RenderingServer.get_rendering_method()`, and Forward+ Metal / Compatibility WebGL2 portability.
