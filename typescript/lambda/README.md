# Lambda adapter

Build from the TypeScript project root with `npm ci && npm run build`.
Run `./lambda/package.sh` to build and package production dependencies and
compiled JavaScript into `../lambda/typescript.zip`. The script requires Node.js,
npm and zip. Build on the target architecture if dependencies require native
binaries.

Use the Node.js 26 Lambda runtime and handler `dist/lambda.handler`.
Set `BENCH_MODEL_ID` to override the default Bedrock model. Lambda supplies
`AWS_REGION`. The execution role needs permission to invoke the model.
Events use `{"mode":"init"}` or `{"mode":"invoke"}`.
The init duration measures model and agent construction after imports. The
cold-start flag is true for the first valid request in each execution
environment. Init requests return null for invocation duration and response.
