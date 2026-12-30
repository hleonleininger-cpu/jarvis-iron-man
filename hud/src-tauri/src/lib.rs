//! JARVIS HUD als Desktop-App (M3.2, M3.5, Rest von M0.5). Der Rust-Teil spricht mit dem Core,
//! die Oberfläche bekommt nur Ereignisse (ADR-024). Systemweit: Not-Aus Strg+Alt+N, Overlay
//! Strg+Alt+O, Bildschirm-Schalter Strg+Alt+B (M4.8). Tray-Menü mit HUD zeigen, Overlay,
//! Bildschirm an/aus, Not-Aus, Autostart, Beenden. Das Schließen des
//! Fensters versteckt es nur: Kürzel und Not-Aus bleiben aktiv, Beenden geht über das Tray.
//! macOS (M2.14): dieselbe App in der Menüleiste; Bildschirm lesen und Vormachen gibt es im Core
//! nur für Windows und fehlen dort deshalb im Menü und bei den Kürzeln.

mod core;
mod sse;
mod ziel;

use std::collections::hash_map::Entry;
use std::collections::HashMap;
use std::pin::pin;
use std::sync::atomic::{AtomicBool, AtomicU32, Ordering};
use std::sync::{Arc, Mutex};
use std::time::Duration;

use futures_util::future;
use serde::{Deserialize, Serialize};
use tauri::async_runtime::JoinHandle;
use tauri::menu::{CheckMenuItem, Menu, MenuItem, PredefinedMenuItem};
use tauri::tray::TrayIconBuilder;
use tauri::{AppHandle, Emitter, Manager, PhysicalSize, State, WindowEvent};
use tauri_plugin_autostart::{MacosLauncher, ManagerExt};
use tauri_plugin_global_shortcut::{GlobalShortcutExt, Shortcut, ShortcutState};

use crate::core::{local_base, Core, DEFAULT_CORE_URL};
use crate::sse::ServerEvent;
use crate::ziel::{choose, read_keychain};

/// Vormachen (M4.14) kann der Core nur unter Windows. Den Bildschirm liest er auch am Mac (M17.3).
const RECORDING: bool = !cfg!(target_os = "macos");

const STOP_TIMEOUT: Duration = Duration::from_secs(5);
const RETRY_MIN: Duration = Duration::from_secs(1);
const RETRY_MAX: Duration = Duration::from_secs(10);
/// So oft schaut das Overlay, ob die Maus auf der schwebenden Kugel liegt.
const FOLLOW_MOUSE: Duration = Duration::from_millis(60);
/// macOS: so lange läuft die Animation aus dem Vollbild; vorher zählt keine neue Größe.
const LEAVE_FULLSCREEN: Duration = Duration::from_millis(900);
/// So oft sieht das HUD nach, ob die App daneben noch ein Fenster hat.
const WATCH_NEIGHBOUR: Duration = Duration::from_millis(1500);
/// Fenster des aktuellen Schreibtischs, vorne zuerst, nur Prozess und Rahmen: keine Titel, keine
/// Freigabe nötig.
const WINDOWS_SCRIPT: &str = "ObjC.import('CoreGraphics'); \
ObjC.deepUnwrap(ObjC.castRefToObject($.CGWindowListCopyWindowInfo(\
$.kCGWindowListOptionOnScreenOnly | $.kCGWindowListExcludeDesktopElements, $.kCGNullWindowID)))\
.filter((w) => w.kCGWindowLayer === 0)\
.map((w) => { const b = w.kCGWindowBounds; \
return [w.kCGWindowOwnerPID, b.X, b.Y, b.Width, b.Height].join(' ') })\
.join(';')";
/// N wie Not-Aus: auf deutscher Tastatur ohne AltGr-Zeichen. Windows meldet AltGr als Strg+Alt;
/// Strg+Alt+Q (= AltGr+Q = "@") würde jedes getippte @ schlucken. Strg+Alt+F12 öffnet auf vielen
/// Windows-Rechnern die Intel-Grafiksteuerung und ist unter X11 ein Konsolenwechsel.
pub const DEFAULT_STOP_KEY: &str = "ctrl+alt+n";
pub const OVERLAY_KEY: &str = "ctrl+alt+o";
/// B wie Bildschirm (M4.8): nur hier und im Tray lässt sich das Sehen EINschalten.
pub const SCREEN_KEY: &str = "ctrl+alt+b";
/// R wie Rekorder (M4.14): Vormachen-Aufnahme starten und beenden, nur hier und im Tray.
pub const RECORD_KEY: &str = "ctrl+alt+r";
/// Kürzel des Sprachclients (M2.13): das HUD darf sie nie belegen.
const VOICE_KEYS: [&str; 4] = ["ctrl+alt+j", "ctrl+alt+s", "ctrl+alt+x", "ctrl+alt+d"];
/// Tasten mit AltGr-Zeichen auf der deutschen Tastatur (@ € µ ² ³ { [ ] } \ ~ |).
const ALTGR_KEYS: [&str; 22] = [
    "q",
    "e",
    "m",
    "2",
    "3",
    "7",
    "8",
    "9",
    "0",
    "digit2",
    "digit3",
    "digit7",
    "digit8",
    "digit9",
    "digit0",
    "minus",
    "ß",
    "bracketright",
    "+",
    "intlbackslash",
    "<",
    "keyq",
];

struct Hud {
    core: Arc<Core>,
    /// Der laufende Ereignisstrom; ein neuer Aufruf (Neuladen der Seite) ersetzt ihn.
    events: Mutex<Option<JoinHandle<()>>>,
    chats: Mutex<HashMap<u64, JoinHandle<()>>>,
    overlay: AtomicBool,
    /// Zählt die Umschaltungen: ein Folgen der Maus endet, sobald sich die Nummer ändert.
    overlay_run: AtomicU32,
    /// Wo das Overlay die Maus annimmt: Kugel (M17.11) und offene Rückfragen, laut Oberfläche.
    hits: Mutex<Vec<HitRect>>,
    stop_key: Mutex<Option<Shortcut>>,
    /// Anzeige des Not-Aus-Kürzels im Tray, z. B. "ctrl+alt+n".
    stop_label: Mutex<String>,
    overlay_key: Mutex<Option<Shortcut>>,
    screen_key: Mutex<Option<Shortcut>>,
    /// Bildschirm-Schalter laut Core (aus den Ereignissen `snapshot` und `screen_switch`).
    screen: Arc<AtomicBool>,
    /// Das HUD liegt links, rechts daneben eine geöffnete App (nur Mac, ein Bildschirm).
    beside: AtomicBool,
    /// Zählt die geöffneten Apps: nur die jüngste wird beobachtet.
    beside_run: AtomicU32,
    record_key: Mutex<Option<Shortcut>>,
    /// Läuft eine Vormachen-Aufnahme? (Ereignisse `snapshot` und `recording`.)
    recording: Arc<AtomicBool>,
    /// Kürzel, die sich nicht registrieren ließen (z. B. von einem anderen Programm belegt).
    problems: Mutex<Vec<String>>,
    /// Die Oberfläche hört zu: ab dann gehen Gesten als Meldung an sie.
    listening: AtomicBool,
}

