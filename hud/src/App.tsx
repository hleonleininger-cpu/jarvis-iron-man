import { lazy, Suspense, useCallback, useEffect, useLayoutEffect, useMemo, useReducer, useRef, useState } from "react";
import type { Transport } from "./api/transport";
import { ActivityList } from "./components/ActivityList";
import { BootSequence } from "./components/BootSequence";
import { ChatPanel } from "./components/ChatPanel";
import { ConfirmCard } from "./components/ConfirmCard";
import { StateRing } from "./components/StateRing";
import { SafeBoundary } from "./components/SafeBoundary";
import { SettingsMenu } from "./components/SettingsMenu";
import { StopButton } from "./components/StopButton";
import { TeamView } from "./components/TeamView";
import { KernView } from "./components/KernView";
import { TileGrid } from "./components/TileGrid";
import { Visualizer } from "./components/Visualizer";
import { loadSettings, saveSettings, type Settings } from "./settings";
import { claimStart, START_WINDOW_MS, startSong } from "./startmusik";
import { createSounds, type SoundName } from "./sound";
import { wants3d } from "./hologram";
import { IS_MAC, keys } from "./keys";
import { FloatingBall } from "./components/FloatingBall";
import type { HitRect } from "./floating";
import { focusOf, overlayPanels } from "./situation";
import { litOf } from "./kern";
import { INTRO_SECONDS, MAX_LATE_SECONDS, SKIP_AFTER_SECONDS, STUCK_SECONDS, type Intro, type Outcome, type Stats, type Variant } from "./intro";
import { isScheme, nextScheme, showFull, THEME_KEYS, themeVars } from "./orb";
import { cameraOn, initialState, micOf, reducer, ringOf, type Ring } from "./state";
import { parseTiles, type Tiles } from "./tiles";
import { agentScheme, inMeeting } from "./team";

// three.js nur laden, wenn die 3D-Ansicht gebraucht wird (M3.10): das HUD bleibt sonst schlank.
const Orb = lazy(() => import("./components/Orb")); // Staubkugel (M17.11), in beiden Ansichten und im Overlay
const Head = lazy(() => import("./components/Head")); // Gesicht (M17.11)
const CAPTION_CHARS = 320; // längste Antwort, die unter der Kugel steht (der Rest im Gespräch)

const TICK_MS = 2000; // prüft, ob der Sprachclient noch lebt
const QUIET_MS = 4_000;
const TILES_MS = 60_000; // Kacheln einmal je Minute (der Core holt Termine/Aufgaben nur alle 5 min)
const STOP_NOTICE_MS = 4000;
const GESTURE_GAP_MS = 15_000;
const SAME_MS = 3000;
const WARM_MS = 2500; // so lange nach dem Start die Grafik der Sequenz vorwärmen
const INTRO_KEY = "jarvis.hud.anflug";
const NO_STATS: Stats = { fps: 0, worst: 0, level: 0, hidden: 0 };
const canDraw = () => typeof WebGL2RenderingContext !== "undefined";
/** "seit so vielen Millisekunden klingt das Lied" aus der Meldung oder dem Stand beim Verbinden. */
const beatOf = (value: unknown): number | null => {
  const since = (value as { vor_ms?: unknown } | null | undefined)?.vor_ms;
  return typeof since === "number" && since >= 0 && since < INTRO_SECONDS * 1000 ? since : null;
};
const CONTROLS = "button, input, textarea, select, summary, a, label, .confirms, .chat, .settings";

