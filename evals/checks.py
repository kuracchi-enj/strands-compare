from strands_evals.evaluators.evaluator import Evaluator
from strands_evals.types.evaluation import EvaluationData, EvaluationOutput
from strands_evals.types.trace import Session, ToolExecutionSpan


class Checks(Evaluator):
    def evaluate(self, evaluation_case: EvaluationData) -> list[EvaluationOutput]:
        trajectory = evaluation_case.actual_trajectory
        called = set()
        violations = []

        if isinstance(trajectory, Session):
            called = {
                span.tool_call.name
                for trace in trajectory.traces
                for span in trace.spans
                if isinstance(span, ToolExecutionSpan)
            }
        else:
            violations.append("trajectory が Session ではありません")

        checks = (evaluation_case.metadata or {}).get("checks", {})
        for name in checks.get("must_call", []):
            if name not in called:
                violations.append(f"必須ツール未呼び出し: {name}")
        for name in checks.get("must_not_call", []):
            if name in called:
                violations.append(f"禁止ツール呼び出し: {name}")

        output = str(evaluation_case.actual_output or "")
        for text in checks.get("must_contain", []):
            if text not in output:
                violations.append(f"必須文字列なし: {text}")
        for text in checks.get("must_not_contain", []):
            if text in output:
                violations.append(f"禁止文字列あり: {text}")

        passed = not violations
        return [
            EvaluationOutput(
                score=1.0 if passed else 0.0,
                test_pass=passed,
                reason="全条件を満たしました" if passed else "、".join(violations),
            )
        ]
