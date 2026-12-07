pub mod api;
pub mod utils;
pub mod worker;

use std::error::Error;

use tauri::{App, AppHandle};

pub trait Sidecar: Send + Sync {
    /// Runs before the window opens, such as to add state that commands use.
    fn setup(&self, _app: &App) -> Result<(), Box<dyn Error>> {
        Ok(())
    }

    /// Runs before the database is upgraded, so it can stop anything that would use the
    /// old tables.
    fn stop_for_upgrade(&self, _app: &AppHandle) -> Result<(), Box<dyn Error>> {
        Ok(())
    }

    /// Starts it, and starts it again whenever it stops. Runs once the database is
    /// upgraded.
    fn start(&self, app: &AppHandle) -> Result<(), Box<dyn Error>>;

    /// Asks it to stop, without waiting.
    fn stop(&self);
}
