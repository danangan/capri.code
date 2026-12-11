// Prevents a console window from opening in Windows release builds
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::thread;

use tauri::{Manager, RunEvent};

use sidecar::{
    api::Api,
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

fn main() {
    let app = tauri::Builder::default()
        .plugin(tauri_plugin_http::init())
        // Also opens target="_blank" links in the default browser
        .plugin(tauri_plugin_opener::init())
        // The skills page's folder picker
        .plugin(tauri_plugin_dialog::init())
        // Signed release checks, installation and relaunching after the user confirms
        .plugin(tauri_plugin_updater::Builder::new().build())
        .plugin(tauri_plugin_process::init())
        .setup(|app| {
            let state = AppState {
                sidecars: vec![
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
        ])
        .build(tauri::generate_context!())
        .expect("failed to build the app");

    app.run(|app, event| {
        if let RunEvent::Exit = event {
            if let Some(state) = app.try_state::<AppState>() {
                // The app exits when this returns, so it waits for them
                thread::scope(|scope| {
                    for sidecar in &state.sidecars {
                        scope.spawn(|| sidecar.stop(app));
                    }
                });
            }
        }
    });
}