#[derive(Clone, Serialize)]
struct Connection {
    connected: bool,
    problem: Option<String>,
    /// "lokal", "pc" oder "reise" (PC fehlt, Reise-Core hier): welchen Core das HUD zeigt.
    peer: &'static str,
}

#[derive(Clone, Serialize)]
struct ChatEvent {
    id: u64,
    event: String,
    data: serde_json::Map<String, serde_json::Value>,
}

/// Normalisiert und prüft das Not-Aus-Kürzel (einstellbar über JARVIS_HUD_STOP_KEY).
pub fn stop_key_from(raw: Option<&str>) -> Result<String, String> {
    let key = raw
        .unwrap_or(DEFAULT_STOP_KEY)
        .trim()
        .to_lowercase()
        .replace(' ', "");
    if VOICE_KEYS.contains(&key.as_str())
        || key == OVERLAY_KEY
        || key == SCREEN_KEY
        || key == RECORD_KEY
    {
        return Err(format!(
            "Das Not-Aus-Kürzel {key} ist schon belegt (Sprachclient/Overlay)."
        ));
    }
    let parts: Vec<&str> = key.split('+').collect();
    // Strg UND Alt: sonst würden systemweit Kürzel wie Strg+C oder Alt+F4 gekapert.
    if !(parts.contains(&"ctrl") && parts.contains(&"alt")) {
        return Err(format!(
            "Das Not-Aus-Kürzel {key} braucht Strg und Alt (z. B. ctrl+alt+n)."
        ));
    }
    let last = parts.last().copied().unwrap_or_default();
    if !parts.contains(&"shift") && ALTGR_KEYS.contains(&last) {
        return Err(format!(
            "Das Not-Aus-Kürzel {key} ist auf deutscher Tastatur ein AltGr-Zeichen (z. B. @) und würde beim Tippen auslösen."
        ));
    }
    key.parse::<Shortcut>()
        .map_err(|_| format!("Ungültiges Kürzel: {key}"))?;
    Ok(key)
}

fn emit<T: Serialize + Clone>(app: &AppHandle, name: &str, payload: T) {
    let _ = app.emit(name, payload);
}

// ------------------------------------------------------------------------------------ Befehle
#[tauri::command]
/// Startet den Ereignisstrom. Ein erneuter Aufruf (Neuladen der Seite, Absturz der Webview)
/// beendet den alten Strom und die Chats der alten Seite und verbindet neu; der Core schickt
/// dann einen frischen `snapshot`.
fn events_start(app: AppHandle, hud: State<'_, Hud>) {
    for (_, task) in hud.chats.lock().expect("chats").drain() {
        task.abort();
    }
    let core = hud.core.clone();
    let screen = hud.screen.clone();
    let recording = hud.recording.clone();
    let task = tauri::async_runtime::spawn(async move {
        let mut delay = RETRY_MIN;
        loop {
            let peer = core.choose_side().await;
            let opened = AtomicBool::new(false);
            let stream = core.stream(
                core.events_request(),
                |event: ServerEvent| {
                    if let Some(on) = screen_switch_of(&event) {
                        screen.store(on, Ordering::SeqCst);
                    }
                    // nur frische Meldungen: ein neu gestartetes HUD am PC bleibt sichtbar.
                    // Ein Fenster am PC verschiebt nie das HUD am Mac.
                    let fresh =
                        peer != "pc" && (event.event != "snapshot" || cfg!(target_os = "macos"));
                    if let Some(open) = flag_of(&event, "app_window").filter(|_| fresh) {
                        set_beside(&app, open);
                    }
                    // Am Mac öffnete eine Aktion des PCs eine App (ADR-053): ebenso Platz machen
                    if let Some(open) = mac_window_of(&event).filter(|_| cfg!(target_os = "macos"))
                    {
                        set_beside(&app, open);
                    }
                    // Die laufende App erfährt die Geste so; ihre Marke gilt nur einem neuen HUD
                    if event.event == "geste" {
                        fresh_gesture();
                    }
                    // "Öffne JARVIS am PC" holt es auch dann, wenn es zurückgetreten ist
                    if event.event == "show" {
                        if let Some(hud) = app.try_state::<Hud>() {
                            hud.beside.store(false, Ordering::SeqCst);
                        }
                    }
                    if let Some(on) = flag_of(&event, "recording") {
                        recording.store(on, Ordering::SeqCst);
                    }
                    if hides_window(&event) {
                        if let Some(window) = app.get_webview_window("main") {
                            // wie beim X: sonst bliebe am Mac ein schwarzer Schreibtisch
                            let _ = window.set_fullscreen(false);
                            let _ = window.hide();
                        }
                    }
                    if wakes_window(&event) {
                        show_main(&app);
                    }
                    emit(&app, "hud://server", event)
                },
                || {
                    opened.store(true, Ordering::SeqCst);
                    emit(
                        &app,
                        "hud://connection",
                        Connection {
                            connected: true,
                            problem: None,
                            peer,
                        },
                    );
                },
            );
            // Im Reisemodus nebenher nach dem PC sehen; ist er zurück, sofort dorthin.
            let result = if peer == "reise" {
                match future::select(pin!(stream), pin!(core.pc_returns())).await {
                    future::Either::Left((result, _)) => result,
                    future::Either::Right(_) => continue,
                }
            } else {
                stream.await
            };
            let problem = match result {
                Ok(()) => "Die Verbindung zum Core ist abgerissen.".to_string(),
                Err(problem) => problem,
            };
            if opened.load(Ordering::SeqCst) {
                delay = RETRY_MIN;
            }
            emit(
                &app,
                "hud://connection",
                Connection {
                    connected: false,
                    problem: Some(problem),
                    peer,
                },
            );
            tokio::time::sleep(delay).await;
            delay = (delay * 2).min(RETRY_MAX);
        }
    });
    if let Some(old) = hud.events.lock().expect("events").replace(task) {
        old.abort();
    }
}

#[tauri::command]
/// `id` vergibt die Oberfläche selbst: so kann sie Ereignisse zuordnen, die schon kommen, bevor
/// dieser Aufruf zurückkehrt. Eine bereits laufende Nummer wird abgelehnt.
fn chat_start(
    app: AppHandle,
    hud: State<'_, Hud>,
    id: u64,
    message: String,
    session_id: Option<String>,
) -> Result<(), String> {
    let core = hud.core.clone();
    // Prüfen und Eintragen unter einer Sperre, auch über das Starten hinweg: ein sehr schneller
    // Chat trägt sich sonst aus, bevor er eingetragen ist, und bliebe als Leiche in der Liste.
    let mut chats = hud.chats.lock().expect("chats");
    let Entry::Vacant(slot) = chats.entry(id) else {
        return Err(format!("Chat {id} läuft schon."));
    };
    let task = tauri::async_runtime::spawn(async move {
        let request = core.chat_request(&message, session_id.as_deref());
        let result = core
            .stream(
                request,
                |event: ServerEvent| {
                    emit(
                        &app,
                        "hud://chat",
                        ChatEvent {
                            id,
                            event: event.event,
                            data: event.data,
                        },
                    )
                },
                || {},
            )
            .await;
        if let Err(problem) = result {
            let mut data = serde_json::Map::new();
            data.insert("message".into(), problem.into());
            emit(
                &app,
                "hud://chat",
                ChatEvent {
                    id,
                    event: "error".into(),
                    data,
                },
            );
        }
        emit(&app, "hud://chat_end", id);
        if let Some(hud) = app.try_state::<Hud>() {
            hud.chats.lock().expect("chats").remove(&id);
        }
    });
    slot.insert(task);
    Ok(())
}

