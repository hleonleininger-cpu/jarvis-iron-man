// Hilfen für die 3D-Ansicht (M3.10), ohne three.js: rein und testbar.

export type ThreeD = "auto" | "an" | "aus";

/** 3D nur, wenn eingeschaltet, oder bei "auto" ab Profil M (Profil S und unbekannt: aus). */
export function wants3d(setting: ThreeD, profile: string | null): boolean {
  if (setting === "an") return true;
  if (setting === "aus") return false;
  return profile === "M" || profile === "L";
}
