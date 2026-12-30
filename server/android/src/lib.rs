//! Android JNI entry point for the process-local Rust server.

use std::path::Path;
use std::sync::Mutex;

use jni::JNIEnv;
use jni::objects::{JClass, JString};

enum StartState {
    NotStarted,
    GameStarted(astracraft_original_server::runtime::EmbeddedGame),
    Ready {
        _admin: astracraft_original_server::admin::EmbeddedAdmin,
    },
    Failed(String),
}

static START: Mutex<StartState> = Mutex::new(StartState::NotStarted);

fn start_game(server_root: &str, documents_directory: &str) -> Result<(), String> {
    use astracraft_original_server::players::PlayerStoreError;
    use astracraft_original_server::runtime::RuntimeError;

    let config = Path::new(server_root).join("config.json");
    let profile = Path::new(documents_directory).join("embedded-profile.json");
    let mut state = START
        .lock()
        .map_err(|_| "embedded startup is unavailable".to_owned())?;
    if let StartState::Failed(message) = &*state {
        return Err(message.clone());
    }
    if matches!(*state, StartState::NotStarted) {
        let game = match astracraft_original_server::runtime::start_embedded_game(&config, &profile)
        {
            Ok(game) => game,
            Err(error) => {
                // This specific error is raised before any listener is created.
                // Other failures may leave a partially bound service and cannot
                // safely start the whole runtime again in the same process.
                let retryable = matches!(
                    &error,
                    RuntimeError::StoreInitialize(PlayerStoreError::Initialize(
                        "store_connection_open",
                        _
                    ))
                );
                let message = format!("embedded server failed: {error}");
                if !retryable {
                    *state = StartState::Failed(message.clone());
                }
                return Err(message);
            }
        };
        *state = StartState::GameStarted(game);
    }
    Ok(())
}

fn start_management(server_root: &str) -> Result<(), String> {
    let mut state = START
        .lock()
        .map_err(|_| "embedded startup is unavailable".to_owned())?;
    let game = match &*state {
        StartState::Ready { .. } => return Ok(()),
        StartState::GameStarted(game) => game,
        StartState::NotStarted | StartState::Failed(_) => {
            return Err("local management requires the embedded game service".to_owned());
        }
    };
    let root = Path::new(server_root);
    let admin = astracraft_original_server::admin::start_embedded_with_game(
        &root.join("config.json"),
        &root.join("admin-access.json"),
        &root.join("admin"),
        game,
    )
    .map_err(|error| format!("local management service is unavailable: {error}"))?;
    *state = StartState::Ready { _admin: admin };
    Ok(())
}

/// Starts the embedded loopback server and establishes the local identity file.
///
/// Java supplies the writable server root and the original game's Documents
/// directory. Failure text is fixed and never contains the credential.
#[unsafe(no_mangle)]
pub extern "system" fn Java_local_neox_wxzc_LocalServerBootstrap_startServer(
    mut env: JNIEnv<'_>,
    _class: JClass<'_>,
    server_root: JString<'_>,
    documents_directory: JString<'_>,
) {
    let result = (|| {
        let server_root: String = env
            .get_string(&server_root)
            .map_err(|_| "embedded server path is unavailable".to_owned())?
            .into();
        let documents_directory: String = env
            .get_string(&documents_directory)
            .map_err(|_| "embedded identity path is unavailable".to_owned())?
            .into();
        start_game(&server_root, &documents_directory)
    })();
    if let Err(message) = result {
        let _ = env.throw_new("java/lang/IllegalStateException", &message);
    }
}

/// Starts the management listener independently of the game's readiness.
#[unsafe(no_mangle)]
pub extern "system" fn Java_local_neox_wxzc_LocalServerBootstrap_startManagement(
    mut env: JNIEnv<'_>,
    _class: JClass<'_>,
    server_root: JString<'_>,
) {
    let result = (|| {
        let server_root: String = env
            .get_string(&server_root)
            .map_err(|_| "embedded server path is unavailable".to_owned())?
            .into();
        start_management(&server_root)
    })();
    if let Err(message) = result {
        let _ = env.throw_new("java/lang/IllegalStateException", &message);
    }
}