#[tauri::command]
fn chat_cancel(app: AppHandle, hud: State<'_, Hud>, id: u64) {
    if let Some(task) = hud.chats.lock().expect("chats").remove(&id) {
        task.abort();
        emit(&app, "hud://chat_end", id);
    }
}

#[tauri::command]
async fn confirm(hud: State<'_, Hud>, id: String, approve: bool) -> Result<bool, String> {
    Ok(hud.core.confirm(&id, approve).await)
}

#[tauri::command]
async fn stop(app: AppHandle, hud: State<'_, Hud>) -> Result<bool, String> {
    Ok(emergency_stop(&app, &hud).await)
}

/// So frisch muss die Marke der Klatsch-Geste sein (ein neues HUD braucht ein paar Sekunden).
const GESTURE_FRESH: Duration = Duration::from_secs(30);

/// Liegt eine frische Marke der Geste? Ihr Alter in Millisekunden (Uhr dieses Rechners); sie wird
/// dabei verbraucht, auch eine alte.
pub fn take_marker(path: &std::path::Path, now: std::time::SystemTime) -> Option<u64> {
    let modified = std::fs::metadata(path)
        .and_then(|meta| meta.modified())
        .ok()?;
    let _ = std::fs::remove_file(path);
    let age = now.duration_since(modified).unwrap_or_default();
    (age <= GESTURE_FRESH).then_some(age.as_millis() as u64)
}

/// Datei im Ordner ~/.jarvis dieses Rechners.
fn local_file(name: &str) -> Option<std::path::PathBuf> {
    let home = std::env::var_os(if cfg!(windows) { "USERPROFILE" } else { "HOME" })?;
    Some(std::path::Path::new(&home).join(".jarvis").join(name))
}

fn fresh_gesture() -> Option<u64> {
    take_marker(&local_file("geste")?, std::time::SystemTime::now())
}

/// Die Oberfläche holt die Marke, sobald sie zuhört. Vorher lässt die App sie liegen: eine Meldung
/// an eine noch ladende Seite ginge verloren.
#[tauri::command]
fn take_gesture(hud: State<'_, Hud>) -> Option<u64> {
    hud.listening.store(true, Ordering::SeqCst);
    fresh_gesture()
}

/// Was die Oberfläche über die Öffnungs-Sequenz meldet: Zahlen und feste Wörter, keine Inhalte.
#[derive(serde::Deserialize)]
pub struct IntroReport {
    seite: String,
    fassung: String,
    grund: String,
    versatz_ms: f64,
    dauer_ms: f64,
    verdeckt_ms: f64,
    fps: f64,
    fps_min: f64,
    stufe: u8,
    /// Fehlertext der Grafik, sonst leer.
    fehler: String,
}

/// Eine Zeile je Sequenz. `start`: Sekunden seit 1970, daneben die Uhrzeit (UTC), beides nach der
/// Uhr dieses Rechners.
pub fn report_line(report: &IntroReport, now: Duration) -> String {
    let word = |text: &str| -> String {
        text.chars()
            .filter(|c| c.is_ascii_lowercase() || *c == '-')
            .take(24)
            .collect()
    };
    let problem: String = report
        .fehler
        .chars()
        .map(|c| if c.is_control() || c == '"' { ' ' } else { c })
        .take(200)
        .collect();
    let start = now.as_secs_f64() - report.dauer_ms / 1000.0;
    let day = start.max(0.0) as u64 % 86_400;
    let (hour, minute, second) = (day / 3600, day / 60 % 60, day % 60);
    format!(
        "start={start:.1} utc={hour:02}:{minute:02}:{second:02} seite={} fassung={} grund={} versatz_ms={:.0} dauer_ms={:.0} verdeckt_ms={:.0} fps={:.1} fps_min={:.1} stufe={} fehler=\"{problem}\"\n",
        word(&report.seite),
        word(&report.fassung),
        word(&report.grund),
        report.versatz_ms,
        report.dauer_ms,
        report.verdeckt_ms,
        report.fps,
        report.fps_min,
        report.stufe,
    )
}

/// Größer wird das Protokoll nicht; danach beginnt es neu.
const REPORT_MAX: u64 = 64 * 1024;

#[tauri::command]
fn intro_report(report: IntroReport) {
    use std::io::Write;
    let Some(path) = local_file("sequenz.log") else {
        return;
    };
    let full = std::fs::metadata(&path).is_ok_and(|meta| meta.len() > REPORT_MAX);
    let now = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .unwrap_or_default();
    let mut options = std::fs::OpenOptions::new();
    options.create(true).write(true);
    if full {
        options.truncate(true);
    } else {
        options.append(true);
    }
    if let Ok(mut file) = options.open(path) {
        let _ = file.write_all(report_line(&report, now).as_bytes());
    }
}

#[tauri::command]
async fn start_song(hud: State<'_, Hud>) -> Result<serde_json::Value, String> {
    hud.core.start_song().await
}

#[tauri::command]
async fn tiles(hud: State<'_, Hud>) -> Result<serde_json::Value, String> {
    hud.core.tiles().await
}

#[tauri::command]
fn shortcut_problems(hud: State<'_, Hud>) -> Vec<String> {
    hud.problems.lock().expect("problems").clone()
}

#[tauri::command]
fn overlay_state(hud: State<'_, Hud>) -> bool {
    hud.overlay.load(Ordering::SeqCst)
}

/// Stand des Bildschirm-Schalters aus einem Ereignis, falls es ihn enthält.
pub fn screen_switch_of(event: &ServerEvent) -> Option<bool> {
    flag_of(event, "screen_switch")
}

/// Eine Aktion des PCs hat am Mac eine App geöffnet: das HUD am Mac macht ihr Platz wie bei einer
/// eigenen App. Ein `app_window` vom PC meint dagegen eine App am PC und zählt hier nie.
pub fn mac_window_of(event: &ServerEvent) -> Option<bool> {
    flag_of(event, "mac_window")
}

/// Der Sprachclient hört zu (Wake Word erkannt oder Folgefrage): dann soll das Fenster aufgehen.
pub fn wakes_window(event: &ServerEvent) -> bool {
    // "show": der Mac hat beim Start "Auch auf dem PC öffnen?" mit Ja beantwortet
    event.event == "show"
        || (event.event == "state"
            && event.data.get("state").and_then(|v| v.as_str()) == Some("HÖRT ZU"))
}

/// "hide": Ruhe nach "Gute Nacht" (ADR-023). Nur ausblenden, Tray und Not-Aus-Kürzel bleiben.
pub fn hides_window(event: &ServerEvent) -> bool {
    event.event == "hide"
}

/// Feld `on` eines Zustands-Ereignisses (`kind`) oder seines Eintrags im Snapshot.
pub fn flag_of(event: &ServerEvent, kind: &str) -> Option<bool> {
    let data = if event.event == kind {
        &event.data
    } else if event.event == "snapshot" {
        event.data.get(kind)?.as_object()?
    } else {
        return None;
    };
    data.get("on")?.as_bool()
}

