// Flug der Lichtrüstung beim Öffnen durch die Geste: am PC hinaus (nach rechts), am Mac von links
// herein. PC und Mac sprechen sich dafür nicht ab; der Mac wartet eine feste, kurze Zeit.

/** Am PC: so lange steht die Figur, dann zündet der Schub. */
export const IGNITE_SECONDS = 1;
/** Am PC: Stehen, einmal hin und her, hinaus. */
export const OUT_SECONDS = 3.6;
/** Am Mac: so lange nach der Geste kommt sie herein, wenn der PC da ist. */
export const HANDOVER_SECONDS = 3.8;
/** Am Mac: Anflug, Landung und Verwandlung in den Kern. */
export const IN_SECONDS = 2.4;

export interface Leg {
  id: number;
  way: "raus" | "rein";
  /** Sekunden bis zum Start. */
  wait: number;
}
