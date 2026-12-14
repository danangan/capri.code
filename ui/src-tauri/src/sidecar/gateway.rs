//! Runs the LLM gateway as a launchd agent, with the worker's lifecycle. The API and the
//! worker reach this gateway instead of the providers, so they never hold a provider's key.

use std::error::Error;

use tauri::AppHandle;

use super::{worker, Sidecar};

const NAME: &str = "llm-gateway";

pub struct LlmGateway;

impl Sidecar for LlmGateway {
    /// Restarts it when the command or the database tables it reads changed.
    fn stop_for_upgrade(&self, app: &AppHandle) -> Result<(), Box<dyn Error>> {
        if !worker::is_current(app, NAME)? {
            worker::kill(&worker::label(app, NAME))?;
        }
        Ok(())
    }

    fn start(&self, app: &AppHandle) -> Result<(), Box<dyn Error>> {
        worker::start_agent(app, NAME, &[NAME, "start"])
    }

    /// Removes the agent, so it stops and launchd doesn't start it again.
    fn stop(&self, app: &AppHandle) {
        worker::stop_agent(app, NAME)
    }
}