export function App({ transport, now = Date.now }: { transport: Transport; now?: () => number }) {
  const [state, dispatch] = useReducer(reducer, initialState);
  const [clock, setClock] = useState(now);
  const chatAbort = useRef<AbortController | null>(null);
  const [overlay, setOverlay] = useState(false);
  const hits = useRef<{ ball?: HitRect | undefined; cards?: HitRect | undefined }>({});
  const [tiles, setTiles] = useState<Tiles | null>(null);
  const [tilesProblem, setTilesProblem] = useState<string | null>(null);
  const [webglFailed, setWebglFailed] = useState(false);
  const noWebgl = useCallback(() => setWebglFailed(true), []);
  const [settings, setSettings] = useState<Settings>(loadSettings);
  // Die Klatsch-Geste zeigt die Kern-Ansicht, ohne die Einstellung zu ändern.
  const [gestured, setGestured] = useState(false);
  const [intro, setIntro] = useState<Intro | null>(null); // Öffnungs-Sequenz
  const running = useRef<(Intro & { begun: number }) | null>(null); // dieselbe, für Ereignisse
  const stats = useRef(NO_STATS);
  const beat = useRef(-Infinity); // performance.now() beim letzten Tonbeginn des Startlieds
  const flat = useRef(!canDraw());
  const intros = useRef(0);
  const lastGesture = useRef(-Infinity);
  const overlayOn = useRef(false);
  const reducedMotion = useMemo(() => globalThis.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false, []);
  const [booting, setBooting] = useState(() => settings.boot && !reducedMotion);
  // Zwei Seiten gibt es nur in der Desktop-App: am PC fliegt er hinaus, am Mac kehrt er zurück.
  const variant: Variant = reducedMotion ? "ruhig" : (transport.fassung ?? (transport.desktop && !IS_MAC ? "senden" : "allein"));

  const note = useCallback((grund: Outcome, fehler = "", was: (Intro & { begun: number }) | null = null) => {
    const { fps, worst, level, hidden } = stats.current;
    const round = (value: number) => Math.round(value * 10) / 10;
    transport.report?.({
      seite: !transport.desktop ? "browser" : IS_MAC ? "mac" : "pc",
      fassung: was?.variant ?? variant,
      grund,
      versatz_ms: was ? Math.round((was.staged ?? performance.now()) - (was.zero ?? was.start)) : 0,
      dauer_ms: was?.staged ? Math.round(performance.now() - was.staged) : 0,
      verdeckt_ms: Math.round(hidden),
      fps: round(fps),
      fps_min: round(worst),
      stufe: level,
      fehler: fehler.replace(/\s+/g, " ").trim().slice(0, 200),
    });
  }, [transport, variant]);
  const finish = useCallback((grund: Outcome, fehler = "") => {
    const was = running.current;
    if (!was) return;
    running.current = null;
    setIntro(null);
    note(grund, fehler, was);
  }, [note]);
  const change = useCallback((next: Partial<Intro>) => {
    if (!running.current) return;
    running.current = { ...running.current, ...next };
    setIntro(running.current);
  }, []);
  const begin = useCallback((age: number) => {
    const begun = performance.now();
    const zero = begun - beat.current < INTRO_SECONDS * 1000 ? beat.current : null;
    // Beim Programmstart in der Kern-Ansicht läuft sie schon, wenn die Marke der Geste gelesen ist.
    if (running.current && begun - running.current.begun < SAME_MS) return change({ start: begun - age, zero });
    stats.current = NO_STATS;
    running.current = { id: (intros.current += 1), variant, start: begun - age, zero, staged: null, begun };
    setIntro(running.current);
  }, [variant, change]);
  const arrive = useCallback((age = 0) => {
    // Dieselbe Geste kann über die Marke und noch einmal als Meldung kommen.
    if (now() - lastGesture.current < GESTURE_GAP_MS) return;
    lastGesture.current = now();
    setGestured(true);
    setBooting(false); // die Startsequenz hielte die Öffnung auf
    if (overlayOn.current) note("overlay");
    else if (age > MAX_LATE_SECONDS * 1000) note("zu-spaet");
    else begin(age);
  }, [now, begin, note]);
  const heard = useCallback((value: unknown) => {
    const since = beatOf(value);
    if (since === null) return;
    beat.current = performance.now() - since;
    change({ zero: beat.current });
  }, [change]);
  const onStage = useCallback(() => change({ staged: performance.now() }), [change]);
  const onEnd = useCallback((problem: string) => finish(problem ? "fehler" : reducedMotion ? "bewegung-reduziert" : "gespielt", problem), [finish, reducedMotion]);
  const onStats = useCallback((next: Stats) => void (stats.current = next), []);
  const onFlat = useCallback(() => {
    flat.current = true; // das ruhige Ersatzbild blendet ein, die Zeitgrenze unten beendet es
    if (running.current?.staged) finish("fehler", "Grafik verloren");
  }, [finish]);
  // Das Bild meldet sein Ende selbst (KernScene). Hier nur, was sonst hängen bliebe: ohne WebGL oder
  // ohne ein einziges Bild nach 10 Sekunden, bei verdecktem Fenster später.
  const staged = intro !== null && intro.staged !== null;
  useEffect(() => {
    if (!intro) return;
    const limit = staged ? STUCK_SECONDS : INTRO_SECONDS;
    const timer = setTimeout(() => finish(flat.current ? "kein-webgl" : staged ? "verdeckt" : "nicht-gezeichnet"), limit * 1000);
    return () => clearTimeout(timer);
    // Nur eine neue Sequenz oder ihr erstes Bild stellt die Uhr neu, nicht der Takt.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [intro?.id, staged, finish]);
  // Escape oder ein Klick ins Bild überspringt, aber nie ein Klick auf Not-Aus, Rückfrage oder Eingabe
  // und nichts in der ersten Zeit: der Klick, der das Fenster nach vorn holt, gilt nicht dem Bild.
  useEffect(() => {
    if (!intro) return;
    const skip = (event: Event) => {
      const was = running.current;
      const seen = was ? (was.staged ?? (flat.current ? was.begun : null)) : null;
      if (seen === null || performance.now() - seen < SKIP_AFTER_SECONDS * 1000) return;
      if (event instanceof KeyboardEvent ? event.key === "Escape" : !(event.target as Element).closest?.(CONTROLS)) finish("uebersprungen");
    };
    document.addEventListener("keydown", skip);
    document.addEventListener("pointerdown", skip);
    return () => {
      document.removeEventListener("keydown", skip);
      document.removeEventListener("pointerdown", skip);
    };
  }, [intro, finish]);
  // Vorwärmen, solange nichts läuft: sonst kostet das Übersetzen den Anfang der Sequenz.
  const warmed = useRef(false);
  useEffect(() => {
    if (!transport.desktop || !canDraw()) return;
    const timer = setTimeout(() => {
      if (warmed.current || running.current) return;
      warmed.current = true;
      void import("./introWorld")
        .then(({ warmIntro }) => warmIntro(IS_MAC, () => running.current === null))
        .then((problem) => problem && note("vorwaermen", problem))
        .catch((error: unknown) => note("vorwaermen", String(error)));
    }, WARM_MS);
    return () => clearTimeout(timer);
  }, [transport, note]);
  const [typing, setTyping] = useState(false); // Gehirn-Ansicht: Gesprächsfeld als Schublade
  const endBoot = useCallback(() => setBooting(false), []);
  const sounds = useMemo(() => createSounds(), []);
  const soundRef = useRef(settings);
  useEffect(() => {
    soundRef.current = settings;
  }, [settings]);
  const listening = useRef(false);
  const play = useCallback((name: SoundName) => {
    // Solange das Mikrofon offen ist und zuhört, schweigt das HUD (sonst hörte Jarvis sich selbst).
    if (soundRef.current.sound && !listening.current) sounds.play(name, soundRef.current.volume);
  }, [sounds]);

  const changeSettings = (next: Settings) => {
    if (next.view !== settings.view) setGestured(false);
    setSettings(next);
    saveSettings(next);
  };

  useEffect(
    () =>
      transport.subscribe(
        (event) => {
          dispatch({ type: "server", event, now: now() });
          // Am Mac zählt nur die eigene Marke: die Meldung des PCs käme als zweiter Flug hinterher.
          if (event.event === "geste" && !(transport.desktop && IS_MAC)) arrive();
          if (event.event === "takt") heard(event.data);
          if (event.event === "snapshot") heard(event.data.takt);
          // Farbe per Sprache ("farbe-blau", "farbe-weiter"): gespeichert wie im Menü.
          const name = event.event === "view" ? String(event.data.name) : "";
          if (!name.startsWith("farbe-")) return;
          const wish = name.slice(6);
          setSettings((old) => {
            const scheme = wish === "weiter" ? nextScheme(old.scheme) : isScheme(wish) ? wish : old.scheme;
            const next = { ...old, scheme };
            saveSettings(next);
            return next;
          });
        },
        (connected, problem, peer) => {
          dispatch({ type: "connection", connected, problem, peer });
        },
      ),
    [transport, now, arrive, heard],
  );

  // Nur in der Desktop-App: Overlay, Hinweise (belegtes Kürzel), Not-Aus per Kürzel oder Tray.
  useEffect(
    () =>
      transport.desktop?.({
        overlay: (on) => {
          hits.current = {}; // die Desktop-App vergisst die Bereiche bei jedem Umschalten
          overlayOn.current = on;
          if (on) finish("overlay");
          setOverlay(on);
        },
        notice: (text) => dispatch({ type: "notice", text }),
        stopResult: (ok) => dispatch({ type: "stop_result", ok, now: now() }),
        gesture: arrive,
      }),
    [transport, now, arrive, finish],
  );

  useEffect(() => {
    const root = document.documentElement;
    root.dataset.scheme = settings.scheme; // Farbschema (M3.12) für die ganze Seite
    for (const key of THEME_KEYS) root.style.removeProperty(key);
    for (const [key, value] of Object.entries(themeVars(settings.scheme))) root.style.setProperty(key, value);
  }, [settings.scheme]);

  useEffect(() => {
    // Im Overlay ist das Fenster durchsichtig: dafür muss auch der Seitenhintergrund weg.
    document.documentElement.classList.toggle("overlay", overlay);
  }, [overlay]);

  // Live-Kacheln (M3.6): beim Start und dann einmal je Minute. Fehler lassen den alten Stand stehen.
  useEffect(() => {
    let active = true;
    let retry: ReturnType<typeof setTimeout> | undefined;
    const load = (): Promise<void> =>
      transport
        .tiles()
        .then((raw) => {
          if (!active) return;
          const parsed = parseTiles(raw);
          setTiles(parsed);
          setTilesProblem(null);
          // Beim allerersten Laden (Server starten, iCloud lesen) bald noch einmal fragen,
          // statt eine Minute "Noch nicht geladen" zu zeigen.
          if (parsed.stand === null) retry = setTimeout(() => void load(), 5000);
        })
        .catch((error: unknown) => {
          if (active) setTilesProblem(error instanceof Error ? error.message : "Kacheln nicht erreichbar.");
        });
    void load();
    const timer = setInterval(() => void load(), TILES_MS);
    return () => {
      active = false;
      clearInterval(timer);
      clearTimeout(retry);
    };
  }, [transport]);

  useEffect(() => {
    const timer = setInterval(() => setClock(now()), TICK_MS);
    return () => clearInterval(timer);
  }, [now]);

  const stop = useCallback(() => {
    chatAbort.current?.abort();
    void transport.stop().then((ok) => dispatch({ type: "stop_result", ok, now: now() }));
  }, [transport, now]);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.ctrlKey && event.key === ".") {
        event.preventDefault();
        stop();
      }
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [stop]);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") setTyping(false);
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, []);

  // Ruhe im Gehirn-Modus: ohne Maus, Finger oder Taste bleibt nach kurzer Zeit nur die Kugel.
  const [touched, setTouched] = useState(true);
  useEffect(() => {
    let timer = setTimeout(() => setTouched(false), QUIET_MS);
    const wake = () => {
      setTouched(true);
      clearTimeout(timer);
      timer = setTimeout(() => setTouched(false), QUIET_MS);
    };
    const events = ["pointermove", "pointerdown", "keydown"];
    for (const name of events) document.addEventListener(name, wake);
    return () => {
      clearTimeout(timer);
      for (const name of events) document.removeEventListener(name, wake);
    };
  }, []);

  const send = (message: string) => {
    // "/neu" beginnt ein neues Gespräch (wie in der CLI); danach gilt z. B. die Mail-Sperre nicht mehr.
    if (["/neu", "/new"].includes(message.trim().toLowerCase())) {
      dispatch({ type: "new_session" });
      // Der Core vergisst das gemeinsame Gespräch (M8.7), damit alle Geräte neu beginnen.
      void transport.chat("/neu", state.sessionId, () => {}, new AbortController().signal).catch(() => {});
      return;
    }
    const controller = new AbortController();
    chatAbort.current = controller;
    dispatch({ type: "chat_start", message });
    void transport
      .chat(message, state.sessionId, (event) => dispatch({ type: "chat", event, now: now() }), controller.signal)
      .finally(() => dispatch({ type: "chat_end" }));
  };

  // Öffnung einmal je Programmstart, nach der Startsequenz; nicht beim Neuladen oder Verbinden.
  const openedChecked = useRef(false);
  useLayoutEffect(() => {
    if (booting || openedChecked.current) return;
    openedChecked.current = true;
    if (claimStart(undefined, INTRO_KEY) && settings.view === "kern" && lastGesture.current === -Infinity && !reducedMotion) begin(0);
  }, [booting, settings.view, begin, reducedMotion]);

  // Startmusik der Kern-Ansicht: einmal je Programmstart, beim ersten Verbinden, als Satz im Chat.
  const born = useRef(now());
  const songDue = useRef<boolean | null>(null);
  useEffect(() => {
    if (songDue.current === null) songDue.current = claimStart() && settings.view === "kern";
    if (!songDue.current || !state.connected) return;
    songDue.current = false;
    if (settings.view !== "kern" || !settings.startMusic || now() - born.current > START_WINDOW_MS) return;
    const song = startSong(IS_MAC, state.peer);
    const say = () => {
      if (song) send(song);
    };
    // Am Mac zuerst die eigene Route (ohne Rückfrage, nur wenn in jarvis.toml eingeschaltet).
    if (!IS_MAC || !transport.startSong) return say();
    void transport.startSong().then((answer) => {
      if (answer?.status === "aus") say();
      else if (answer?.status === "fehler") dispatch({ type: "notice", text: answer.text ?? "Das Startlied ging nicht." });
    });
    // Nur das Verbinden löst aus; spätere Änderungen an den Einstellungen nicht.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [state.connected]);

  const answer = (id: string, approve: boolean) => {
    // Die Karte verschwindet erst, wenn der Core die Antwort angenommen hat.
    return transport.confirm(id, approve).then((ok) => dispatch({ type: ok ? "confirm_answered" : "confirm_failed", id }));
  };

  // Das Overlay lässt Klicks durch, außer auf der Kugel und auf offenen Rückfragen.
  const reportHits = useCallback(
    (part: { ball?: HitRect | undefined; cards?: HitRect | undefined }) => {
      const next = { ...hits.current, ...part };
      if (JSON.stringify(next) === JSON.stringify(hits.current)) return;
      hits.current = next;
      transport.overlayHit?.([next.ball, next.cards].filter((rect) => rect !== undefined));
    },
    [transport],
  );
  const reportBall = useCallback((ball: HitRect) => reportHits({ ball }), [reportHits]);
  const cards = useRef<HTMLDivElement>(null);
  const asking = overlay && state.confirms.length > 0;
  useEffect(() => {
    if (!asking) return;
    const measure = () => {
      const box = cards.current?.getBoundingClientRect();
      if (box) reportHits({ cards: { x: box.x, y: box.y, width: box.width, height: box.height } });
    };
    measure();
    const timer = setInterval(measure, 200); // die Karten rutschen, wenn darüber etwas erscheint
    return () => {
      clearInterval(timer);
      reportHits({ cards: undefined });
    };
  }, [asking, reportHits]);

  const current = Math.max(clock, now());
  const stopped = state.stoppedAt !== null && current - state.stoppedAt < STOP_NOTICE_MS;
  const ring = ringOf(state, current);
  const kern = !overlay && (gestured || settings.view === "kern");
  const brain = !overlay && !kern && !showFull(settings.view);
  const full = !overlay && !brain && !kern;
  const calm = brain || kern; // die ruhigen Ansichten: wenig Text, Felder nur bei Bedarf
  const travelling = state.peer === "reise";
  const linked = travelling ? "Getrennt, Reisemodus" : state.peer === "pc" ? "PC verbunden" : "Core verbunden";
  // Die Gehirn-Ansicht blendet "verbunden" aus; den Reisemodus nie.
  const hushed = calm && state.connected && !travelling;
  const meeting = !overlay && inMeeting(state, current);
  const threeD = !webglFailed && full && wants3d(settings.threeD);
  // Situatives HUD (M3.7): was gerade wichtig ist, steht vorn; im Overlay nur das.
  const { focus, why } = focusOf({ state, tiles, now: current });
  // Gehirn-Ansicht (M3.13): nur die Kugel; Arbeit, Termin und Rückfrage holen ihr Panel nach vorn.
  const panels = overlay || calm ? overlayPanels(focus) : { activity: true, tiles: true };
  const shown = kern ? { ...panels, activity: false } : panels; // dort leuchtet, wer arbeitet
  const spoken = [...state.messages].reverse().find((m) => m.role !== "me");
  const caption = spoken ? (spoken.text.length > CAPTION_CHARS ? `${spoken.text.slice(0, CAPTION_CHARS)} …` : spoken.text) : null;
  // Gesicht statt Kugel; im Overlay bleibt immer die Kugel (schwebend).
  const face = !kern && settings.look === "gesicht" && !webglFailed && !meeting && (brain || threeD);
  const orbOn = !kern && !face && !meeting && !webglFailed && (brain || threeD || overlay);
  // Still nur, solange nichts gebraucht wird: Rückfrage, Fehler, Not-Aus und gewünschte Ansichten bleiben sichtbar.
  const needed = !state.connected || state.confirms.length > 0 || typing || stopped || state.stopFailed;
  const quiet = calm && !touched && !needed && !meeting && ring !== "error" && focus !== "ansicht";
  const toggleFullscreen = () => {
    try {
      if (document.fullscreenElement) void document.exitFullscreen();
      else void document.documentElement.requestFullscreen?.();
    } catch {
      // Vollbild nicht erlaubt (z. B. eingebettet): die Ansicht bleibt, wie sie ist
    }
  };

  useEffect(() => {
    listening.current = micOf(state, current) === "an" && (ring === "listening" || ring === "confirm" || ring === "dictation");
  });

  // Töne (M3.3) bei Übergängen: verbunden, neue Rückfrage, Not-Aus, Fehler, Erinnerung (M4.13).
  const previous = useRef<{ connected: boolean; ring: Ring; confirms: number; stoppedAt: number | null; failed: boolean; remindedAt: number | null }>({
    connected: false,
    ring: "offline",
    confirms: 0,
    stoppedAt: null,
    failed: false,
    remindedAt: null,
  });
  useEffect(() => {
    const before = previous.current;
    if (state.connected && !before.connected) play("boot");
    if (state.confirms.length > before.confirms) play("confirm");
    if (state.stoppedAt !== null && state.stoppedAt !== before.stoppedAt) play("stop");
    if ((state.stopFailed && !before.failed) || (ring === "error" && before.ring !== "error")) play("error");
    if (state.remindedAt !== null && state.remindedAt !== before.remindedAt) play("alarm");
    previous.current = {
      connected: state.connected,
      ring,
      confirms: state.confirms.length,
      stoppedAt: state.stoppedAt,
      failed: state.stopFailed,
      remindedAt: state.remindedAt,
    };
  }, [state.connected, ring, state.confirms.length, state.stoppedAt, state.stopFailed, state.remindedAt, play]);

  return (
    <div className={`hud${overlay ? " overlay" : ""}${brain ? " brain" : ""}${full ? " full" : ""}${face ? " face" : ""}${kern ? " kern" : ""}${kern && typing ? " typing" : ""}${quiet ? " quiet" : ""}${kern && intro ? " opening" : ""}${ring === "speaking" ? " talking" : ""}${state.inputActive ? " input-active" : ""}`}>
      {booting ? <BootSequence connected={state.connected} onDone={endBoot} /> : null}
      {kern ? (
        <KernView
          ring={ring}
          lit={litOf(state, current)}
          colors={state.teamColors}
          name={state.assistant}
          mic={micOf(state, current)}
          level={state.level}
          now={now}
          intro={intro}
          onStage={onStage}
          onEnd={onEnd}
          onStats={onStats}
          onFlat={onFlat}
        />
      ) : null}
      {face ? (
        <SafeBoundary onError={noWebgl}>
          <Suspense fallback={null}>
            <Head ring={ring} scheme={settings.scheme} level={state.level} now={now} onFail={noWebgl} />
          </Suspense>
        </SafeBoundary>
      ) : null}
      <header className="top">
        {calm ? null : <h1>J.A.R.V.I.S.</h1>}
        <span
          className={`link link-${state.connected && !travelling ? "up" : "down"}`}
          title={state.connected ? linked : undefined}
          role={hushed ? "img" : undefined}
          aria-label={hushed ? linked : undefined}
        >
          {hushed ? "" : state.connected ? linked : (state.problem ?? "Verbinde …")}
        </span>
        {state.mode !== "normal" ? (
          <span className="mode-badge" title="Aktiver Modus. Ändert nur Antwortstil und Erinnerungen, nie Rechte.">
            Modus: {state.mode}
          </span>
        ) : null}
        {state.model !== null && !kern ? (
          <span className="mode-badge" title="Dieses Modell hat zuletzt geantwortet.">
            {state.model}
          </span>
        ) : null}
        {state.recording ? (
          <span className="eye" role="status" title={keys("Vormachen: Strg+Alt+R beendet die Aufnahme")}>
            ● Aufnahme läuft
          </span>
        ) : null}
        {cameraOn(state, current) ? (
          <span className="eye" role="status" title="Bilder bleiben auf diesem Rechner. Gespeichert wird nur ein Scan, den du behalten willst.">
            ● Kamera an
          </span>
        ) : null}
        {state.inputActive ? (
          <span className="eye" role="status" title={keys("Not-Aus: Strg+Alt+N oder Maus in die linke obere Ecke")}>
            bedient Maus und Tastatur
          </span>
        ) : null}
        {full ? (
          <time className="clock">
            {new Date(current).toLocaleTimeString("de-DE", { hour: "2-digit", minute: "2-digit" })}
            <small>{new Date(current).toLocaleDateString("de-DE", { weekday: "short", day: "2-digit", month: "long" })}</small>
          </time>
        ) : null}
        <SettingsMenu settings={settings} onChange={changeSettings} />
        <StopButton onStop={stop} failed={state.stopFailed} />
      </header>
      {stopped ? (
        <div className="stopped" role="alert">
          Not-Aus: alles angehalten.
        </div>
      ) : null}
      <main className={`focus-${focus}`} data-why={why}>
        <div className="center">
          {meeting && !kern ? (
            <TeamView speaking={state.agent} colors={state.teamColors} drawn={!webglFailed} onFail={noWebgl} />
          ) : null}
          {meeting || kern ? null : <FloatingBall active={overlay} report={reportBall}>
            <StateRing ring={ring} mic={micOf(state, current)} flat={!orbOn && !face} onDoubleClick={overlay ? undefined : toggleFullscreen}>
              {orbOn ? (
                <SafeBoundary onError={noWebgl}>
                  <Suspense fallback={null}>
                    <Orb ring={ring} scheme={state.agent ? agentScheme(state.agent, state.teamColors[state.agent]) : settings.scheme} onFail={noWebgl} />
                  </Suspense>
                </SafeBoundary>
              ) : null}
              {orbOn || face ? null : <Visualizer level={state.level} now={now} />}
            </StateRing>
          </FloatingBall>}
          {calm && caption ? (
            <p className="caption" aria-live="polite">
              {caption}
            </p>
          ) : null}
          <div className="confirms" ref={cards}>
            {state.confirms.map((item) => (
              <ConfirmCard key={item.id} item={item} delayed={overlay} onAnswer={answer} />
            ))}
          </div>
        </div>
        {shown.activity ? <ActivityList activities={state.activities} focused={focus === "activity"} /> : null}
        {overlay || (brain && !typing) ? null : <ChatPanel messages={state.messages} busy={state.chatting} name={state.assistant} onSend={send} />}
      </main>
      {calm ? (
        <button type="button" className="keyboard" aria-pressed={typing} onClick={() => setTyping((open) => !open)}>
          {typing ? "Schließen" : kern ? "Verlauf" : "Tastatur"}
        </button>
      ) : null}
      {shown.tiles || meeting ? <TileGrid
          tiles={tiles}
          focus={focus}
          problem={tilesProblem}
          only={meeting ? "missionen" : overlay && focus !== "ansicht" ? "termine" : null}
          view={focus === "ansicht" ? (state.view?.name ?? null) : null}
        /> : null}
    </div>
  );
}
