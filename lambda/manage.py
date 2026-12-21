"""Deploy, benchmark and remove dedicated Strands Lambda functions."""
import argparse
import base64
import json
import math
import os
from pathlib import Path
import re
import statistics
import time
import uuid

import boto3
from botocore.exceptions import ClientError

LANGUAGES = ("python", "typescript", "rust")
RUNTIMES = {
    "python": ("python3.12", "lambda_handler.handler"),
    "typescript": ("nodejs26.x", "dist/lambda.handler"),
    "rust": ("provided.al2023", "bootstrap"),
}
TAG = "StrandsBenchmark"


def code(exc):
    return exc.response["Error"]["Code"]


def role_name(prefix):
    return f"{prefix}-exec"


def function_name(prefix, language):
    return f"{prefix}-{language}"


def log_name(prefix, language):
    return f"/aws/lambda/{function_name(prefix, language)}"


def require_tag(tags, prefix, name):
    if not any(t.get("Key") == TAG and t.get("Value") == prefix for t in tags):
        raise RuntimeError(f"Refusing to modify unowned resource {name}")


def get_role(iam, prefix):
    name = role_name(prefix)
    try:
        role = iam.get_role(RoleName=name)["Role"]
    except ClientError as exc:
        if code(exc) == "NoSuchEntity":
            return None
        raise
    require_tag(iam.list_role_tags(RoleName=name)["Tags"], prefix, name)
    return role


def get_function(lam, prefix, language):
    name = function_name(prefix, language)
    try:
        config = lam.get_function(FunctionName=name)["Configuration"]
    except ClientError as exc:
        if code(exc) == "ResourceNotFoundException":
            return None
        raise
    require_tag([{"Key": k, "Value": v} for k, v in lam.list_tags(
        Resource=config["FunctionArn"])["Tags"].items()], prefix, name)
    return config


def get_log(logs, prefix, language):
    name = log_name(prefix, language)
    groups = logs.describe_log_groups(logGroupNamePrefix=name)["logGroups"]
    if not any(g["logGroupName"] == name for g in groups):
        return False
    tags = logs.list_tags_log_group(logGroupName=name)["tags"]
    require_tag([{"Key": k, "Value": v} for k, v in tags.items()], prefix, name)
    return True


def model_resources(bedrock, model):
    try:
        profile = bedrock.get_inference_profile(inferenceProfileIdentifier=model)
    except ClientError as exc:
        if code(exc) not in ("ResourceNotFoundException", "ValidationException"):
            raise
        details = bedrock.get_foundation_model(modelIdentifier=model)["modelDetails"]
        return [details["modelArn"]]
    return sorted({profile["inferenceProfileArn"], *(m["modelArn"] for m in profile["models"])})


