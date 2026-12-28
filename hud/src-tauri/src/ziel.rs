//! Wohin das HUD spricht (ADR-055, ändert ADR-024): ohne Eintrag nur dieser Rechner; am Mac mit
//! dem Schlüsselbund-Eintrag `hud_pc` genau diese eine Tailnet-Adresse, mit dem Token aus
//! `geraet_token`. Beides liest nur dieser Rust-Teil; die Oberfläche sieht weder Adresse noch
//! Token.

use std::net::{IpAddr, SocketAddr, UdpSocket};

/// Die Bereiche, die Tailscale vergibt (ADR-003), wie im Core (`config/settings.py`).
pub fn in_tailnet(ip: IpAddr) -> bool {
    match ip {
        IpAddr::V4(ip) => {
            let [a, b, _, _] = ip.octets();
            a == 100 && (64..128).contains(&b)
        }
        IpAddr::V6(ip) => ip.segments()[..3] == [0xfd7a, 0x115c, 0xa1e0],
    }
}

/// Die eine Adresse des PCs: nur `http://<Tailnet-IP>:<Port>`. Keine Namen: ein `*.ts.net` kann
/// auch öffentlich auflösen, dann ginge das Token unverschlüsselt durchs Netz.
pub fn pc_address(raw: &str) -> Result<SocketAddr, String> {
    let wrong = || {
        "Die PC-Adresse muss http://<Tailscale-IP>:<Port> sein, z. B. http://100.x.y.z:8765 \
         (tailscale ip -4)."
            .to_string()
    };
    let rest = raw.trim().trim_end_matches('/');
    let address: SocketAddr = rest
        .strip_prefix("http://")
        .ok_or_else(wrong)?
        .parse()
        .map_err(|_| wrong())?;
    if !in_tailnet(address.ip()) {
        return Err(wrong());
    }
    Ok(address)
}

/// Ginge eine Verbindung dorthin über Tailscale? Das System wählt dafür die eigene Adresse, ohne
/// ein Paket zu senden. Ist Tailscale aus, wäre es die Heimnetz-Adresse, und das Token ginge
/// unverschlüsselt hinaus.
pub fn routed_over_tailnet(address: SocketAddr) -> bool {
    let any: SocketAddr = if address.is_ipv4() {
        SocketAddr::from(([0, 0, 0, 0], 0))
    } else {
        SocketAddr::from(([0u16; 8], 0))
    };
    let source = UdpSocket::bind(any).and_then(|socket| {
        socket.connect(address)?;
        socket.local_addr()
    });
    source.is_ok_and(|source| in_tailnet(source.ip()))
}

/// Ein Eintrag im Schlüsselbund: so, wie `jarvis secrets set` ihn ablegt (JSON).
#[derive(Clone, Debug)]
pub enum Entry {
    Missing,
    /// Da, aber nicht lesbar (Zugriff verweigert, Schlüsselbund gesperrt).
    Unreadable,
    Found(String),
}

pub struct Pc {
    /// `http://<Tailnet-IP>:<Port>`
    pub base: String,
    pub address: SocketAddr,
    /// Geht nur als Kopfzeile an `base`; nie in Meldungen, Log oder an die Oberfläche.
    pub token: String,
}

pub enum Target {
    /// Kein Eintrag `hud_pc`: wie bisher nur dieser Rechner.
    Local,
    Pc(Pc),
    /// Eingetragen, aber nicht benutzbar: es geht keine Anfrage hinaus, auch nicht an diesen
    /// Rechner, und das HUD zeigt den Grund.
    Broken(String),
}

fn field(json: &str, name: &str) -> Option<String> {
    let value: serde_json::Value = serde_json::from_str(json).ok()?;
    value[name]
        .as_str()
        .filter(|text| !text.is_empty())
        .map(str::to_string)
}

pub fn choose(read: impl Fn(&str) -> Entry) -> Target {
    let broken = |problem: &str| Target::Broken(problem.to_string());
    let address = match read("hud_pc") {
        Entry::Missing => return Target::Local,
        Entry::Unreadable => {
            return broken("Der Schlüsselbund-Eintrag hud_pc ist nicht lesbar.");
        }
        Entry::Found(json) => match field(&json, "url") {
            None => return broken("Im Schlüsselbund-Eintrag hud_pc fehlt die Adresse."),
            Some(url) => match pc_address(&url) {
                Ok(address) => address,
                Err(problem) => return Target::Broken(problem),
            },
        },
    };
    let token = match read("geraet_token") {
        Entry::Found(json) => field(&json, "token"),
        Entry::Missing | Entry::Unreadable => None,
    };
    match token.filter(|token| token.chars().all(|c| c.is_ascii_graphic())) {
        Some(token) => Target::Pc(Pc {
            base: format!("http://{address}"),
            address,
            token,
        }),
        None => broken(
            "Es fehlt das Geräte-Token (jarvis secrets set geraet_token) oder es ist nicht lesbar.",
        ),
    }
}

