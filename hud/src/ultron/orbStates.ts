// Übernommen aus Open Ultron (https://github.com/codeWithNitish01/OpenUltron, Commit 0c8f905,
// frontend/src/lib/orbStates.ts), Apache License 2.0, Copyright 2026 Nitish. Siehe hud/NOTICE.
// Geändert: nur die Zustandstabelle und das Überblenden; welcher Zustand gilt, entscheidet src/orb.ts.
// Typprüfung für diese übernommene Datei aus: sie ist auf eine weniger strenge Einstellung geschrieben.
// eslint-disable-next-line @typescript-eslint/ban-ts-comment
// @ts-nocheck

export type OrbState =
  | 'idle' | 'wake' | 'listen' | 'easy' | 'normal' | 'hard' | 'tool' | 'speak' | 'success' | 'error';

export const PARAM_NAMES = [
  'morph', 'ring', 'spin', 'flow', 'fire', 'pulse', 'heat', 'ember',
  'ripple', 'glitch', 'bright', 'core', 'effort', 'energy', 'flush', 'scatter',
] as const;
export type ParamName = (typeof PARAM_NAMES)[number];
export const PARAM_INDEX = Object.fromEntries(PARAM_NAMES.map((n, i) => [n, i])) as Record<ParamName, number>;

// morph: how far the dust cloud unfolds into sheets; ring: tool gyroscope; spin/flow/pulse: speeds;
// fire: share of synapses firing; heat/ember: molten core; ripple: voice ripples; glitch: error bands;
// bright/core: light; effort: meter steps; energy: amber swirl; flush: amber surface; scatter: wisps.
//                  morph ring spin  flow  fire  pulse heat  ember ripple glitch bright core effort energy flush scatter
export const ORB_PARAMS: Record<OrbState, readonly number[]> = {
  idle:    [0.00, 0.0, 0.35, 0.10, 0.10, 0.5, 0.00, 0.00, 0.0, 0, 0.85, 0.15, 0, 0.05, 0.00, 0.00],
  wake:    [0.04, 0.0, 0.70, 0.20, 0.35, 1.0, 0.15, 0.00, 0.3, 0, 1.15, 0.45, 0, 0.60, 1.00, 0.00],
  listen:  [0.08, 0.0, 0.45, 0.20, 0.20, 0.8, 0.05, 0.00, 1.0, 0, 1.00, 0.30, 0, 0.20, 0.00, 0.12],
  easy:    [0.40, 0.0, 0.60, 0.35, 0.25, 1.0, 0.12, 0.00, 0.0, 0, 1.00, 0.35, 1, 0.30, 0.00, 0.00],
  normal:  [0.70, 0.0, 1.00, 0.60, 0.50, 1.6, 0.35, 0.15, 0.0, 0, 1.10, 0.50, 2, 0.55, 0.00, 0.00],
  hard:    [1.00, 0.0, 2.00, 1.10, 0.97, 2.8, 0.95, 1.00, 0.0, 0, 1.30, 1.00, 3, 0.80, 0.00, 0.00],
  tool:    [0.35, 0.9, 1.20, 0.80, 0.45, 2.0, 0.35, 0.00, 0.0, 0, 1.10, 0.55, 0, 0.45, 0.00, 0.00],
  speak:   [0.62, 0.0, 0.80, 0.50, 0.60, 1.6, 0.30, 0.10, 0.0, 0, 1.15, 0.60, 0, 0.60, 0.00, 0.00],
  success: [0.04, 0.0, 0.60, 0.30, 0.30, 1.0, 0.20, 0.00, 0.0, 0, 1.30, 0.70, 0, 0.80, 0.60, 0.00],
  error:   [0.20, 0.0, 0.20, 0.10, 0.05, 0.3, 0.00, 0.00, 0.0, 1, 0.70, 0.10, 0, 0.00, 0.00, 1.00],
};

/** The live parameter row, eased toward a state's row with time constant `tau` seconds. */
export class OrbParams {
  readonly v = Float32Array.from(ORB_PARAMS.idle);
  constructor(private tau = 0.32) {}
  step(state: OrbState, dt: number): Float32Array {
    const target = ORB_PARAMS[state];
    const k = 1 - Math.exp(-Math.max(0, Math.min(dt, 0.25)) / this.tau);
    for (let j = 0; j < this.v.length; j++) this.v[j] += (target[j] - this.v[j]) * k;
    return this.v;
  }
  get(name: ParamName): number {
    return this.v[PARAM_INDEX[name]];
  }
}
