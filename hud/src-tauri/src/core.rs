//! Zugang zum JARVIS-Core. Ohne Eintrag nur dieser Rechner (ADR-003): die Adresse muss auf
//! 127.0.0.1, localhost oder ::1 zeigen, und es geht kein Token mit. Am Mac mit dem
//! Schlüsselbund-Eintrag `hud_pc` stattdessen der PC im Tailnet mit Geräte-Token (ADR-055,
//! `ziel.rs`). Die Webview spricht nie selbst mit dem Core (ADR-024), deshalb gibt es keinen
//! Browser-Origin und der CSRF-Schutz des Core bleibt unverändert.
//! Reisemodus (ADR-057): Fehlt der PC und läuft hier ein Reise-Core, zeigt das HUD diesen.

use std::sync::atomic::{AtomicBool, Ordering};
use std::time::Duration;

use futures_util::StreamExt;

use crate::sse::{ServerEvent, SseParser};
use crate::ziel::{routed_over_tailnet, Pc, Target};

pub const DEFAULT_CORE_URL: &str = "http://127.0.0.1:8765";
const LOCAL_HOSTS: [&str; 3] = ["127.0.0.1", "localhost", "[::1]"];

/// Prüft die Core-Adresse: nur `http://<lokal>:<port>` ohne Pfad.
pub fn local_base(raw: &str) -> Result<String, String> {
    let rest = raw
        .trim()
        .trim_end_matches('/')
        .strip_prefix("http://")
        .ok_or_else(|| format!("Core-Adresse muss mit http:// beginnen: {raw}"))?;
    if rest.contains('/') || rest.contains('@') || rest.contains('?') || rest.contains('#') {
        return Err(format!(
            "Core-Adresse ohne Pfad und ohne Zugangsdaten angeben: {raw}"
        ));
    }
    let (host, port) = match rest.rfind(':') {
        Some(index) if !rest.ends_with(']') => (&rest[..index], Some(&rest[index + 1..])),
        _ => (rest, None),
    };
    if !LOCAL_HOSTS.contains(&host) {
        return Err(format!(
            "Das HUD spricht nur mit diesem Rechner, nicht mit {host}."
        ));
    }
    if let Some(port) = port {
        port.parse::<u16>()
            .map_err(|_| format!("Ungültiger Port: {port}"))?;
    }
    Ok(format!("http://{rest}"))
}

async fn sent(request: Result<reqwest::RequestBuilder, String>, timeout: Duration) -> bool {
    let Ok(request) = request else {
        return false;
    };
    matches!(request.timeout(timeout).send().await, Ok(response) if response.status().is_success())
}

/// Sammelt Bytes und gibt nur vollständige UTF-8-Zeichen weiter (Stücke enden mitten im Zeichen).
#[derive(Default)]
pub struct Utf8Buffer {
    pending: Vec<u8>,
}

impl Utf8Buffer {
    pub fn push(&mut self, bytes: &[u8]) -> String {
        self.pending.extend_from_slice(bytes);
        let mut out = String::new();
        loop {
            match std::str::from_utf8(&self.pending) {
                Ok(text) => {
                    out.push_str(text);
                    self.pending.clear();
                    return out;
                }
                Err(error) => {
                    let valid = error.valid_up_to();
                    out.push_str(&String::from_utf8_lossy(&self.pending[..valid]));
                    match error.error_len() {
                        None => {
                            self.pending.drain(..valid); // der Rest des Zeichens kommt noch
                            return out;
                        }
                        Some(len) => {
                            out.push('\u{fffd}'); // kaputtes Byte ersetzen und weiterlesen
                            self.pending.drain(..valid + len);
                        }
                    }
                }
            }
        }
    }
}

pub fn problem_of(status: u16, pc: bool) -> String {
    match status {
        401 if pc => "Der PC lehnt das Geräte-Token ab.".into(),
        403 if pc => "Der PC erlaubt das von diesem Gerät aus nicht.".into(),
        401 => "Der Core verlangt ein Zugangstoken; das HUD kann noch keins senden (localhost ohne Token nutzen).".into(),
        403 => "Der Core lehnt die Anfrage ab.".into(),
        _ => format!("Der Core antwortet mit Status {status}."),
    }
}

