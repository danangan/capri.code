use std::{
    error::Error,
    fmt::Write,
    net::TcpListener,
    sync::{atomic::AtomicBool, Arc, Mutex},
    time::Duration,
};

use tauri::{App, AppHandle, Manager, State};

use super::{utils, Sidecar};

const NAME: &str = "api";
const MAX_ATTEMPTS: u32 = 5;
const INITIAL_DELAY: Duration = Duration::from_secs(1);
/// Longer than the API's own shutdown timeout in backend/src/capri/core/api/api.py
const STOP_TIMEOUT: Duration = Duration::from_secs(10);
/// Must match backend/src/capri/core/api/token.py
const TOKEN_ENV: &str = "CAPRI_API_TOKEN";
/// Read by backend/src/capri/core/api/api.py, so the API stops when the app does, even when the
/// app couldn't shut it down itself.
const APP_PID_ENV: &str = "CAPRI_APP_PID";

const HOST: &str = "127.0.0.1";

/// Has a new token and port each time the app starts.
pub struct Api {
    token: String,
    port: u16,
    pid: Arc<Mutex<Option<u32>>>,
    stopped: Arc<AtomicBool>,
}

pub struct ApiToken(String);

pub struct ApiUrl(String);

impl ApiToken {
    pub fn value(&self) -> &str {
        &self.0
    }
}

impl ApiUrl {
    pub fn value(&self) -> &str {
        &self.0
    }
}

impl Api {
    pub fn new() -> Result<Self, Box<dyn Error>> {
        let mut bytes = [0u8; 32];
        getrandom::fill(&mut bytes)?;
        let token = bytes.iter().fold(String::new(), |mut hex, b| {
            let _ = write!(hex, "{b:02x}");
            hex
        });
        // Another program could take it before the API starts, but that's unlikely. It keeps
        // the port when it restarts, since the UI has its URL.
        let port = TcpListener::bind((HOST, 0))?.local_addr()?.port();
        Ok(Self {
            token,
            port,
            pid: Arc::default(),
            stopped: Arc::default(),
        })
    }
}

impl Sidecar for Api {
    fn setup(&self, app: &App) -> Result<(), Box<dyn Error>> {
        app.manage(ApiToken(self.token.clone()));
        app.manage(ApiUrl(format!("http://{HOST}:{}", self.port)));
        Ok(())
    }

    fn start(&self, app: &AppHandle) -> Result<(), Box<dyn Error>> {
        let mut command = utils::backend_command(app, &[NAME, "start"])?;

        command
            .env("HOST", HOST)
            .env("PORT", self.port.to_string())
            .env(TOKEN_ENV, &self.token)
            .env(APP_PID_ENV, std::process::id().to_string());

        utils::log_to_file(&utils::data_dir(app)?.join("logs"), NAME, &mut command)?;

        utils::run_command(
            NAME,
            command,
            self.pid.clone(),
            self.stopped.clone(),
            MAX_ATTEMPTS,
            INITIAL_DELAY,
        );

        Ok(())
    }

    fn stop(&self, _app: &AppHandle) {
        utils::stop(&self.pid, &self.stopped, STOP_TIMEOUT);
    }
}

#[tauri::command]
pub fn api_token(token: State<'_, ApiToken>) -> String {
    token.0.clone()
}

#[tauri::command]
pub fn api_url(url: State<'_, ApiUrl>) -> String {
    url.0.clone()
}
