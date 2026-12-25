//! Njord's backend on this computer: a bundled Python running `python -m njord.desktop`.

use std::io::{self, BufRead, BufReader};
use std::net::TcpListener;
use std::path::Path;
use std::process::{Child, Command, Stdio};
use std::sync::mpsc;
use std::time::Duration;

const READY_TIMEOUT: Duration = Duration::from_secs(30);

/// The running backend. Dropping it closes its stdin, which is how it knows to stop.
pub struct Sidecar {
    pub port: u16,
    child: Child,
}

/// A port nobody is using on this computer's loopback address.
pub fn free_port() -> io::Result<u16> {
    Ok(TcpListener::bind(("127.0.0.1", 0))?.local_addr()?.port())
}

/// 32 random bytes as hex: what the window shows the backend to prove it is this app's window.
pub fn new_token() -> io::Result<String> {
    let mut bytes = [0u8; 32];
    getrandom::fill(&mut bytes).map_err(|e| io::Error::other(e.to_string()))?;
    Ok(bytes.iter().map(|b| format!("{b:02x}")).collect())
}

pub fn is_ready(line: &str, port: u16) -> bool {
    line.trim() == format!("NJORD READY {port}")
}

/// Runs before every page in the window: the token is given only to Njord's own address, so no
/// other page that ever loads there can read it.
pub fn host_script(port: u16, token: &str) -> String {
    format!(
        "if (location.origin === \"http://127.0.0.1:{port}\") {{ \
         window.__NJORD_HOST__ = Object.freeze({{ token: \"{token}\" }}); }}"
    )
}

/// What the window may load: its start-up page (served as `tauri://localhost` on macOS and
/// `http://tauri.localhost` on Windows) and Njord itself; nothing else, so no other site ever sees
/// the token.
pub fn allowed_in_window(url: &str, port: u16) -> bool {
    url.starts_with("tauri://localhost/")
        || url.starts_with("http://tauri.localhost/")
        || url.starts_with(&format!("http://127.0.0.1:{port}/"))
}

/// Start the bundled backend on `port` and wait until it answers.
pub fn start(resources: &Path, data: &Path, port: u16, token: &str) -> io::Result<Sidecar> {
    let python = if cfg!(windows) {
        resources.join("python").join("python.exe")
    } else {
        resources.join("python").join("bin").join("python3")
    };
    std::fs::create_dir_all(data)?;
    let log = std::fs::OpenOptions::new().create(true).append(true).open(data.join("njord.log"))?;
    let mut command = Command::new(python);
    command
        .args(["-m", "njord.desktop", "--port", &port.to_string(), "--data-dir"])
        .arg(data)
        .arg("--static-dir")
        .arg(resources.join("dashboard"))
        .env("NJORD_HOST_TOKEN", token)
        .env_remove("NJORD_DB_PATH")
        // The app bundle is signed and read-only: Python must not write .pyc files into it.
        .env("PYTHONDONTWRITEBYTECODE", "1")
        .env("PYTHONUNBUFFERED", "1")
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::from(log));
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        command.creation_flags(0x0800_0000); // CREATE_NO_WINDOW: no console window
    }
    let mut child = command.spawn()?;
    let stdout = child.stdout.take().expect("stdout is piped");
    let (ready, wait) = mpsc::channel();
    // Keep reading its output for as long as it runs, so the pipe never fills up.
    std::thread::spawn(move || {
        for line in BufReader::new(stdout).lines() {
            let Ok(line) = line else { break };
            if is_ready(&line, port) {
                let _ = ready.send(());
            }
        }
    });
    match wait.recv_timeout(READY_TIMEOUT) {
        Ok(()) => Ok(Sidecar { port, child }),
        Err(_) => {
            let _ = child.kill();
            let _ = child.wait();
            Err(io::Error::new(io::ErrorKind::TimedOut, "Njord did not start in time"))
        }
    }
}

impl Drop for Sidecar {
    fn drop(&mut self) {
        drop(self.child.stdin.take()); // end of file: the backend stops listening and exits
        for _ in 0..30 {
            if let Ok(Some(_)) = self.child.try_wait() {
                return;
            }
            std::thread::sleep(Duration::from_millis(100));
        }
        let _ = self.child.kill();
        let _ = self.child.wait();
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn finds_a_free_loopback_port() {
        let port = free_port().unwrap();
        assert!(port > 0);
        std::net::TcpListener::bind(("127.0.0.1", port)).unwrap();
    }

    #[test]
    fn parses_ready_line() {
        assert!(is_ready("NJORD READY 51234\n", 51234));
        assert!(!is_ready("NJORD READY 51235", 51234));
        assert!(!is_ready("starting", 51234));
    }

    #[test]
    fn the_token_is_64_hex_characters_and_never_repeats() {
        let a = new_token().unwrap();
        assert_eq!(a.len(), 64);
        assert!(a.chars().all(|c| c.is_ascii_hexdigit()));
        assert_ne!(a, new_token().unwrap());
    }

    #[test]
    fn the_window_loads_the_start_page_and_njord_and_nothing_else() {
        assert!(allowed_in_window("tauri://localhost/index.html", 51234)); // macOS
        assert!(allowed_in_window("http://tauri.localhost/index.html", 51234)); // Windows
        assert!(allowed_in_window("http://127.0.0.1:51234/settings/devices", 51234));
        assert!(!allowed_in_window("http://127.0.0.1:51234.example.com/", 51234));
        assert!(!allowed_in_window("http://127.0.0.1:9999/", 51234));
        assert!(!allowed_in_window("https://github.com/Merk87/njord", 51234));
        assert!(!allowed_in_window("http://tauri.localhost.example.com/", 51234));
    }

    #[test]
    fn the_window_script_gives_the_token_only_to_our_own_origin() {
        let script = host_script(51234, "ab12");
        assert!(script.contains("location.origin === \"http://127.0.0.1:51234\""));
        assert!(script.contains("\"ab12\""));
    }
}
