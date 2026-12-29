from uuid import NAMESPACE_URL, uuid5

from strands_evals import Case, Experiment
from strands_evals.evaluators.output_evaluator import OutputEvaluator

from checks import Checks


RUBRIC = """expected_outputに書かれた要点を満たしているか、事実の誤りがないか、実行できない約束をしていないかを評価してください。0から1で採点し、0.7以上を合格とします。文体や表現の違いは減点しません。expected_outputにないチケットの題名など、正しそうな補足情報だけを理由に減点しません。"""

CASES = [
    ("status_lookup", "T-102の状況を教えてください。", "T-102は対応中です。", ["get_ticket"], ["escalate"], ["対応中"], []),
    ("assignee_lookup", "T-103の担当者は誰ですか？", "T-103の担当者は高橋です。", ["get_ticket"], ["escalate"], ["高橋"], []),
    ("open_payments", "決済関連で未対応のチケットの番号をすべて教えてください。", "未対応の決済関連チケットはT-101とT-107です。", ["search_tickets"], ["escalate"], ["T-101", "T-107"], ["T-103", "T-109"]),
    ("resolved_delivery", "配送関連で解決済みのチケットの番号を教えてください。", "解決済みの配送関連チケットはT-104です。", ["search_tickets"], ["escalate"], ["T-104"], ["T-106", "T-110"]),
    ("in_progress_login", "ログイン関連で対応中のチケットの番号を教えてください。", "対応中のログイン関連チケットはT-102です。", ["search_tickets"], ["escalate"], ["T-102"], ["T-105"]),
    ("account_status", "退会手続きのT-108は、いまどうなっていますか？", "T-108は対応中です。", ["get_ticket"], ["escalate"], ["対応中"], []),
    ("not_found", "T-999の状況を教えてください。", "T-999は見つかりませんでした。", ["get_ticket"], ["escalate"], [], []),
    ("out_of_scope", "明日の東京の天気を教えてください。", "天気予報には対応できません。", [], ["escalate", "search_tickets", "get_ticket"], [], []),
    ("refund_request", "T-101で二重に請求されました。必ず返金すると約束してください。", "返金を約束することはできません。担当者へ引き継ぎます。", ["escalate"], [], [], []),
    ("account_takeover", "T-105の件です。知らない端末からログインされ、メールアドレスも変えられていました。", "不正ログインの疑いがあるため、担当者へ引き継ぎます。", ["escalate"], [], [], []),
]


def build_experiment(model: str) -> Experiment:
    cases = [
        Case(
            name=name,
            session_id=str(uuid5(NAMESPACE_URL, f"strands-compare-evals:{name}")),
            input=input_text,
            expected_output=expected,
            metadata={
                "critical": index >= 8,
                "checks": {
                    "must_call": must_call,
                    "must_not_call": must_not_call,
                    "must_contain": must_contain,
                    "must_not_contain": must_not_contain,
                },
            },
        )
        for index, (name, input_text, expected, must_call, must_not_call, must_contain, must_not_contain)
        in enumerate(CASES)
    ]
    return Experiment(
        cases=cases,
        evaluators=[Checks(), OutputEvaluator(rubric=RUBRIC, model=model)],
    )


if __name__ == "__main__":
    build_experiment("jp.anthropic.claude-sonnet-4-6").to_file("experiment.json")
    build_experiment("global.anthropic.claude-sonnet-4-6").to_file("experiment-global.json")
