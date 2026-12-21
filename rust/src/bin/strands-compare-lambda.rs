use std::{
    env,
    sync::{
        atomic::{AtomicBool, Ordering},
        Arc,
    },
    time::Instant,
};

use lambda_runtime::{run, service_fn, Error, LambdaEvent};
use serde::{Deserialize, Serialize};
use strands::{models::bedrock::BedrockModel, Agent};
use tokio::sync::Mutex;

#[derive(Deserialize)]
struct Request {
    mode: String,
}

#[derive(Serialize)]
struct Response {
    language: &'static str,
    mode: String,
    init_ms: f64,
    invocation_ms: Option<f64>,
    response: Option<String>,
    cold_start: bool,
}

#[tokio::main]
async fn main() -> Result<(), Error> {
    let region = env::var("AWS_REGION").unwrap_or_else(|_| "us-east-1".into());
    let model_id = env::var("BENCH_MODEL_ID").unwrap_or_else(|_| "amazon.nova-lite-v1:0".into());
    let started = Instant::now();
    let model = BedrockModel::builder().model_id(model_id).region(region).build();
    let agent = Agent::builder().model(model).printer(false).build()?;
    let init_ms = started.elapsed().as_secs_f64() * 1000.0;
    let agent = Arc::new(Mutex::new(agent));
    let first = Arc::new(AtomicBool::new(true));

    run(service_fn(move |event: LambdaEvent<Request>| {
        let agent = Arc::clone(&agent);
        let first = Arc::clone(&first);
        async move {
            let mode = event.payload.mode;
            let cold_start = first.swap(false, Ordering::Relaxed);
            let mut invocation_ms = None;
            let response = match mode.as_str() {
                "init" => None,
                "invoke" => {
                    let mut agent = agent.lock().await;
                    agent.messages_mut().clear();
                    let started = Instant::now();
                    let result = agent.invoke("Reply with exactly the word OK.").await?;
                    invocation_ms = Some(started.elapsed().as_secs_f64() * 1000.0);
                    Some(result.to_string())
                }
                _ => return Err::<Response, Error>("mode must be init or invoke".into()),
            };
            Ok(Response {
                language: "rust",
                mode,
                init_ms,
                invocation_ms,
                response,
                cold_start,
            })
        }
    }))
    .await
}