/// Kürzel und Tray: Vormachen-Aufnahme (M4.14) starten oder beenden. Starten nimmt der Core nur
/// vom PC selbst an, nie vom Modell.
fn toggle_recording(app: &AppHandle) {
    let app = app.clone();
    tauri::async_runtime::spawn(async move {
        let Some(hud) = app.try_state::<Hud>() else {
            return;
        };
        let on = !hud.recording.load(Ordering::SeqCst);
        let text = match hud.core.recording(on).await {
            Ok(answer) => {
                hud.recording.store(on, Ordering::SeqCst);
                if on {
                    "Aufnahme läuft: mach den Ablauf in EINEM Fenster vor (höchstens 2 Minuten, 10 Schritte). Strg+Alt+R beendet.".to_string()
                } else {
                    recording_done(&answer)
                }
            }
            Err(problem) => format!("Vormachen: {problem}"),
        };
        emit(&app, "hud://notice", text);
    });
}

/// Hinweis nach dem Beenden: Name und Zahl der Schritte (nur hier, nie im Audit).
pub fn recording_done(answer: &serde_json::Value) -> String {
    let last = &answer["letzte"];
    if last["ok"].as_bool() != Some(true) {
        return "Aufnahme beendet, aber nichts aufgenommen.".to_string();
    }
    let name = last["name"].as_str().unwrap_or("?");
    let steps = last["schritte"].as_u64().unwrap_or(0);
    format!("Ablauf \"{name}\" gespeichert ({steps} Schritte). Abspielen: \"Spiel den Ablauf ab\".")
}

/// Kürzel und Tray: schaltet um. Aus geht immer, an nur hier (der Core nimmt "an" nur vom PC
/// selbst an). Ergebnis als Hinweis an die Oberfläche.
fn toggle_screen(app: &AppHandle) {
    let app = app.clone();
    tauri::async_runtime::spawn(async move {
        let Some(hud) = app.try_state::<Hud>() else {
            return;
        };
        let on = !hud.screen.load(Ordering::SeqCst);
        if hud.core.screen(on).await {
            hud.screen.store(on, Ordering::SeqCst);
            let text = if on {
                "Bildschirm-Schalter AN: JARVIS darf den Bildschirm lesen (Strg+Alt+B schaltet aus)."
            } else {
                "Bildschirm-Schalter aus."
            };
            emit(&app, "hud://notice", text.to_string());
        } else {
            emit(
                &app,
                "hud://notice",
                "Bildschirm-Schalter: der Core hat nicht geantwortet.".to_string(),
            );
        }
    });
}

// ---------------------------------------------------------------------------- Not-Aus, Overlay
/// Not-Aus: bricht die eigenen Chat-Ströme ab und ruft POST /v1/stop direkt aus Rust, also auch
/// dann, wenn die Oberfläche hängt. Ergebnis geht als Ereignis an die Oberfläche.
async fn emergency_stop(app: &AppHandle, hud: &Hud) -> bool {
    let chats: Vec<(u64, JoinHandle<()>)> = hud.chats.lock().expect("chats").drain().collect();
    for (id, task) in chats {
        task.abort();
        emit(app, "hud://chat_end", id);
    }
    let ok = hud.core.stop(STOP_TIMEOUT).await;
    emit(app, "hud://stop_result", ok);
    ok
}

/// Bereich der Oberfläche in CSS-Pixeln, in dem das Overlay die Maus annimmt.
#[derive(Clone, Copy, Debug, PartialEq, Deserialize)]
pub struct HitRect {
    x: f64,
    y: f64,
    width: f64,
    height: f64,
}

/// Liegt der Mauszeiger auf diesem Bereich? Zeiger und Fensterecke in Bildschirmpixeln.
fn over(cursor: (f64, f64), origin: (f64, f64), scale: f64, rect: HitRect) -> bool {
    let x = (cursor.0 - origin.0) / scale - rect.x;
    let y = (cursor.1 - origin.1) / scale - rect.y;
    (0.0..rect.width).contains(&x) && (0.0..rect.height).contains(&y)
}

fn over_any(cursor: (f64, f64), origin: (f64, f64), scale: f64, rects: &[HitRect]) -> bool {
    rects.iter().any(|rect| over(cursor, origin, scale, *rect))
}

/// Nur bei einem Bildschirm rückt das HUD zur Seite; mit zweitem legt der Core die App dorthin.
pub fn makes_room(mac: bool, monitors: usize, overlay: bool) -> bool {
    mac && monitors < 2 && !overlay
}

/// Am PC gehört die geöffnete App nach vorne: das HUD geht in die Taskleiste und bleibt dort, bis
/// Master es selbst holt ("Hey Jarvis" am Mac wirft es nicht wieder über die App).
pub fn steps_back(mac: bool, overlay: bool) -> bool {
    !mac && !overlay
}

/// Eine App wurde geöffnet (Platz machen: linke Hälfte, am PC zurücktreten) oder geschlossen.
fn set_beside(app: &AppHandle, open: bool) {
    let (Some(window), Some(hud)) = (app.get_webview_window("main"), app.try_state::<Hud>()) else {
        return;
    };
    if !open {
        // Am PC bleibt das HUD, wo es ist: es zieht sich nie selbst wieder nach vorne.
        if hud.beside.swap(false, Ordering::SeqCst) && cfg!(target_os = "macos") {
            let _ = window.set_fullscreen(true);
        }
        return;
    }
    let monitors = window.available_monitors().map_or(1, |all| all.len());
    let overlay = hud.overlay.load(Ordering::SeqCst);
    if makes_room(cfg!(target_os = "macos"), monitors, overlay) {
        hud.beside.store(true, Ordering::SeqCst);
        let run = hud.beside_run.fetch_add(1, Ordering::SeqCst) + 1;
        let app = app.clone();
        tauri::async_runtime::spawn(async move {
            move_left(app.clone()).await;
            watch_neighbour(app, run).await;
        });
    } else if steps_back(cfg!(target_os = "macos"), overlay) && window.is_visible().unwrap_or(false)
    {
        hud.beside.store(true, Ordering::SeqCst);
        let _ = window.minimize();
    }
}

async fn move_left(app: AppHandle) {
    let (Some(window), Some(hud)) = (app.get_webview_window("main"), app.try_state::<Hud>()) else {
        return;
    };
    if window.is_fullscreen().unwrap_or(false) {
        let _ = window.set_fullscreen(false);
        tokio::time::sleep(LEAVE_FULLSCREEN).await;
    }
    if !hud.beside.load(Ordering::SeqCst) {
        return;
    }
    if let Ok(Some(monitor)) = window.current_monitor() {
        let area = monitor.work_area();
        let half = PhysicalSize::new(area.size.width / 2, area.size.height);
        let _ = window.set_position(area.position);
        let _ = window.set_size(half);
        let _ = window.show();
    }
}

/// Ein sichtbares Fenster: Prozess und Rahmen in Bildschirmpunkten.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Win {
    pub pid: u32,
    pub x: f64,
    pub y: f64,
    pub width: f64,
    pub height: f64,
}

