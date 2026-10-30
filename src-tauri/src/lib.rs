use std::process::{Child, Command};
use std::sync::{Arc, Mutex};
use tauri::Manager;

pub struct BackendState {
    pub child: Arc<Mutex<Option<Child>>>,
}

#[tauri::command]
fn greet(name: &str) -> String {
    format!("Hello, {}! You've been greeted from Rust!", name)
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    let backend_child: Arc<Mutex<Option<Child>>> = Arc::new(Mutex::new(None));
    let proc_for_exit = Arc::clone(&backend_child);

    tauri::Builder::default()
        .plugin(tauri_plugin_opener::init())
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_fs::init())
        .manage(BackendState {
            child: Arc::clone(&backend_child),
        })
        .setup(move |app| {
            let app_handle = app.handle().clone();
            let proc_clone = Arc::clone(&backend_child);

            tauri::async_runtime::spawn(async move {
                if let Ok(res_dir) = app_handle.path().resource_dir() {
                    let sidecar_name = "backend-sidecar-x86_64-pc-windows-msvc.exe";
                    let candidates = [
                        res_dir.join("binaries").join(sidecar_name),
                        res_dir.join(sidecar_name),
                    ];
                    for candidate in &candidates {
                        if candidate.exists()
                            && candidate.metadata().map(|m| m.len() > 1024).unwrap_or(false)
                        {
                            if let Ok(child) = Command::new(candidate).spawn() {
                                if let Ok(mut lock) = proc_clone.lock() {
                                    *lock = Some(child);
                                }
                                break;
                            }
                        }
                    }
                }
            });

            Ok(())
        })
        .invoke_handler(tauri::generate_handler![greet])
        .build(tauri::generate_context!())
        .expect("error while building tauri application")
        .run(move |_app_handle, event| {
            if let tauri::RunEvent::Exit = event {
                if let Ok(mut lock) = proc_for_exit.lock() {
                    if let Some(mut child) = lock.take() {
                        let _ = child.kill();
                    }
                }
            }
        });
}
