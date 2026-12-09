//! Moves what the app kept before it was renamed from loom.code to capri. The backend
//! moves ~/.loom-code when it upgrades the database, which runs next.

use std::{error::Error, fs};

use tauri::{AppHandle, Manager};

use crate::sidecar::worker;

const LEGACY_IDENTIFIER: &str = "com.loom-code.desktop";

/// Stops the old worker first, so it doesn't use the database while it moves.
pub fn run(app: &AppHandle) -> Result<(), Box<dyn Error>> {
    let label = format!("{LEGACY_IDENTIFIER}.worker");
    let agents = app.path().home_dir()?.join("Library/LaunchAgents");
    if agents.join(format!("{label}.plist")).exists() {
        worker::kill(&label)?;
    }

    // Application Support has the .env file, and Logs the old logs
    for dir in [app.path().app_data_dir()?, app.path().app_log_dir()?] {
        let old = dir.with_file_name(LEGACY_IDENTIFIER);
        if old.is_dir() && !dir.exists() {
            fs::rename(old, dir)?;
        }
    }
    Ok(())
}
