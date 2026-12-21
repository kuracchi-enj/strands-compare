use std::{env, error::Error, sync::atomic::{AtomicUsize, Ordering}, time::Instant};
use strands::models::bedrock::BedrockModel;
use strands::{tool, Agent, ToolError};

static TOOL_CALLS: AtomicUsize = AtomicUsize::new(0);

/// Add two integers.
#[tool]
async fn add(
    /// First integer.
    a: i64,
    /// Second integer.
    b: i64,
) -> Result<i64, ToolError> {
    TOOL_CALLS.fetch_add(1, Ordering::Relaxed);
    Ok(a + b)
}

#[tokio::main]
async fn main() -> Result<(), Box<dyn Error>> {
    let mut mode = String::from("init");
    let mut iterations = 1usize;
    let mut args = env::args().skip(1);
    while let Some(arg) = args.next() {
        match arg.as_str() {
            "--mode" => mode = args.next().ok_or("missing mode")?,
            "--iterations" => iterations = args.next().ok_or("missing iterations")?.parse()?,
            _ => return Err(format!("unknown argument {arg}").into()),
        }
    }
    if !matches!(mode.as_str(), "init" | "invoke" | "tool") {
        return Err("mode must be init, invoke or tool".into());
    }
    if iterations == 0 {
        return Err("iterations must be positive".into());
    }
    let region = env::var("AWS_REGION").unwrap_or_else(|_| "us-east-1".into());
    let model = env::var("BENCH_MODEL_ID").unwrap_or_else(|_| "amazon.nova-lite-v1:0".into());
    let started = Instant::now();
    let model = BedrockModel::builder().model_id(model).region(region).build();
    let builder = Agent::builder().model(model).printer(false);
    let mut agent = if mode == "tool" {
        builder.tools([Add]).build()?
    } else {
        builder.build()?
    };
    let init_ms = started.elapsed().as_secs_f64() * 1000.0;
    let mut timings = Vec::new();
    let mut responses = Vec::new();
    let mut tool_calls = Vec::new();
    if mode != "init" {
        let prompt = if mode == "tool" {
            "Use the add tool to add 17 and 25. Reply with the result."
        } else {
            "Reply with exactly the word OK."
        };
        for _ in 0..iterations {
            agent.messages_mut().clear();
            let previous_calls = TOOL_CALLS.load(Ordering::Relaxed);
            let started = Instant::now();
            let result = agent.invoke(prompt).await?;
            timings.push(started.elapsed().as_secs_f64() * 1000.0);
            responses.push(result.to_string());
            tool_calls.push(TOOL_CALLS.load(Ordering::Relaxed) - previous_calls);
        }
    }
    agent.shutdown().await?;
    println!("{}", serde_json::json!({
        "language": "rust", "mode": mode, "init_ms": init_ms,
        "invocations_ms": timings, "responses": responses, "tool_calls": tool_calls
    }));
    Ok(())
}