def deploy(args, session):
    lam, iam, logs, sts = (session.client(s) for s in ("lambda", "iam", "logs", "sts"))
    artifacts = {lang: (args.artifacts / f"{lang}.zip").read_bytes() for lang in args.languages}
    # Check every existing resource before making changes.
    role = get_role(iam, args.prefix)
    existing = {lang: get_function(lam, args.prefix, lang) for lang in args.languages}
    log_exists = {lang: get_log(logs, args.prefix, lang) for lang in args.languages}
    tags = {TAG: args.prefix}
    resources = model_resources(session.client("bedrock"), args.model)
    if role is None:
        role = iam.create_role(
            RoleName=role_name(args.prefix),
            AssumeRolePolicyDocument=json.dumps({
                "Version": "2012-10-17",
                "Statement": [{"Effect": "Allow", "Principal": {"Service": "lambda.amazonaws.com"},
                               "Action": "sts:AssumeRole"}],
            }),
            Tags=[{"Key": TAG, "Value": args.prefix}],
        )["Role"]
    identity = sts.get_caller_identity()
    partition = identity["Arn"].split(":")[1]
    log_arns = [
        f"arn:{partition}:logs:{session.region_name}:{identity['Account']}:log-group:{log_name(args.prefix, lang)}:*"
        for lang in LANGUAGES
    ]
    iam.put_role_policy(
        RoleName=role_name(args.prefix), PolicyName="benchmark",
        PolicyDocument=json.dumps({
            "Version": "2012-10-17",
            "Statement": [
                {"Effect": "Allow", "Action": ["logs:CreateLogStream", "logs:PutLogEvents"],
                 "Resource": log_arns},
                {"Effect": "Allow", "Action": ["bedrock:InvokeModel", "bedrock:InvokeModelWithResponseStream"],
                 "Resource": resources},
            ],
        }),
    )
    for lang in args.languages:
        if not log_exists[lang]:
            logs.create_log_group(logGroupName=log_name(args.prefix, lang), tags=tags)
        logs.put_retention_policy(logGroupName=log_name(args.prefix, lang), retentionInDays=7)
        name = function_name(args.prefix, lang)
        runtime, handler = RUNTIMES[lang]
        env = {"Variables": {"BENCH_MODEL_ID": args.model}}
        config = dict(Runtime=runtime, Handler=handler, Role=role["Arn"],
                      MemorySize=1024, Timeout=120, Environment=env,
                      LoggingConfig={"LogFormat": "Text"})
        if existing[lang] is None:
            for attempt in range(12):
                try:
                    lam.create_function(FunctionName=name, Code={"ZipFile": artifacts[lang]},
                                        Architectures=["arm64"], Tags=tags, **config)
                    break
                except ClientError as exc:
                    if code(exc) != "InvalidParameterValueException" or attempt == 11:
                        raise
                    time.sleep(5)
            lam.get_waiter("function_active_v2").wait(FunctionName=name)
        else:
            lam.update_function_code(FunctionName=name, ZipFile=artifacts[lang], Architectures=["arm64"])
            lam.get_waiter("function_updated_v2").wait(FunctionName=name)
            lam.update_function_configuration(FunctionName=name, **config)
            lam.get_waiter("function_updated_v2").wait(FunctionName=name)
        print(f"Deployed {name}", flush=True)


def remove(args, session):
    lam, iam, logs = (session.client(s) for s in ("lambda", "iam", "logs"))
    role = get_role(iam, args.prefix)
    functions = {lang: get_function(lam, args.prefix, lang) for lang in LANGUAGES}
    groups = {lang: get_log(logs, args.prefix, lang) for lang in LANGUAGES}
    for lang in LANGUAGES:
        if functions[lang]:
            lam.delete_function(FunctionName=function_name(args.prefix, lang))
        if groups[lang]:
            logs.delete_log_group(logGroupName=log_name(args.prefix, lang))
    if role:
        try:
            iam.delete_role_policy(RoleName=role_name(args.prefix), PolicyName="benchmark")
        except ClientError as exc:
            if code(exc) != "NoSuchEntity":
                raise
        iam.delete_role(RoleName=role_name(args.prefix))
    print(f"Removed owned resources for {args.prefix}")


def invoke(lam, name, version, mode):
    start = time.perf_counter()
    result = lam.invoke(FunctionName=name, Qualifier=version, InvocationType="RequestResponse",
                        LogType="Tail", Payload=json.dumps({"mode": mode}).encode())
    payload = json.loads(result["Payload"].read())
    elapsed = (time.perf_counter() - start) * 1000
    logs = base64.b64decode(result.get("LogResult", "")).decode(errors="replace")
    if result.get("FunctionError"):
        raise RuntimeError(f"{name}: {payload}; logs: {logs}")
    report = next((line for line in logs.splitlines() if line.startswith("REPORT RequestId:")), "")
    def metric(pattern):
        match = re.search(pattern, report)
        return float(match.group(1)) if match else None
    return {
        "client_ms": elapsed,
        "duration_ms": metric(r"\bDuration: ([\d.]+) ms"),
        "init_duration_ms": metric(r"\bInit Duration: ([\d.]+) ms"),
        "billed_duration_ms": metric(r"\bBilled Duration: ([\d.]+) ms"),
        "max_memory_mib": metric(r"\bMax Memory Used: ([\d.]+) MB"),
        "report": report,
        "payload": payload,
    }


def save_results(args, session, samples):
    result = {"region": session.region_name, "mode": args.mode, "samples": samples}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    temporary = args.output.with_suffix(args.output.suffix + ".tmp")
    temporary.write_text(json.dumps(result, indent=2) + "\n")
    temporary.replace(args.output)


