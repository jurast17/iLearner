use std::sync::Mutex;
use tauri::{Manager, RunEvent};
use tauri_plugin_shell::process::CommandChild;
use tauri_plugin_shell::ShellExt;

struct BackendSidecar(Mutex<Option<CommandChild>>);

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    let app = tauri::Builder::default()
        .manage(BackendSidecar(Mutex::new(None)))
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_fs::init())
        .plugin(tauri_plugin_process::init())
        .plugin(tauri_plugin_updater::Builder::new().build())
        .plugin(tauri_plugin_shell::init())
        .plugin(
            tauri_plugin_log::Builder::default()
                .level(log::LevelFilter::Info)
                .build(),
        )
        .setup(|app| {
            // Allow developers to skip sidecar spawn when running backend manually in dev.
            if std::env::var("ILEARNER_DEV_NO_SIDECAR").is_ok() {
                log::info!("ILEARNER_DEV_NO_SIDECAR set; skipping sidecar launch.");
                return Ok(());
            }

            let data_dir = app
                .path()
                .app_data_dir()
                .unwrap_or_else(|_| std::env::temp_dir().join("iLearner"));
            if let Err(err) = std::fs::create_dir_all(&data_dir) {
                log::warn!("Could not create app data dir {:?}: {}", data_dir, err);
            }
            let db_path = data_dir.join("ilearner.db");
            let db_url = format!(
                "sqlite:///{}",
                db_path.to_string_lossy().replace('\\', "/")
            );

            match app.shell().sidecar("ilearner-backend") {
                Ok(cmd) => {
                    let spawned = cmd
                        .args(["--host", "127.0.0.1", "--port", "8000", "--watch-stdin"])
                        .env("ILEARNER_STORAGE_DIR", data_dir.to_string_lossy().to_string())
                        .env("DATABASE_URL", db_url)
                        .spawn();
                    match spawned {
                        Ok((_rx, child)) => {
                            if let Ok(mut guard) = app.state::<BackendSidecar>().0.lock() {
                                *guard = Some(child);
                            }
                            log::info!("Started iLearner FastAPI backend sidecar on 127.0.0.1:8000");
                        }
                        Err(err) => {
                            log::error!("Failed to spawn iLearner backend sidecar: {}", err);
                        }
                    }
                }
                Err(err) => {
                    log::error!("Backend sidecar binary unavailable: {}", err);
                }
            }

            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("error while building iLearner desktop application");

    app.run(|app_handle, event| {
        if let RunEvent::Exit = event {
            if let Ok(mut guard) = app_handle.state::<BackendSidecar>().0.lock() {
                if let Some(child) = guard.take() {
                    let _ = child.kill();
                    log::info!("Stopped iLearner backend sidecar cleanly.");
                }
            }
        }
    });
}
