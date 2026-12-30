import { SCHEMES } from "../orb";
import type { Settings } from "../settings";
import { shortcutList } from "../shortcuts";

/** Kleines Einstellungsmenü: Ansicht, Farbschema, Startanimation, Töne, Lautstärke. */
export function SettingsMenu({ settings, onChange }: { settings: Settings; onChange: (next: Settings) => void }) {
  return (
    <details className="settings">
      <summary>Einstellungen</summary>
      {/* Liegt über dem Inhalt, damit beim Öffnen nichts verrutscht. */}
      <div className="settings-list">
        <label>
          Ansicht
          <select value={settings.view} onChange={(e) => onChange({ ...settings, view: e.target.value as Settings["view"] })}>
            <option value="gehirn">nur das Gehirn</option>
            <option value="voll">alles</option>
            <option value="kern">Kern mit Team</option>
          </select>
        </label>
        <label>
          Farbschema
          <select value={settings.scheme} onChange={(e) => onChange({ ...settings, scheme: e.target.value as Settings["scheme"] })}>
            {Object.entries(SCHEMES).map(([name, scheme]) => (
              <option key={name} value={name}>
                {scheme.label}
              </option>
            ))}
          </select>
        </label>
        <label>
          Aussehen
          <select value={settings.look} onChange={(e) => onChange({ ...settings, look: e.target.value as Settings["look"] })}>
            <option value="kugel">Kugel</option>
            <option value="gesicht">Gesicht</option>
          </select>
        </label>
        <label>
          <input type="checkbox" checked={settings.boot} onChange={(e) => onChange({ ...settings, boot: e.target.checked })} />
          Startanimation
        </label>
        <label title="Gilt für die Kern-Ansicht: beim Programmstart einmal Spotify, mit der gewohnten Rückfrage.">
          <input type="checkbox" checked={settings.startMusic} onChange={(e) => onChange({ ...settings, startMusic: e.target.checked })} />
          Startmusik (Kern-Ansicht)
        </label>
        <label>
          <input type="checkbox" checked={settings.sound} onChange={(e) => onChange({ ...settings, sound: e.target.checked })} />
          Töne
        </label>
        <label>
          3D-Ansicht
          <select value={settings.threeD} onChange={(e) => onChange({ ...settings, threeD: e.target.value as Settings["threeD"] })}>
            <option value="auto">automatisch</option>
            <option value="an">an</option>
            <option value="aus">aus</option>
          </select>
        </label>
        <label>
          Lautstärke
          <input
            type="range"
            min={0}
            max={1}
            step={0.05}
            value={settings.volume}
            disabled={!settings.sound}
            onChange={(e) => onChange({ ...settings, volume: Number(e.target.value) })}
          />
        </label>
        <details className="shortcuts">
          <summary>Tastenkürzel</summary>
          <dl>
            {shortcutList().map((row) => (
              <div key={row.key}>
                <dt>{row.key}</dt>
                <dd>{row.text}</dd>
              </div>
            ))}
          </dl>
        </details>
      </div>
    </details>
  );
}