/// Liest aus dem Schlüsselbund des Mac, mit dem Systemprogramm `security` (keine neue
/// Abhängigkeit, der Wert steht nie in einer Befehlszeile). Auf anderen Systemen gibt es das
/// nicht: dort bleibt das HUD bei diesem Rechner.
pub fn read_keychain(name: &str) -> Entry {
    if !cfg!(target_os = "macos") {
        return Entry::Missing;
    }
    let output = std::process::Command::new("/usr/bin/security")
        .args(["find-generic-password", "-s", "jarvis", "-a", name, "-w"])
        .output();
    match output {
        Ok(output) if output.status.success() => String::from_utf8(output.stdout)
            .map_or(Entry::Unreadable, |text| {
                Entry::Found(text.trim().to_string())
            }),
        // 44 = errSecItemNotFound
        Ok(output) if output.status.code() == Some(44) => Entry::Missing,
        _ => Entry::Unreadable,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn entries<'a>(url: Entry, token: Entry) -> impl Fn(&str) -> Entry + 'a {
        move |name| match name {
            "hud_pc" => url.clone(),
            "geraet_token" => token.clone(),
            other => panic!("unerwarteter Eintrag {other}"),
        }
    }

    fn found(json: &str) -> Entry {
        Entry::Found(json.to_string())
    }

    #[test]
    fn only_tailnet_addresses_with_port_are_a_pc() {
        for good in [
            "http://100.64.0.1:8765",
            "http://100.127.255.254:8765/",
            "http://[fd7a:115c:a1e0::1]:8765",
        ] {
            assert!(pc_address(good).is_ok(), "{good}");
        }
        for bad in [
            "http://100.63.255.255:8765",
            "http://100.128.0.1:8765",
            "http://192.168.1.5:8765",
            "http://127.0.0.1:8765",
            "http://8.8.8.8:8765",
            "http://pc.tail1234.ts.net:8765",
            "http://pc:8765",
            "http://100.64.0.1",
            "https://100.64.0.1:8765",
            "http://100.64.0.1:8765/v1",
            "http://user@100.64.0.1:8765",
            "http://100.64.0.1@evil.example:8765",
            "http://100.64.0.1:8765?x=1",
            "http://[fd00::1]:8765",
            "http://[::ffff:100.64.0.1]:8765",
            "100.64.0.1:8765",
        ] {
            assert!(
                pc_address(bad).is_err(),
                "{bad} hätte abgelehnt werden müssen"
            );
        }
    }

    #[test]
    fn without_an_entry_the_hud_stays_local() {
        let target = choose(entries(Entry::Missing, Entry::Missing));
        assert!(matches!(target, Target::Local));
    }

    #[test]
    fn with_address_and_token_it_is_the_pc() {
        let target = choose(entries(
            found(r#"{"url": "http://100.64.0.1:8765"}"#),
            found(r#"{"token": "abc123.geheim_-"}"#),
        ));
        let Target::Pc(pc) = target else {
            panic!("kein PC-Ziel")
        };
        assert_eq!(pc.base, "http://100.64.0.1:8765");
        assert_eq!(pc.token, "abc123.geheim_-");
    }

    /// Eingetragen, aber nicht benutzbar: nie still auf den eigenen Core ausweichen und nie ohne
    /// oder mit falschem Token anfragen.
    #[test]
    fn a_broken_entry_is_an_error_not_a_fallback() {
        let url = || found(r#"{"url": "http://100.64.0.1:8765"}"#);
        for (address, token) in [
            (url(), Entry::Missing),
            (url(), Entry::Unreadable),
            (url(), found(r#"{"token": ""}"#)),
            (url(), found(r#"{"token": "mit leerzeichen"}"#)),
            (url(), found("kein json")),
            (Entry::Unreadable, Entry::Missing),
            (
                found(r#"{"url": "http://192.168.1.5:8765"}"#),
                Entry::Missing,
            ),
            (found("{}"), Entry::Missing),
        ] {
            assert!(matches!(choose(entries(address, token)), Target::Broken(_)));
        }
    }

    #[test]
    fn errors_never_contain_the_token() {
        let target = choose(entries(
            found(r#"{"url": "http://100.64.0.1:8765"}"#),
            found(r#"{"token": "streng geheim"}"#),
        ));
        let Target::Broken(problem) = target else {
            panic!("hätte scheitern müssen")
        };
        assert!(!problem.contains("geheim"));
    }

    #[test]
    fn the_route_must_leave_through_the_tailnet() {
        assert!(in_tailnet("100.101.1.1".parse().unwrap()));
        assert!(in_tailnet("fd7a:115c:a1e0::7".parse().unwrap()));
        assert!(!in_tailnet("192.168.178.20".parse().unwrap()));
        assert!(!in_tailnet("127.0.0.1".parse().unwrap()));
        // Ein Ziel auf dem eigenen Rechner läuft nie über Tailscale.
        assert!(!routed_over_tailnet("127.0.0.1:8765".parse().unwrap()));
    }
}