/// Höchstens so lange Funkstille im Strom: der Core schickt alle 15 s ein Lebenszeichen. Hängt
/// er bei offener Verbindung, merkt das HUD es so nach spätestens 45 s.
const READ_TIMEOUT: Duration = Duration::from_secs(45);

pub const NO_TAILSCALE: &str = "Tailscale ist nicht verbunden.";
const PROBE: Duration = Duration::from_secs(2);
/// So oft fragt das HUD im Reisemodus, ob der PC wieder da ist.
const LOOK_FOR_PC: Duration = Duration::from_secs(10);

pub struct Core {
    /// Core auf diesem Rechner. Err: die eingestellte Adresse war nicht lokal; dann geht keine
    /// Anfrage hinaus, und das HUD zeigt den Grund (statt still zu verschwinden).
    local: Result<String, String>,
    target: Target,
    http: reqwest::Client,
    /// Reisemodus: Anfragen gehen an den Core hier, bis der PC wieder antwortet.
    away: AtomicBool,
}

impl Core {
    pub fn new(local: Result<String, String>, target: Target) -> Self {
        let http = reqwest::Client::builder()
            .no_proxy() // localhost und Tailnet nie über einen Proxy
            .redirect(reqwest::redirect::Policy::none()) // nie auf einen anderen Host umleiten lassen
            .connect_timeout(Duration::from_secs(3))
            .read_timeout(READ_TIMEOUT)
            .build()
            .expect("HTTP-Client");
        Self {
            local,
            target,
            http,
            away: AtomicBool::new(false),
        }
    }

    /// Ist der PC eingetragen (auch wenn der Eintrag nicht benutzbar ist)?
    pub fn wants_pc(&self) -> bool {
        !matches!(self.target, Target::Local)
    }

    fn local_request(
        &self,
        method: reqwest::Method,
        path: &str,
    ) -> Result<reqwest::RequestBuilder, String> {
        let base = self.local.as_ref().map_err(Clone::clone)?;
        Ok(self.http.request(method, format!("{base}{path}")))
    }

    /// Anfrage an den PC, nur über Tailscale und mit dem Token als verdeckte Kopfzeile.
    fn pc_request(
        &self,
        pc: &Pc,
        method: reqwest::Method,
        path: &str,
    ) -> Result<reqwest::RequestBuilder, String> {
        if !routed_over_tailnet(pc.address) {
            return Err(NO_TAILSCALE.into());
        }
        let mut bearer = reqwest::header::HeaderValue::from_str(&format!("Bearer {}", pc.token))
            .map_err(|_| "Das Geräte-Token ist unbrauchbar.".to_string())?;
        bearer.set_sensitive(true);
        Ok(self
            .http
            .request(method, format!("{}{path}", pc.base))
            .header(reqwest::header::AUTHORIZATION, bearer))
    }

    /// Antwortet der PC (über Tailscale)? Jede Antwort zählt, auch eine Ablehnung.
    pub async fn pc_there(&self) -> bool {
        let Target::Pc(pc) = &self.target else {
            return false;
        };
        match self.pc_request(pc, reqwest::Method::GET, "/health") {
            Ok(request) => request.timeout(PROBE).send().await.is_ok(),
            Err(_) => false,
        }
    }

    /// Meldet sich der Core hier als Reise-Core? Nur dann darf er den PC vertreten: er nutzt nie
    /// ein Cloud-Modell.
    async fn travel_core_there(&self) -> bool {
        let Ok(request) = self.local_request(reqwest::Method::GET, "/health") else {
            return false;
        };
        let Ok(response) = request.timeout(PROBE).send().await else {
            return false;
        };
        let body: serde_json::Value = response.json().await.unwrap_or_default();
        body["reise"] == "1"
    }

