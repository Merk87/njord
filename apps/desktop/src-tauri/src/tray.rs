//! The menu bar (macOS) or tray (Windows) menu: Njord keeps running there for the devices at home.

use tauri::menu::{CheckMenuItem, Menu, MenuItem, PredefinedMenuItem};
use tauri::tray::TrayIconBuilder;
use tauri::{AppHandle, Manager};
use tauri_plugin_autostart::ManagerExt;

fn open(app: &AppHandle, path: &str) {
    if let Some(window) = app.get_webview_window("main") {
        if !path.is_empty() {
            if let Ok(url) = window.url() {
                if url.scheme() == "http" {
                    if let Ok(next) = url.join(path) {
                        let _ = window.navigate(next);
                    }
                }
            }
        }
        let _ = window.show();
        let _ = window.unminimize();
        let _ = window.set_focus();
    }
}

pub fn build(app: &AppHandle) -> tauri::Result<()> {
    let launch = app.autolaunch();
    let open_item = MenuItem::with_id(app, "open", "Open Njord", true, None::<&str>)?;
    let add = MenuItem::with_id(app, "add", "Add a device…", true, None::<&str>)?;
    let devices = MenuItem::with_id(app, "devices", "Phones and other devices…", true, None::<&str>)?;
    let at_login = CheckMenuItem::with_id(
        app,
        "login",
        "Open at login",
        true,
        launch.is_enabled().unwrap_or(false),
        None::<&str>,
    )?;
    let quit = MenuItem::with_id(app, "quit", "Quit Njord", true, None::<&str>)?;
    let separator = PredefinedMenuItem::separator(app)?;
    let menu = Menu::with_items(app, &[&open_item, &add, &devices, &separator, &at_login, &quit])?;
    let mut tray = TrayIconBuilder::with_id("njord")
        .tooltip("Njord")
        .menu(&menu)
        .on_menu_event(move |app, event| match event.id().as_ref() {
            "open" => open(app, ""),
            "add" => open(app, "/settings/devices?add=1"),
            "devices" => open(app, "/settings/devices"),
            "login" => {
                let launch = app.autolaunch();
                let on = launch.is_enabled().unwrap_or(false);
                let _ = if on { launch.disable() } else { launch.enable() };
            }
            "quit" => app.exit(0),
            _ => {}
        });
    if let Some(icon) = app.default_window_icon() {
        tray = tray.icon(icon.clone());
    }
    tray.build(app)?;
    Ok(())
}