/// Liest die Ausgabe von [`WINDOWS_SCRIPT`]: je Fenster "pid x y breite höhe;", vorne zuerst.
pub fn parse_windows(out: &str) -> Vec<Win> {
    out.split(';')
        .filter_map(|part| {
            let mut fields = part.split_whitespace();
            let pid = fields.next()?.parse().ok()?;
            let mut number = || fields.next()?.parse::<f64>().ok();
            Some(Win {
                pid,
                x: number()?,
                y: number()?,
                width: number()?,
                height: number()?,
            })
        })
        .collect()
}

/// Kleine Leisten und Hinweise zählen nicht.
fn is_window(win: &Win) -> bool {
    win.width >= 200.0 && win.height >= 200.0
}

/// Die App neben dem HUD: das vorderste Fenster, dessen Mitte rechts davon liegt.
pub fn neighbour(windows: &[Win], own: u32) -> Option<u32> {
    let hud = windows
        .iter()
        .find(|win| win.pid == own && is_window(win))?;
    windows
        .iter()
        .find(|win| win.pid != own && is_window(win) && win.x + win.width / 2.0 > hud.x + hud.width)
        .map(|win| win.pid)
}

/// Hat diese App kein Fenster mehr? `None`: das HUD selbst ist gerade nicht zu sehen (anderer
/// Schreibtisch oder ausgeblendet), dann gibt es kein Urteil.
pub fn neighbour_gone(windows: &[Win], own: u32, neighbour: u32) -> Option<bool> {
    windows
        .iter()
        .find(|win| win.pid == own && is_window(win))?;
    Some(
        !windows
            .iter()
            .any(|win| win.pid == neighbour && is_window(win)),
    )
}

fn windows_on_screen() -> Option<Vec<Win>> {
    let done = std::process::Command::new("/usr/bin/osascript")
        .args(["-l", "JavaScript", "-e", WINDOWS_SCRIPT])
        .output()
        .ok()?;
    done.status
        .success()
        .then(|| parse_windows(&String::from_utf8_lossy(&done.stdout)))
}

/// Schließt Master die App daneben selbst (roter Knopf, Cmd+Q), geht das HUD wieder ins Vollbild.
async fn watch_neighbour(app: AppHandle, run: u32) {
    let current = || {
        app.try_state::<Hud>().is_some_and(|hud| {
            hud.beside.load(Ordering::SeqCst) && hud.beside_run.load(Ordering::SeqCst) == run
        })
    };
    let own = std::process::id();
    let (mut found, mut searches, mut misses) = (None, 0, 0);
    // Zweimal hintereinander weg: ein Fenster im Umbau zählt nicht als geschlossen.
    while misses < 2 {
        tokio::time::sleep(WATCH_NEIGHBOUR).await;
        if !current() {
            return;
        }
        let Ok(Some(windows)) = tauri::async_runtime::spawn_blocking(windows_on_screen).await
        else {
            continue;
        };
        match found {
            None => {
                found = neighbour(&windows, own);
                searches += 1;
                if found.is_none() && searches > 6 {
                    return; // nichts danebenliegend erkannt: alles bleibt, wie es ist
                }
            }
            Some(pid) => match neighbour_gone(&windows, own, pid) {
                Some(true) => misses += 1,
                Some(false) => misses = 0,
                None => {}
            },
        }
    }
    if current() {
        set_beside(&app, false);
    }
}

fn set_overlay(app: &AppHandle, hud: &Hud, on: bool) {
    hud.beside.store(false, Ordering::SeqCst);
    hud.overlay.store(on, Ordering::SeqCst);
    hud.hits.lock().expect("hits").clear();
    let run = hud.overlay_run.fetch_add(1, Ordering::SeqCst) + 1;
    if let Some(window) = app.get_webview_window("main") {
        // Overlay: immer vorn, auf jedem Schreibtisch, Klicks gehen durch (außer auf Kugel und Rückfragen).
        // Not-Aus und Verlassen über Kürzel und Tray (der rote Knopf ist dort nicht klickbar).
        let _ = window.set_always_on_top(on);
        let _ = window.set_visible_on_all_workspaces(on);
        let _ = window.set_ignore_cursor_events(on);
        if on {
            let _ = window.unminimize();
            let _ = window.show();
        } else if window.is_visible().unwrap_or(false) {
            let _ = window.set_fullscreen(true);
        }
    }
    emit(app, "hud://overlay", on);
    if on {
        tauri::async_runtime::spawn(float(app.clone(), run));
    }
}

/// Legt das Overlay über den Arbeitsbereich und nimmt die Maus nur über Kugel und Rückfragen an.
async fn float(app: AppHandle, run: u32) {
    let (Some(window), Some(hud)) = (app.get_webview_window("main"), app.try_state::<Hud>()) else {
        return;
    };
    let current = || hud.overlay_run.load(Ordering::SeqCst) == run;
    if window.is_fullscreen().unwrap_or(false) {
        let _ = window.set_fullscreen(false);
        tokio::time::sleep(LEAVE_FULLSCREEN).await;
    }
    if !current() {
        return;
    }
    if let Ok(Some(monitor)) = window.current_monitor() {
        let area = monitor.work_area();
        let _ = window.set_position(area.position);
        let _ = window.set_size(area.size);
    }
    let mut catching = false;
    while current() {
        let rects = hud.hits.lock().expect("hits").clone();
        let found = (
            window.cursor_position(),
            window.inner_position(),
            window.scale_factor(),
        );
        let hit = matches!(found, (Ok(cursor), Ok(origin), Ok(scale))
            if over_any((cursor.x, cursor.y), (origin.x.into(), origin.y.into()), scale, &rects));
        if hit != catching {
            catching = hit;
            let _ = window.set_ignore_cursor_events(!hit);
        }
        tokio::time::sleep(FOLLOW_MOUSE).await;
    }
}

#[tauri::command]
fn overlay_hit(hud: State<'_, Hud>, rects: Vec<HitRect>) {
    *hud.hits.lock().expect("hits") = rects;
}

fn toggle_overlay(app: &AppHandle) {
    if let Some(hud) = app.try_state::<Hud>() {
        let on = !hud.overlay.load(Ordering::SeqCst);
        set_overlay(app, &hud, on);
    }
}

fn spawn_stop(app: &AppHandle) {
    let app = app.clone();
    tauri::async_runtime::spawn(async move {
        if let Some(hud) = app.try_state::<Hud>() {
            emergency_stop(&app, &hud).await;
        }
    });
}

/// Tray und Dock holen das ganze HUD: das Overlay endet dabei.
fn open_main(app: &AppHandle) {
    if let Some(hud) = app.try_state::<Hud>() {
        hud.beside.store(false, Ordering::SeqCst);
        if hud.overlay.load(Ordering::SeqCst) {
            set_overlay(app, &hud, false);
        }
    }
    show_main(app);
}

fn show_main(app: &AppHandle) {
    // macOS: eine mit Cmd+H ausgeblendete App zeigt ihr Fenster sonst nicht.
    #[cfg(target_os = "macos")]
    let _ = app.show();
    // Im Overlay zeigt die Kugel selbst, dass zugehört wird: kein Vollbild über alles.
    // Neben einer App bleibt es links: "Hey Jarvis" legt sich nicht über sie.
    let floating = app
        .try_state::<Hud>()
        .is_some_and(|hud| hud.overlay.load(Ordering::SeqCst) || hud.beside.load(Ordering::SeqCst));
    if let Some(window) = app.get_webview_window("main").filter(|_| !floating) {
        let _ = window.show();
        let _ = window.unminimize();
        let _ = window.set_fullscreen(true);
        let _ = window.set_focus();
    }
}