    /// Legt vor jedem Verbinden fest, welcher Core gezeigt wird: "lokal", "pc" oder "reise".
    pub async fn choose_side(&self) -> &'static str {
        if !self.wants_pc() {
            return "lokal";
        }
        let away = matches!(self.target, Target::Pc(_))
            && !self.pc_there().await
            && self.travel_core_there().await;
        self.away.store(away, Ordering::SeqCst);
        if away {
            "reise"
        } else {
            "pc"
        }
    }

    /// Kommt zurück, sobald der PC wieder antwortet.
    pub async fn pc_returns(&self) {
        loop {
            tokio::time::sleep(LOOK_FOR_PC).await;
            if self.pc_there().await {
                return;
            }
        }
    }

    fn request(
        &self,
        method: reqwest::Method,
        path: &str,
    ) -> Result<reqwest::RequestBuilder, String> {
        match &self.target {
            Target::Local => self.local_request(method, path),
            Target::Pc(_) if self.away.load(Ordering::SeqCst) => self.local_request(method, path),
            Target::Pc(pc) => self.pc_request(pc, method, path),
            Target::Broken(problem) => Err(problem.clone()),
        }
    }

    /// Not-Aus. Ist ein PC eingetragen, gilt er dem PC und dem Core auf diesem Rechner (ohne
    /// Token); gemeldet wird das Ergebnis des angezeigten.
    pub async fn stop(&self, timeout: Duration) -> bool {
        let post = reqwest::Method::POST;
        let pc = match &self.target {
            Target::Pc(pc) => pc,
            Target::Local => return sent(self.request(post, "/v1/stop"), timeout).await,
            // Unbrauchbarer Eintrag: den Core hier trotzdem anhalten, aber keinen Erfolg melden,
            // denn der PC wurde nicht erreicht.
            Target::Broken(_) => {
                sent(self.local_request(post, "/v1/stop"), timeout).await;
                return false;
            }
        };
        let (there, here) = futures_util::future::join(
            sent(self.pc_request(pc, post.clone(), "/v1/stop"), timeout),
            sent(self.local_request(post, "/v1/stop"), timeout),
        )
        .await;
        if self.away.load(Ordering::SeqCst) {
            here
        } else {
            there
        }
    }

    /// Bildschirm-Schalter (M4.8). true, wenn der Core ihn gesetzt hat.
    pub async fn screen(&self, on: bool) -> bool {
        let Ok(request) = self.request(reqwest::Method::POST, "/v1/screen") else {
            return false;
        };
        let request = request
            .json(&serde_json::json!({ "on": on }))
            .timeout(Duration::from_secs(5));
        matches!(request.send().await, Ok(response) if response.status().is_success())
    }

    /// Vormachen-Aufnahme (M4.14) an oder aus. Antwort des Core oder seine Begründung.
    pub async fn recording(&self, on: bool) -> Result<serde_json::Value, String> {
        let request = self
            .request(reqwest::Method::POST, "/v1/recording")?
            .json(&serde_json::json!({ "on": on }))
            .timeout(Duration::from_secs(10));
        let response = request
            .send()
            .await
            .map_err(|_| "der Core hat nicht geantwortet.".to_string())?;
        let ok = response.status().is_success();
        let body: serde_json::Value = response.json().await.unwrap_or_default();
        if ok {
            Ok(body)
        } else {
            Err(body["detail"]
                .as_str()
                .unwrap_or("der Core hat abgelehnt.")
                .to_string())
        }
    }

    pub async fn confirm(&self, id: &str, approve: bool) -> bool {
        let id: String = id
            .chars()
            .filter(|c| c.is_ascii_alphanumeric() || *c == '-' || *c == '_')
            .collect();
        let Ok(request) = self.request(reqwest::Method::POST, &format!("/v1/confirm/{id}")) else {
            return false;
        };
        let request = request
            .json(&serde_json::json!({ "approve": approve }))
            .timeout(Duration::from_secs(5));
        matches!(request.send().await, Ok(response) if response.status().is_success())
    }

    /// Öffnet einen SSE-Strom und reicht jedes Ereignis weiter. Err mit Grund, wenn der Core
    /// nicht annimmt; Ok, wenn der Strom endet.
    pub async fn stream(
        &self,
        request: Result<reqwest::RequestBuilder, String>,
        mut on_event: impl FnMut(ServerEvent),
        mut on_open: impl FnMut(),
    ) -> Result<(), String> {
        let response = request?
            .send()
            .await
            .map_err(|_| "Der Core ist nicht erreichbar.".to_string())?;
        if !response.status().is_success() {
            return Err(problem_of(response.status().as_u16(), self.wants_pc()));
        }
        on_open();
        let mut parser = SseParser::default();
        let mut text = Utf8Buffer::default();
        let mut body = response.bytes_stream();
        while let Some(chunk) = body.next().await {
            let chunk = chunk.map_err(|_| "Die Verbindung zum Core ist abgerissen.".to_string())?;
            for event in parser.feed(&text.push(&chunk)) {
                on_event(event);
            }
        }
        Ok(())
    }

    /// Live-Kacheln (M3.6): GET /v1/tiles als JSON.
    pub async fn tiles(&self) -> Result<serde_json::Value, String> {
        let request = self.request(reqwest::Method::GET, "/v1/tiles")?;
        let response = request
            .timeout(Duration::from_secs(30))
            .send()
            .await
            .map_err(|_| "Der Core ist nicht erreichbar.".to_string())?;
        if !response.status().is_success() {
            return Err(problem_of(response.status().as_u16(), self.wants_pc()));
        }
        response
            .json()
            .await
            .map_err(|_| "Die Kacheln waren unlesbar.".to_string())
    }

    /// Das feste Startlied (ADR-026): POST ohne Inhalt. Lehnt der Core ab oder kennt er die
    /// Route nicht, ist das "aus" (dann fragt das HUD wie bisher über den Chat).
    pub async fn start_song(&self) -> Result<serde_json::Value, String> {
        let request = self.request(reqwest::Method::POST, "/v1/startmusik")?;
        let response = request
            .timeout(Duration::from_secs(60))
            .send()
            .await
            .map_err(|_| "Der Core ist nicht erreichbar.".to_string())?;
        match response.status().as_u16() {
            401 | 403 | 404 => Ok(serde_json::json!({ "status": "aus" })),
            200 => response
                .json()
                .await
                .map_err(|_| "Die Antwort war unlesbar.".to_string()),
            status => Err(format!("Der Core antwortet mit Status {status}.")),
        }
    }

    pub fn events_request(&self) -> Result<reqwest::RequestBuilder, String> {
        self.request(reqwest::Method::GET, "/v1/events")
    }

    pub fn chat_request(
        &self,
        message: &str,
        session_id: Option<&str>,
    ) -> Result<reqwest::RequestBuilder, String> {
        let mut body = serde_json::json!({ "message": message });
        if let Some(id) = session_id {
            body["session_id"] = serde_json::Value::from(id);
        }
        Ok(self.request(reqwest::Method::POST, "/v1/chat")?.json(&body))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn accepts_only_local_addresses() {
        assert_eq!(
            local_base("http://127.0.0.1:8765/").unwrap(),
            "http://127.0.0.1:8765"
        );
        assert_eq!(
            local_base("http://localhost:9000").unwrap(),
            "http://localhost:9000"
        );
        assert_eq!(
            local_base("http://[::1]:8765").unwrap(),
            "http://[::1]:8765"
        );
        for bad in [
            "https://127.0.0.1:8765",
            "http://192.168.1.5:8765",
            "http://example.com",
            "http://127.0.0.1.evil.com:80",
            "http://user@127.0.0.1:8765",
            "http://127.0.0.1:8765/v1",
            "http://127.0.0.1:99999",
            "127.0.0.1:8765",
        ] {
            assert!(
                local_base(bad).is_err(),
                "{bad} hätte abgelehnt werden müssen"
            );
        }
    }

    fn pc_core(address: &str) -> Core {
        let address: std::net::SocketAddr = address.parse().unwrap();
        Core::new(
            Ok(DEFAULT_CORE_URL.into()),
            Target::Pc(Pc {
                base: format!("http://{address}"),
                address,
                token: "abc.geheim".into(),
            }),
        )
    }

    /// Ohne Weg über Tailscale entsteht gar keine Anfrage, also auch keine mit Token.
    #[test]
    fn no_request_to_the_pc_without_the_tailnet_route() {
        let core = pc_core("127.0.0.1:8765");
        assert_eq!(core.events_request().unwrap_err(), NO_TAILSCALE);
    }

    #[test]
    fn a_broken_entry_sends_nothing_at_all() {
        let core = Core::new(Ok(DEFAULT_CORE_URL.into()), Target::Broken("kaputt".into()));
        assert_eq!(core.events_request().unwrap_err(), "kaputt");
        assert!(core.chat_request("Hallo", None).is_err());
    }

    #[test]
    fn the_local_core_gets_no_token() {
        let core = Core::new(Ok(DEFAULT_CORE_URL.into()), Target::Local);
        let request = core.events_request().unwrap().build().unwrap();
        assert!(request
            .headers()
            .get(reqwest::header::AUTHORIZATION)
            .is_none());
    }

    /// Ein eigener Core als Attrappe: beantwortet jede Anfrage mit `body`.
    fn health_server(body: &'static str) -> String {
        use std::io::{Read, Write};
        let listener = std::net::TcpListener::bind("127.0.0.1:0").unwrap();
        let address = listener.local_addr().unwrap();
        std::thread::spawn(move || {
            for stream in listener.incoming() {
                let Ok(mut stream) = stream else { break };
                let _ = stream.read(&mut [0u8; 2048]);
                let head = "HTTP/1.1 200 OK\r\ncontent-type: application/json\r\nconnection: close";
                let _ = write!(
                    stream,
                    "{head}\r\ncontent-length: {}\r\n\r\n{body}",
                    body.len()
                );
            }
        });
        format!("http://{address}")
    }

    fn away_from_pc(local: String) -> Core {
        let address: std::net::SocketAddr = "127.0.0.1:1".parse().unwrap(); // kein Tailnet-Weg
        Core::new(
            Ok(local),
            Target::Pc(Pc {
                base: format!("http://{address}"),
                address,
                token: "abc.geheim".into(),
            }),
        )
    }

    #[test]
    fn without_the_pc_only_a_travel_core_takes_over_and_gets_no_token() {
        let core = away_from_pc(health_server(r#"{"status":"ok","reise":"1"}"#));
        assert_eq!(tauri::async_runtime::block_on(core.choose_side()), "reise");
        let request = core.events_request().unwrap().build().unwrap();
        assert_eq!(request.url().host_str(), Some("127.0.0.1"));
        assert!(request
            .headers()
            .get(reqwest::header::AUTHORIZATION)
            .is_none());

        let core = away_from_pc(health_server(r#"{"status":"ok"}"#));
        assert_eq!(tauri::async_runtime::block_on(core.choose_side()), "pc");
        assert_eq!(core.events_request().unwrap_err(), NO_TAILSCALE);
    }

    #[test]
    fn a_local_or_broken_target_never_switches() {
        let local = health_server(r#"{"status":"ok","reise":"1"}"#);
        let core = Core::new(Ok(local.clone()), Target::Local);
        assert_eq!(tauri::async_runtime::block_on(core.choose_side()), "lokal");
        let core = Core::new(Ok(local), Target::Broken("kaputt".into()));
        assert_eq!(tauri::async_runtime::block_on(core.choose_side()), "pc");
        assert_eq!(core.events_request().unwrap_err(), "kaputt");
    }

    /// Ein unbrauchbarer Eintrag sperrt Anzeige und Chat, aber nie den Not-Aus auf diesem Rechner.
    #[test]
    fn a_broken_entry_still_stops_the_core_on_this_computer() {
        use std::io::{Read, Write};
        let listener = std::net::TcpListener::bind("127.0.0.1:0").unwrap();
        let local = format!("http://{}", listener.local_addr().unwrap());
        let (seen, requests) = std::sync::mpsc::channel();
        std::thread::spawn(move || {
            for stream in listener.incoming() {
                let Ok(mut stream) = stream else { break };
                let mut buffer = [0u8; 2048];
                let read = stream.read(&mut buffer).unwrap_or(0);
                let _ = seen.send(String::from_utf8_lossy(&buffer[..read]).to_lowercase());
                let _ = write!(stream, "HTTP/1.1 200 OK\r\ncontent-length: 0\r\n\r\n");
            }
        });
        let core = Core::new(Ok(local), Target::Broken("kaputt".into()));
        let done = tauri::async_runtime::block_on(core.stop(Duration::from_secs(2)));
        assert!(!done, "der PC wurde nicht erreicht: nie Erfolg melden");
        let request = requests.recv_timeout(Duration::from_secs(2)).unwrap();
        assert!(request.starts_with("post /v1/stop"), "{request}");
        assert!(!request.contains("authorization"));
    }

    #[test]
    fn utf8_buffer_waits_for_complete_characters() {
        let mut buffer = Utf8Buffer::default();
        let bytes = "HÖRT".as_bytes();
        assert_eq!(buffer.push(&bytes[..2]), "H"); // Ö ist zwei Bytes lang
        assert_eq!(buffer.push(&bytes[2..]), "ÖRT");
        assert_eq!(buffer.push(&[0xff, b'a']), "\u{fffd}a"); // kaputtes Byte stört nicht
    }
}
