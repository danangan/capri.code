// Prevents a console window from opening in Windows release builds
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::{
    sync::atomic::{AtomicBool, Ordering},
    thread,
    time::Duration,
};

use tauri::{
    menu::{AboutMetadata, Menu, MenuItem, MenuItemKind, PredefinedMenuItem},
    AppHandle, Emitter, Manager, RunEvent, Runtime, WindowEvent,
};

use sidecar::{
    api::{Api, ApiToken, ApiUrl},
    gateway::LlmGateway,
    worker::{CleanupWorker, Worker},
    Sidecar,
};

mod legacy;
mod logs;
mod migrate;
mod sidecar;

struct AppState {
    sidecars: Vec<Box<dyn Sidecar>>,
}

/// Set once the user has confirmed quitting, so the exit that follows isn't asked about.
static QUITTING: AtomicBool = AtomicBool::new(false);
/// Set while the quit warning is on screen, so another quit request doesn't ask again.
static WARNING_SHOWN: AtomicBool = AtomicBool::new(false);
/// Set by the UI once it shows the warning.
static WARNING_ACKED: AtomicBool = AtomicBool::new(false);

const CHECK_FOR_UPDATES: &str = "check-for-updates";

fn main() {
    let app = tauri::Builder::default()
        .plugin(tauri_plugin_http::init())
        // Also opens target="_blank" links in the default browser
        .plugin(tauri_plugin_opener::init())
        // The skills page's folder picker
        .plugin(tauri_plugin_dialog::init())
        // capri:// links to a task or a run, which the UI opens on the link's page
        .plugin(tauri_plugin_deep_link::init())
        // Signed release checks, installation and relaunching after the user confirms
        .plugin(tauri_plugin_updater::Builder::new().build())
        .plugin(tauri_plugin_process::init())
        .menu(app_menu)
        .on_menu_event(|app, event| {
            if event.id() == CHECK_FOR_UPDATES {
                // The UI checks and shows what it found
                let _ = app.emit(CHECK_FOR_UPDATES, ());
            }
        })
        .setup(|app| {
            let state = AppState {
                sidecars: vec![
                    // First, since the API and worker reach the providers through it
                    Box::new(LlmGateway),
                    Box::new(Api::new()?),
                    Box::new(Worker),
                    // Deletes the VMs of finished tasks and chats after a day unused
                    Box::new(CleanupWorker),
                ],
            };
            for sidecar in &state.sidecars {
                sidecar.setup(app)?;
            }
            app.manage(state);

            // `pnpm run app:dev` names it "Capri - dev", so it isn't mistaken for the
            // installed app
            if tauri::is_dev() {
                if let (Some(window), Some(name)) = (
                    app.get_webview_window("main"),
                    app.config().product_name.clone(),
                ) {
                    window.set_title(&name)?;
                }
            }

            // An upgrade can take a while, so the window opens first
            let app = app.handle().clone();
            thread::spawn(move || {
                let state = app.state::<AppState>();
                if let Err(e) = legacy::run(&app) {
                    eprintln!("could not move the data from before the rename: {e}");
                    return;
                }
                for sidecar in &state.sidecars {
                    if let Err(e) = sidecar.stop_for_upgrade(&app) {
                        eprintln!("could not stop a sidecar before the upgrade: {e}");
                        return;
                    }
                }
                if let Err(e) = migrate::run(&app) {
                    eprintln!("could not upgrade the database: {e}");
                    return;
                }
                for sidecar in &state.sidecars {
                    if let Err(e) = sidecar.start(&app) {
                        eprintln!("could not start a sidecar: {e}");
                    }
                }
            });
            Ok(())
        })
        .invoke_handler(tauri::generate_handler![
            sidecar::api::api_token,
            sidecar::api::api_url,
            quit_app,
            cancel_quit,
            ack_quit_warning,
        ])
        .build(tauri::generate_context!())
        .expect("failed to build the app");

    app.run(|app, event| match event {
        // The close button and Cmd+W
        RunEvent::WindowEvent {
            event: WindowEvent::CloseRequested { api, .. },
            ..
        } => {
            if QUITTING.load(Ordering::SeqCst) {
                return;
            }
            api.prevent_close();
            warn_or_quit(app);
        }
        // Cmd+Q and the app menu's Quit. A restart after an update goes through here too.
        RunEvent::ExitRequested { code, api, .. } => {
            if QUITTING.load(Ordering::SeqCst) || code == Some(tauri::RESTART_EXIT_CODE) {
                return;
            }
            api.prevent_exit();
            warn_or_quit(app);
        }
        // The app exits when this returns, so it waits for the sidecars
        RunEvent::Exit => {
            if let Some(state) = app.try_state::<AppState>() {
                thread::scope(|scope| {
                    for sidecar in &state.sidecars {
                        scope.spawn(|| sidecar.stop(app));
                    }
                });
            }
        }
        _ => {}
    });
}