/// Mit `--leise` (Autostart am Mac) bleibt das Fenster zu, bis "Hey Jarvis" oder das Tray es holt.
fn starts_hidden(args: impl IntoIterator<Item = String>) -> bool {
    args.into_iter().any(|arg| arg == "--leise")
}

// ------------------------------------------------------------------------------- Kürzel, Tray
/// Anzeige eines Kürzels wie auf der Tastatur: "ctrl+alt+n" wird zu "Strg+Alt+N", auf dem Mac
/// zu "⌃⌥N".
pub fn key_label(key: &str, mac: bool) -> String {
    let parts = key.split('+').map(|part| match (part, mac) {
        ("ctrl", true) => "⌃".to_string(),
        ("alt", true) => "⌥".to_string(),
        ("shift", true) => "⇧".to_string(),
        ("ctrl", false) => "Strg".to_string(),
        ("alt", false) => "Alt".to_string(),
        ("shift", false) => "Umschalt".to_string(),
        _ => part.to_uppercase(),
    });
    parts.collect::<Vec<_>>().join(if mac { "" } else { "+" })
}

fn register_shortcuts(app: &AppHandle, hud: &Hud) {
    let mut problems = Vec::new();
    if let Err(problem) =
        local_base(&std::env::var("JARVIS_CORE_URL").unwrap_or_else(|_| DEFAULT_CORE_URL.into()))
    {
        problems.push(problem);
    }
    match stop_key_from(std::env::var("JARVIS_HUD_STOP_KEY").ok().as_deref()) {
        Ok(key) => match key.parse::<Shortcut>() {
            Ok(shortcut) if app.global_shortcut().register(shortcut).is_ok() => {
                *hud.stop_key.lock().expect("key") = Some(shortcut);
                *hud.stop_label.lock().expect("label") = key.clone();
            }
            _ => problems.push(format!(
                "Not-Aus-Kürzel {key} nicht verfügbar (von einem anderen Programm belegt?). Not-Aus über das Tray-Symbol oder den roten Knopf."
            )),
        },
        Err(problem) => problems.push(problem),
    }
    match OVERLAY_KEY.parse::<Shortcut>() {
        Ok(shortcut) if app.global_shortcut().register(shortcut).is_ok() => {
            *hud.overlay_key.lock().expect("key") = Some(shortcut);
        }
        _ => problems.push(format!(
            "Overlay-Kürzel {OVERLAY_KEY} nicht verfügbar. Overlay über das Tray-Symbol."
        )),
    }
    match SCREEN_KEY.parse::<Shortcut>() {
        Ok(shortcut) if app.global_shortcut().register(shortcut).is_ok() => {
            *hud.screen_key.lock().expect("key") = Some(shortcut);
        }
        _ => problems.push(format!(
            "Bildschirm-Kürzel {SCREEN_KEY} nicht verfügbar. Schalter über das Tray-Symbol."
        )),
    }
    if RECORDING {
        match RECORD_KEY.parse::<Shortcut>() {
            Ok(shortcut) if app.global_shortcut().register(shortcut).is_ok() => {
                *hud.record_key.lock().expect("key") = Some(shortcut);
            }
            _ => problems.push(format!(
                "Aufnahme-Kürzel {RECORD_KEY} nicht verfügbar. Vormachen über das Tray-Symbol."
            )),
        }
    }
    for problem in &problems {
        emit(app, "hud://notice", problem.clone());
    }
    *hud.problems.lock().expect("problems") = problems;
}

fn on_shortcut(app: &AppHandle, shortcut: &Shortcut, state: ShortcutState) {
    if state != ShortcutState::Pressed {
        return;
    }
    let Some(hud) = app.try_state::<Hud>() else {
        return;
    };
    let is_stop = hud.stop_key.lock().expect("key").as_ref() == Some(shortcut);
    let is_overlay = hud.overlay_key.lock().expect("key").as_ref() == Some(shortcut);
    let is_screen = hud.screen_key.lock().expect("key").as_ref() == Some(shortcut);
    let is_record = hud.record_key.lock().expect("key").as_ref() == Some(shortcut);
    if is_stop {
        spawn_stop(app);
    } else if is_overlay {
        toggle_overlay(app);
    } else if is_screen {
        toggle_screen(app);
    } else if is_record {
        toggle_recording(app);
    }
}

fn build_tray(app: &AppHandle) -> tauri::Result<()> {
    let autostart = app.autolaunch().is_enabled().unwrap_or(false);
    let show = MenuItem::with_id(app, "show", "HUD zeigen", true, None::<&str>)?;
    let mac = cfg!(target_os = "macos");
    let overlay = MenuItem::with_id(
        app,
        "overlay",
        format!("Overlay an/aus ({})", key_label(OVERLAY_KEY, mac)),
        true,
        None::<&str>,
    )?;
    let screen = MenuItem::with_id(
        app,
        "screen",
        format!("Bildschirm lesen an/aus ({})", key_label(SCREEN_KEY, mac)),
        true,
        None::<&str>,
    )?;
    let record = MenuItem::with_id(
        app,
        "record",
        "Vormachen: Aufnahme an/aus (Strg+Alt+R)",
        true,
        None::<&str>,
    )?;
    let stop_label = match app
        .try_state::<Hud>()
        .and_then(|hud| hud.stop_label.lock().ok().map(|l| l.clone()))
    {
        Some(label) => format!("NOT-AUS ({})", key_label(&label, mac)),
        None => "NOT-AUS".to_string(),
    };
    let stop = MenuItem::with_id(app, "stop", stop_label, true, None::<&str>)?;
    // Im Entwicklungsmodus (`tauri dev`) nicht: Windows startete sonst die Debug-Exe ohne Vite.
    let installed = !cfg!(debug_assertions);
    let start = CheckMenuItem::with_id(
        app,
        "autostart",
        match (mac, installed) {
            (false, true) => "Mit Windows starten",
            (false, false) => "Mit Windows starten (nur installierte App)",
            (true, true) => "Beim Anmelden starten",
            (true, false) => "Beim Anmelden starten (nur installierte App)",
        },
        installed,
        autostart,
        None::<&str>,
    )?;
    let quit = MenuItem::with_id(app, "quit", "Beenden", true, None::<&str>)?;
    let separator = PredefinedMenuItem::separator(app)?;
    let menu = Menu::with_items(app, &[&show, &overlay])?;
    menu.append_items(&[&screen])?;
    if RECORDING {
        menu.append_items(&[&record])?;
    }
    menu.append_items(&[&stop, &separator, &start, &quit])?;
    let mut tray = TrayIconBuilder::with_id("jarvis")
        .tooltip("JARVIS HUD")
        .menu(&menu);
    if let Some(icon) = app.default_window_icon() {
        tray = tray.icon(icon.clone());
    }
    let toggle = start.clone();
    tray.on_menu_event(move |app, event| match event.id.as_ref() {
        "show" => open_main(app),
        "overlay" => toggle_overlay(app),
        "screen" => toggle_screen(app),
        "record" => toggle_recording(app),
        "stop" => spawn_stop(app),
        "autostart" => {
            let manager = app.autolaunch();
            let enabled = manager.is_enabled().unwrap_or(false);
            let _ = if enabled {
                manager.disable()
            } else {
                manager.enable()
            };
            let _ = toggle.set_checked(manager.is_enabled().unwrap_or(false));
        }
        "quit" => app.exit(0),
        _ => {}
    })
    .build(app)?;
    Ok(())
}

