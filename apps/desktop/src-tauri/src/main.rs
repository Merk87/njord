// Njord on this computer: starts the backend, shows it in a window, and stays in the menu bar or
// tray so the phones at home can reach it while the window is closed.
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod sidecar;
mod tray;

use std::sync::Mutex;

use tauri::{Manager, RunEvent, WebviewUrl, WebviewWindowBuilder};
use tauri_plugin_autostart::MacosLauncher;

pub struct Backend(pub Mutex<Option<sidecar::Sidecar>>);

fn show_main(app: &tauri::AppHandle) {
    if let Some(window) = app.get_webview_window("main") {
        let _ = window.show();
        let _ = window.unminimize();
        let _ = window.set_focus();
    }
}

fn main() {
    let app = tauri::Builder::default()
        .plugin(tauri_plugin_single_instance::init(|app, _args, _cwd| show_main(app)))
        .plugin(tauri_plugin_autostart::init(MacosLauncher::LaunchAgent, None))
        .setup(|app| {
            let handle = app.handle().clone();
            let data = app.path().app_data_dir()?;
            let resources = app.path().resource_dir()?;
            let port = sidecar::free_port()?;
            let token = sidecar::new_token()?;
            let window = WebviewWindowBuilder::new(app, "main", WebviewUrl::App("index.html".into()))
                .title("Njord")
                .inner_size(1280.0, 860.0)
                .min_inner_size(400.0, 600.0)
                .initialization_script(&sidecar::host_script(port, &token))
                // Tauri's own file-drop handler swallows drops (it always says "handled"), so the
                // page's drop areas never saw them. Njord uses the page's; on_navigation below
                // still stops a file dropped elsewhere from opening in the window.
                .disable_drag_drop_handler()
                // Only Njord itself, or the start-up page, opens in this window.
                .on_navigation(move |url| sidecar::allowed_in_window(url.as_str(), port))
                .build()?;
            tray::build(&handle)?;
            app.manage(Backend(Mutex::new(None)));
            std::thread::spawn(move || match sidecar::start(&resources, &data, port, &token) {
                Ok(backend) => {
                    let url = format!("http://127.0.0.1:{}/", backend.port);
                    *handle.state::<Backend>().0.lock().unwrap() = Some(backend);
                    let _ = window.navigate(url.parse().expect("a valid local URL"));
                }
                Err(_) => {
                    let _ = window.eval("document.body.dataset.state = 'failed'");
                }
            });
            Ok(())
        })
        .on_window_event(|window, event| {
            // Closing the window keeps Njord running for the devices at home; Quit is in the menu.
            if let tauri::WindowEvent::CloseRequested { api, .. } = event {
                api.prevent_close();
                let _ = window.hide();
            }
        })
        .build(tauri::generate_context!())
        .expect("Njord could not start");
    app.run(|handle, event| match event {
        RunEvent::Exit => {
            // Dropping the backend closes its stdin: it stops listening and exits.
            handle.state::<Backend>().0.lock().unwrap().take();
        }
        #[cfg(target_os = "macos")]
        RunEvent::Reopen { .. } => show_main(handle),
        _ => {}
    });
}