/// Tauri's default menu, with Check for Updates in the app menu and an About panel that
/// shows "Version X" instead of "X (X)".
fn app_menu<R: Runtime>(app: &AppHandle<R>) -> tauri::Result<Menu<R>> {
    let menu = Menu::default(app)?;
    #[cfg(target_os = "macos")]
    if let Some(MenuItemKind::Submenu(app_submenu)) = menu.items()?.into_iter().next() {
        let about = PredefinedMenuItem::about(
            app,
            None,
            Some(AboutMetadata {
                name: Some(app.package_info().name.clone()),
                // Shown as given. The empty build version keeps AppKit from adding
                // CFBundleVersion in parentheses.
                version: Some(format!("Version {}", app.package_info().version)),
                short_version: Some(String::new()),
                copyright: app.config().bundle.copyright.clone(),
                ..Default::default()
            }),
        )?;
        app_submenu.remove_at(0)?;
        app_submenu.insert(&about, 0)?;
        let check = MenuItem::with_id(
            app,
            CHECK_FOR_UPDATES,
            "Check for Updates…",
            true,
            None::<&str>,
        )?;
        app_submenu.insert(&check, 1)?;
    }
    Ok(menu)
}

/// Warns before quitting if a task or a chat reply is running, and quits right away otherwise.
fn warn_or_quit(app: &AppHandle) {
    if QUITTING.load(Ordering::SeqCst) || WARNING_SHOWN.swap(true, Ordering::SeqCst) {
        return;
    }
    let app = app.clone();
    // Asking the API takes a round trip, which mustn't happen in the event loop's callback
    thread::spawn(move || {
        if should_warn(&app) && show_warning(&app) {
            return;
        }
        WARNING_SHOWN.store(false, Ordering::SeqCst);
        quit(&app);
    });
}

/// Asks the UI to show the warning and reports whether it did. Quitting is better than
/// getting stuck if the UI can't show it.
fn show_warning(app: &AppHandle) -> bool {
    WARNING_ACKED.store(false, Ordering::SeqCst);
    if app.emit("quit-warning", ()).is_err() {
        return false;
    }
    for _ in 0..50 {
        if WARNING_ACKED.load(Ordering::SeqCst) {
            return true;
        }
        thread::sleep(Duration::from_millis(100));
    }
    false
}

/// Whether something is running and the user hasn't turned the warning off.
fn should_warn(app: &AppHandle) -> bool {
    let (Some(token), Some(url)) = (app.try_state::<ApiToken>(), app.try_state::<ApiUrl>()) else {
        return false;
    };
    let Ok(client) = tauri_plugin_http::reqwest::blocking::Client::builder()
        .timeout(Duration::from_secs(2))
        .build()
    else {
        return false;
    };
    let running = get_json(&client, &format!("{}/status", url.value()), token.value())
        .and_then(|json| json.get("running").and_then(|running| running.as_bool()))
        .unwrap_or(false);
    if !running {
        return false;
    }
    let disabled = get_json(&client, &format!("{}/config", url.value()), token.value())
        .and_then(|json| {
            json.get("quit_warning")
                .and_then(|warning| warning.get("disabled"))
                .and_then(|disabled| disabled.as_bool())
        })
        .unwrap_or(false);
    !disabled
}

fn get_json(
    client: &tauri_plugin_http::reqwest::blocking::Client,
    url: &str,
    token: &str,
) -> Option<serde_json::Value> {
    let body = client
        .get(url)
        .header("Authorization", format!("Bearer {token}"))
        .send()
        .ok()?
        .text()
        .ok()?;
    serde_json::from_str(&body).ok()
}

/// Quits without asking again, so the sidecars are stopped and the app exits.
fn quit(app: &AppHandle) {
    QUITTING.store(true, Ordering::SeqCst);
    app.exit(0);
}

#[tauri::command]
fn quit_app(app: AppHandle) {
    quit(&app);
}

/// The warning was dismissed, so a later quit asks again.
#[tauri::command]
fn cancel_quit() {
    WARNING_SHOWN.store(false, Ordering::SeqCst);
}

/// The warning is on screen, so the app waits for the user's answer.
#[tauri::command]
fn ack_quit_warning() {
    WARNING_ACKED.store(true, Ordering::SeqCst);
}