// ---------------------------------------------------------------------------------- Start
#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    let raw = std::env::var("JARVIS_CORE_URL").unwrap_or_else(|_| DEFAULT_CORE_URL.into());
    // Eine nicht lokale Adresse beendet die App nicht still (im fertigen Bau gibt es keine
    // Konsole): sie startet, verbindet sich nicht und zeigt den Grund.
    let base = local_base(&raw);
    tauri::Builder::default()
        .plugin(
            tauri_plugin_global_shortcut::Builder::new()
                .with_handler(|app, shortcut, event| on_shortcut(app, shortcut, event.state()))
                .build(),
        )
        // Autostart standardmäßig AUS; nur der Tray-Schalter ändert es.
        .plugin(tauri_plugin_autostart::init(
            MacosLauncher::LaunchAgent,
            None,
        ))
        .manage(Hud {
            // Am Mac mit dem Eintrag `hud_pc` der PC im Tailnet (ADR-055), sonst wie bisher.
            core: Arc::new(Core::new(base, choose(read_keychain))),
            events: Mutex::new(None),
            stop_label: Mutex::new(String::new()),
            chats: Mutex::new(HashMap::new()),
            overlay: AtomicBool::new(false),
            overlay_run: AtomicU32::new(0),
            hits: Mutex::new(Vec::new()),
            stop_key: Mutex::new(None),
            overlay_key: Mutex::new(None),
            screen_key: Mutex::new(None),
            screen: Arc::new(AtomicBool::new(false)),
            beside: AtomicBool::new(false),
            beside_run: AtomicU32::new(0),
            record_key: Mutex::new(None),
            recording: Arc::new(AtomicBool::new(false)),
            problems: Mutex::new(Vec::new()),
            listening: AtomicBool::new(false),
        })
        .setup(|app| {
            let handle = app.handle().clone();
            let hud = app.state::<Hud>();
            register_shortcuts(&handle, &hud);
            build_tray(&handle)?;
            if !starts_hidden(std::env::args()) {
                show_main(&handle);
            }
            Ok(())
        })
        // X versteckt das Fenster nur: Tray, Not-Aus-Kürzel und Overlay bleiben aktiv.
        .on_window_event(|window, event| {
            if let WindowEvent::CloseRequested { api, .. } = event {
                api.prevent_close();
                // macOS: ein verstecktes Vollbild-Fenster ließe einen schwarzen Schreibtisch zurück
                let _ = window.set_fullscreen(false);
                let _ = window.hide();
            }
        })
        .invoke_handler(tauri::generate_handler![
            events_start,
            chat_start,
            chat_cancel,
            confirm,
            stop,
            shortcut_problems,
            overlay_state,
            overlay_hit,
            tiles,
            start_song,
            take_gesture,
            intro_report
        ])
        .build(tauri::generate_context!())
        .expect("JARVIS HUD konnte nicht starten")
        .run(|_app, _event| {
            // macOS: Klick auf das Dock-Symbol holt das versteckte Fenster zurück.
            #[cfg(target_os = "macos")]
            if let tauri::RunEvent::Reopen { .. } = _event {
                open_main(_app);
                let listening = _app
                    .try_state::<Hud>()
                    .is_some_and(|hud| hud.listening.load(Ordering::SeqCst));
                if let Some(age) = listening.then(fresh_gesture).flatten() {
                    emit(_app, "hud://geste", age);
                }
            }
        });
}

#[cfg(test)]
mod tests {
    use super::*;

    fn win(pid: u32, x: f64, width: f64) -> Win {
        Win {
            pid,
            x,
            y: 25.0,
            width,
            height: 800.0,
        }
    }

    #[test]
    fn window_list_is_read_line_by_line() {
        let parsed = parse_windows("7 0 25 720 875;9 720 -3.5 800 600;kaputt;8 1 2 3;");
        assert_eq!(parsed.len(), 2);
        assert_eq!(
            parsed[0],
            Win {
                pid: 7,
                x: 0.0,
                y: 25.0,
                width: 720.0,
                height: 875.0
            }
        );
        assert_eq!(parsed[1].y, -3.5);
    }

    #[test]
    fn the_neighbour_is_the_front_window_right_of_the_hud() {
        // vorne zuerst: eine schmale Leiste, ein Fenster links, Spotify (breiter als die Hälfte)
        let windows = [
            Win {
                pid: 3,
                x: 900.0,
                y: 0.0,
                width: 500.0,
                height: 30.0,
            },
            win(4, 100.0, 400.0),
            win(1, 0.0, 720.0),
            win(5, 720.0, 800.0),
            win(6, 800.0, 600.0),
        ];
        assert_eq!(neighbour(&windows, 1), Some(5));
        assert_eq!(neighbour(&windows[..3], 1), None);
        assert_eq!(neighbour(&windows[3..], 1), None); // ohne das HUD keine Aussage
    }

    #[test]
    fn a_closed_neighbour_is_noticed_only_while_the_hud_is_visible() {
        let both = [win(5, 720.0, 720.0), win(1, 0.0, 720.0)];
        assert_eq!(neighbour_gone(&both, 1, 5), Some(false));
        assert_eq!(neighbour_gone(&both[1..], 1, 5), Some(true)); // roter Knopf oder Cmd+Q
        assert_eq!(neighbour_gone(&both[..1], 1, 5), None); // anderer Schreibtisch
    }

    #[cfg(target_os = "macos")]
    #[test]
    fn the_window_list_script_runs_on_this_mac() {
        assert!(windows_on_screen().is_some());
    }

    #[test]
    fn only_the_floating_ball_takes_the_mouse() {
        let ball = HitRect {
            x: 100.0,
            y: 200.0,
            width: 260.0,
            height: 260.0,
        };
        // Retina: ein CSS-Pixel sind zwei Bildschirmpixel, das Fenster beginnt unter der Menüleiste.
        let over_ball = |x, y| over((x, y), (0.0, 66.0), 2.0, ball);
        assert!(over_ball(200.0, 466.0));
        assert!(over_ball(719.0, 985.0));
        assert!(!over_ball(199.0, 466.0));
        assert!(!over_ball(720.0, 466.0));
        assert!(!over_ball(200.0, 465.0));
        assert!(!over_ball(200.0, 986.0));
    }

    #[test]
    fn an_open_question_takes_the_mouse_too() {
        let rects: Vec<HitRect> = serde_json::from_value(serde_json::json!([
            { "x": 100.0, "y": 200.0, "width": 260.0, "height": 260.0 },
            { "x": 500.0, "y": 0.0, "width": 400.0, "height": 150.0 }
        ]))
        .expect("so schickt es die Oberfläche");
        let hit = |x, y| over_any((x, y), (0.0, 0.0), 1.0, &rects);
        assert!(hit(150.0, 250.0) && hit(600.0, 100.0));
        assert!(!hit(450.0, 100.0));
        assert!(!over_any((150.0, 250.0), (0.0, 0.0), 1.0, &[]));
    }

