//! Upgrades the database before the API and worker start, so they don't have to
//! coordinate it.

use std::{error::Error, process::Stdio};

use tauri::{AppHandle, Manager};

use crate::sidecar::utils;

const NAME: &str = "migrate";

/// Waits for it to finish. It keeps going if the app quits, since an upgrade either
/// finishes or changes nothing.
pub fn run(app: &AppHandle) -> Result<(), Box<dyn Error>> {
    let mut command = utils::backend_command(app, &["db", "migrate"])?;
    utils::log_to_file(&app.path().app_log_dir()?, NAME, &mut command)?;
    let status = command.stdin(Stdio::null()).status()?;
    if !status.success() {
        return Err(format!("{NAME} failed ({status}), see {NAME}.log").into());
    }
    Ok(())
}