def benchmark(args, session):
    lam = session.client("lambda")
    configs = {lang: get_function(lam, args.prefix, lang) for lang in args.languages}
    if any(c is None for c in configs.values()):
        raise RuntimeError("Deploy all selected functions first")
    samples = []
    for run in range(args.runs):
        offset = run % len(args.languages)
        order = args.languages[offset:] + args.languages[:offset]
        for lang in order:
            name = function_name(args.prefix, lang)
            config = lam.get_function_configuration(FunctionName=name)
            variables = dict(config.get("Environment", {}).get("Variables", {}))
            variables["BENCH_NONCE"] = str(uuid.uuid4())
            lam.update_function_configuration(FunctionName=name, Environment={"Variables": variables})
            lam.get_waiter("function_updated_v2").wait(FunctionName=name)
            version = lam.publish_version(FunctionName=name, Description="Strands benchmark cold sample")["Version"]
            try:
                for iteration in range(args.warm + 1):
                    sample = invoke(lam, name, version, args.mode)
                    sample.update(language=lang, run=run + 1, iteration=iteration, version=version)
                    payload = sample["payload"]
                    sample["valid"] = (
                        payload.get("language") == lang and payload.get("mode") == args.mode
                        and payload.get("cold_start") == (iteration == 0)
                        and (args.mode == "init" or str(payload.get("response", "")).strip() in ("OK", "OK."))
                    )
                    metrics_valid = all(sample[k] is not None for k in
                                        ("duration_ms", "billed_duration_ms", "max_memory_mib"))
                    if iteration == 0:
                        metrics_valid = metrics_valid and sample["init_duration_ms"] is not None
                    sample["valid"] = sample["valid"] and metrics_valid
                    samples.append(sample)
                    save_results(args, session, samples)
            finally:
                lam.delete_function(FunctionName=name, Qualifier=version)
    for lang in args.languages:
        for label, cold in (("cold", True), ("warm", False)):
            group = [s for s in samples if s["language"] == lang and (s["iteration"] == 0) == cold]
            if group:
                print(lang, label, "n=", len(group), "valid=", sum(s["valid"] for s in group))
                for key in ("client_ms", "duration_ms", "init_duration_ms", "billed_duration_ms", "max_memory_mib"):
                    values = sorted(s[key] for s in group if s[key] is not None and s["valid"])
                    if values:
                        print(" ", key, "median=", round(statistics.median(values), 2),
                              "p95=", round(values[math.ceil(0.95 * len(values)) - 1], 2))
    return int(any(not s["valid"] for s in samples))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prefix", required=True, help="Unique dedicated resource prefix")
    parser.add_argument("--region", default=os.environ.get("AWS_REGION", "ap-northeast-1"))
    subs = parser.add_subparsers(dest="action", required=True)
    dep = subs.add_parser("deploy")
    dep.add_argument("--artifacts", type=Path, default=Path(__file__).resolve().parent)
    dep.add_argument("--model", default="apac.amazon.nova-lite-v1:0")
    dep.add_argument("--languages", nargs="+", choices=LANGUAGES, default=list(LANGUAGES))
    subs.add_parser("delete")
    bench = subs.add_parser("bench")
    bench.add_argument("--mode", choices=("init", "invoke"), default="init")
    bench.add_argument("--runs", type=int, default=3)
    bench.add_argument("--warm", type=int, default=2)
    bench.add_argument("--languages", nargs="+", choices=LANGUAGES, default=list(LANGUAGES))
    bench.add_argument("--output", type=Path, default=Path("results/lambda.json"))
    args = parser.parse_args()
    if not re.fullmatch(r"[a-z][a-z0-9-]{2,35}", args.prefix):
        parser.error("prefix must be 3–36 lowercase letters, digits or hyphens, starting with a letter")
    if args.action == "deploy" and len(set(args.languages)) != len(args.languages):
        parser.error("languages must be unique")
    if args.action == "bench" and (args.runs < 1 or args.warm < 0 or len(set(args.languages)) != len(args.languages)):
        parser.error("runs must be positive, warm nonnegative, and languages unique")
    session = boto3.Session(region_name=args.region)
    if args.action == "deploy":
        deploy(args, session)
    elif args.action == "delete":
        remove(args, session)
    else:
        return benchmark(args, session)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