    #[test]
    fn only_the_quiet_flag_hides_the_window() {
        assert!(starts_hidden(["hud".into(), "--leise".into()]));
        assert!(!starts_hidden(["hud".into()]));
    }

    #[test]
    fn the_gesture_mark_counts_once_and_only_while_fresh() {
        let path = std::env::temp_dir().join(format!("jarvis-geste-{}", std::process::id()));
        let now = std::time::SystemTime::now();
        assert_eq!(take_marker(&path, now), None);
        std::fs::write(&path, b"").unwrap();
        // Ein spät gestartetes HUD erfährt, wie lange die Geste her ist
        let later = std::fs::metadata(&path).unwrap().modified().unwrap() + Duration::from_secs(3);
        assert_eq!(take_marker(&path, later), Some(3000));
        assert_eq!(take_marker(&path, later), None);
        std::fs::write(&path, b"").unwrap();
        assert_eq!(take_marker(&path, now + Duration::from_secs(120)), None);
        assert!(!path.exists()); // auch eine alte bleibt nicht liegen
    }

    #[test]
    fn the_report_is_one_line_of_numbers_and_fixed_words() {
        let report = IntroReport {
            seite: "mac".into(),
            fassung: "allein".into(),
            grund: "gespielt\nX=1".into(),
            versatz_ms: 1234.4,
            dauer_ms: 10_000.0,
            verdeckt_ms: 0.0,
            fps: 59.94,
            fps_min: 48.0,
            stufe: 1,
            fehler: "Shader: \"x\"\nzwei".into(),
        };
        let line = report_line(&report, Duration::from_secs(86_400 + 3_670));
        assert_eq!(
            line,
            "start=90060.0 utc=01:01:00 seite=mac fassung=allein grund=gespielt versatz_ms=1234 \
             dauer_ms=10000 verdeckt_ms=0 fps=59.9 fps_min=48.0 stufe=1 fehler=\"Shader:  x  zwei\"\n"
        );
    }

    #[test]
    fn only_listening_state_wakes_window() {
        let event = |name: &str, state: &str| ServerEvent {
            event: name.to_string(),
            data: serde_json::json!({ "state": state })
                .as_object()
                .unwrap()
                .clone(),
        };
        assert!(wakes_window(&event("state", "HÖRT ZU")));
        assert!(!wakes_window(&event("state", "WARTET")));
        assert!(!wakes_window(&event("mic", "HÖRT ZU")));
        assert!(wakes_window(&event("show", "")));
        assert!(hides_window(&event("hide", "")));
        assert!(!hides_window(&event("state", "SCHLAF")));
    }

    #[test]
    fn an_app_opened_by_an_action_at_the_mac_makes_room() {
        let event = |name: &str, data: serde_json::Value| ServerEvent {
            event: name.to_string(),
            data: data.as_object().cloned().unwrap_or_default(),
        };
        let opened = event("mac_window", serde_json::json!({"on": true}));
        assert_eq!(mac_window_of(&opened), Some(true));
        // eine App am PC (app_window) verschiebt das HUD am Mac nie
        let at_pc = event("app_window", serde_json::json!({"on": true}));
        assert_eq!(mac_window_of(&at_pc), None);
    }

    #[test]
    fn screen_switch_is_read_from_events_and_snapshot() {
        let event = |name: &str, data: serde_json::Value| ServerEvent {
            event: name.to_string(),
            data: data.as_object().cloned().unwrap_or_default(),
        };
        let on = event("screen_switch", serde_json::json!({"on": true}));
        assert_eq!(screen_switch_of(&on), Some(true));
        let snapshot = event(
            "snapshot",
            serde_json::json!({"screen_switch": {"on": false}}),
        );
        assert_eq!(screen_switch_of(&snapshot), Some(false));
        let other = event("screen_read", serde_json::json!({"on": true}));
        assert_eq!(screen_switch_of(&other), None);
        // Platz machen: nur am Mac, mit einem Bildschirm und ohne Overlay
        assert!(makes_room(true, 1, false));
        assert!(!makes_room(false, 1, false) && !makes_room(true, 2, false));
        assert!(!makes_room(true, 1, true));
        // Am PC tritt das HUD nach dem Öffnen zurück, damit die App vorne bleibt
        assert!(steps_back(false, false));
        assert!(!steps_back(true, false) && !steps_back(false, true));
        assert!(stop_key_from(Some("ctrl+alt+b")).is_err());
        assert!(stop_key_from(Some("ctrl+alt+r")).is_err());
        let recording = event("snapshot", serde_json::json!({"recording": {"on": true}}));
        assert_eq!(flag_of(&recording, "recording"), Some(true));
        assert_eq!(flag_of(&recording, "screen_switch"), None);
    }

    #[test]
    fn recording_notice_names_the_flow_but_needs_success() {
        let saved = serde_json::json!({"letzte": {"ok": true, "name": "Brief", "schritte": 4}});
        assert!(recording_done(&saved).contains("\"Brief\" gespeichert (4 Schritte)"));
        let empty = serde_json::json!({"letzte": {"ok": false}});
        assert!(recording_done(&empty).contains("nichts aufgenommen"));
        assert!(recording_done(&serde_json::json!({})).contains("nichts aufgenommen"));
    }

    #[test]
    fn key_labels_match_the_keyboard() {
        assert_eq!(key_label("ctrl+alt+n", false), "Strg+Alt+N");
        assert_eq!(key_label("ctrl+alt+n", true), "⌃⌥N");
        assert_eq!(key_label("ctrl+alt+shift+q", true), "⌃⌥⇧Q");
    }

    #[test]
    fn stop_key_defaults_and_rejects_collisions() {
        assert_eq!(stop_key_from(None).unwrap(), "ctrl+alt+n");
        assert_eq!(stop_key_from(Some("Ctrl + Alt + P")).unwrap(), "ctrl+alt+p");
        assert!(stop_key_from(Some("ctrl+alt+x")).is_err()); // Sprachclient "unterbrechen"
        assert!(stop_key_from(Some("ctrl+alt+o")).is_err()); // Overlay
        assert!(stop_key_from(Some("shift+q")).is_err()); // ohne Strg/Alt: tippt man versehentlich
        assert!(stop_key_from(Some("ctrl+c")).is_err()); // gekaperte Systemkürzel
        assert!(stop_key_from(Some("alt+f4")).is_err());
        assert!(stop_key_from(Some("ctrl+alt+")).is_err());
    }

    #[test]
    fn stop_key_rejects_altgr_characters_on_german_keyboards() {
        for key in [
            "ctrl+alt+q",
            "ctrl+alt+e",
            "ctrl+alt+m",
            "ctrl+alt+7",
            "ctrl+alt+0",
        ] {
            assert!(
                stop_key_from(Some(key)).is_err(),
                "{key} ist ein AltGr-Zeichen"
            );
        }
        assert!(stop_key_from(Some("ctrl+alt+shift+q")).is_ok()); // AltGr+Shift+Q tippt nichts
    }
}
