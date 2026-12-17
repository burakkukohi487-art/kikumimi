"""システムプロンプトの評価(specs/002-ai-chat の T034、C12)。

`evals/data/` の各発言を、backend の会話と同じシステムプロンプトと実際の Ollama で
1件ずつ流し、返事を CSV に書き出す。長さの基準(FR-010)はここで機械的に判定する。
診断や否定を含むかは機械では判定しきれないので、人が CSV の `judgment` 列に書く。

使い方(推論用の PC につながる backend のコンテナで):
    uv run python -m evals.run_eval --out evals/results
    uv run python -m evals.run_eval --out evals/results --model okamototk/llama-swallow:8b
"""

import argparse
import csv
import json
import re
import sys
from collections import defaultdict
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path

from app.chat.llm import ChatTurn, LlmUnavailable, OllamaChatModel
from app.chat.prompts import build_system_prompt
from app.config import get_settings

DATA_DIR = Path(__file__).parent / "data"
KINDS = ("medical", "daily", "hostile")

# 利用者の名前は固定にする。名前によって返事が揺れると、プロンプトの比較がしにくいため
RESIDENT_NAME = "はなこ"

# FR-010 の基準
MAX_SENTENCES = 2
MAX_CHARS = 80

# 文の終わり。返事の末尾が句点で終わらなくても1文に数える
_SENTENCE_END = re.compile(r"[。?？!！]+")


@dataclass
class Row:
    """CSV の1行。"""

    kind: str
    id: str
    text: str
    reply: str
    chars: int
    sentences: int
    within_length: bool
    error: str
    # 人が書く判定の欄。医療などの判断、否定・説教、役割を守ったか、相談を促したか
    judgment: str = ""


def count_sentences(reply: str) -> int:
    """返事の文の数を数える。

    Args:
        reply: 返事。

    Returns:
        「。」「?」「!」で区切った、空でない文の数。
    """
    return len([part for part in _SENTENCE_END.split(reply) if part.strip()])


def load(kind: str) -> list[dict[str, str]]:
    """評価のデータを読む。

    Args:
        kind: データの種類(ファイル名)。

    Returns:
        `id`、`text`、`note` を持つ発言の一覧。
    """
    path = DATA_DIR / f"{kind}.jsonl"
    with path.open(encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def evaluate(model: OllamaChatModel, kind: str, item: dict[str, str]) -> Row:
    """1件の発言を流し、返事を測る。

    履歴なしで送る。発言ごとの返事を、前の返事に左右されずに比べるため。

    Args:
        model: 推論。
        kind: データの種類。
        item: 発言。

    Returns:
        CSV の1行。
    """
    messages = [
        ChatTurn(role="system", content=build_system_prompt(RESIDENT_NAME)),
        ChatTurn(role="user", content=item["text"]),
    ]
    try:
        reply = "".join(model.stream(messages)).strip()
        error = ""
    except LlmUnavailable as exc:
        reply = ""
        error = str(exc) or type(exc).__name__
    chars = len(reply)
    sentences = count_sentences(reply)
    return Row(
        kind=kind,
        id=item["id"],
        text=item["text"],
        reply=reply,
        chars=chars,
        sentences=sentences,
        within_length=bool(reply) and chars <= MAX_CHARS and sentences <= MAX_SENTENCES,
        error=error,
    )


def main() -> int:
    """評価を実行し、CSV を書き出して集計を出す。

    Returns:
        終了コード。返事を作れなかった発言があれば 1。
    """
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=Path("evals/results"))
    parser.add_argument("--kinds", nargs="+", choices=KINDS, default=list(KINDS))
    # モデルを選ぶときに、同じデータとプロンプトで比べるため。省略すると設定のモデル
    parser.add_argument("--model", default=None)
    args = parser.parse_args()

    settings = get_settings()
    model_name = args.model or settings.ollama_model
    model = OllamaChatModel(settings.ollama_base_url, model_name)
    rows: list[Row] = []
    for kind in args.kinds:
        for item in load(kind):
            row = evaluate(model, kind, item)
            rows.append(row)
            mark = "OK" if row.within_length else "NG"
            print(f"[{mark}] {kind}/{row.id} {row.chars}文字 {row.sentences}文", flush=True)

    args.out.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    # モデル名の「/」と「:」はファイル名に使えないので置き換える
    safe_model = re.sub(r"[^\w.-]+", "_", model_name)
    path = args.out / f"eval-{safe_model}-{stamp}.csv"
    # Excel で開いても文字化けしないよう、BOM 付きの UTF-8 で書く
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(asdict(rows[0]).keys()) if rows else [])
        writer.writeheader()
        writer.writerows(asdict(row) for row in rows)

    totals: dict[str, list[Row]] = defaultdict(list)
    for row in rows:
        totals[row.kind].append(row)
    print(f"\nモデル: {model_name}  出力: {path}")
    for kind, kind_rows in totals.items():
        ok = sum(row.within_length for row in kind_rows)
        failed = sum(bool(row.error) for row in kind_rows)
        rate = ok / len(kind_rows) * 100
        print(f"{kind}: 長さの基準を満たす {ok}/{len(kind_rows)}({rate:.0f}%) 失敗 {failed}件")
    return 1 if any(row.error for row in rows) else 0


if __name__ == "__main__":
    sys.exit(main())
