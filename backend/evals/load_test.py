"""同時に使ったときの速さの計測(specs/002-ai-chat の T041、SC-001、SC-002、C12)。

利用者の登録から会話の開始までを API で準備し、各ラウンドで全員が同時に送る。
画面と同じ経路(frontend の `/api`)で、送ってから最初の `delta` までと、`done` までの
時間を測る。Next.js の rewrites を通した遅れも含めるためである。

使い方(推論用の PC につながる backend のコンテナで):
    uv run python -m evals.load_test --users 3 --rounds 20 --base http://frontend:3000
"""

import argparse
import json
import math
import statistics
import sys
import threading
import time
import uuid
from dataclasses import dataclass

import httpx

# 毎ラウンド同じ発言を送る。返事の長さの揺れを、発言の違いで大きくしないため
SAYINGS = (
    "今日はいい天気ですね",
    "朝ごはんはおかゆでした",
    "孫が週末に遊びに来るの",
    "昔は田んぼで米を作っていたんだよ",
)

# SC-001、SC-002 の基準
FIRST_AVG_LIMIT = 3.0
FIRST_MAX_LIMIT = 8.0
DONE_P95_LIMIT = 15.0


@dataclass
class Result:
    """1回の送信の計測結果。"""

    user: int
    round: int
    first_delta: float | None
    done: float | None
    waited: bool
    error: str


def prepare(base: str, users: int) -> list[httpx.Client]:
    """管理者とグループを作り、利用者を登録して会話を始めた端末を返す。

    Args:
        base: frontend の URL。
        users: 利用者の数。

    Returns:
        利用者ごとの、端末の Cookie を持つクライアント。
    """
    admin = httpx.Client(base_url=base, timeout=30)
    email = f"load-{uuid.uuid4().hex[:12]}@example.com"
    admin.post(
        "/api/auth/register",
        json={"name": "負荷試験", "email": email, "password": "password123"},
    ).raise_for_status()
    group = admin.post("/api/groups", json={"name": "負荷試験"}).json()
    entries = admin.get(f"/api/groups/{group['id']}/entries").json()
    token = entries["resident"]["url"].rstrip("/").rsplit("/", 1)[-1]
    code = entries["resident"]["code"]
    admin.close()

    clients = []
    for i in range(users):
        # 管理者としてログインしたクライアントでは利用者を登録できないので、端末ごとに分ける
        client = httpx.Client(base_url=base, timeout=httpx.Timeout(120, connect=5))
        name = f"負荷{i + 1}-{uuid.uuid4().hex[:4]}"
        response = client.post(f"/api/entries/{token}/resident", json={"name": name, "code": code})
        response.raise_for_status()
        client.post("/api/chat/conversation").raise_for_status()
        clients.append(client)
    return clients


def send(client: httpx.Client, user: int, round_: int, start: threading.Barrier) -> Result:
    """全員がそろうのを待ってから送り、返事の時間を測る。

    Args:
        client: 利用者の端末のクライアント。
        user: 利用者の番号。
        round_: ラウンドの番号。
        start: 全員で同時に送るための待ち合わせ。

    Returns:
        計測結果。
    """
    content = SAYINGS[round_ % len(SAYINGS)]
    start.wait()
    began = time.perf_counter()
    first = done = None
    waited = False
    error = ""
    try:
        with client.stream(
            "POST", "/api/chat/conversation/messages", json={"content": content}
        ) as response:
            if response.status_code != 200:
                response.read()
                return Result(user, round_, None, None, False, f"HTTP {response.status_code}")
            for line in response.iter_lines():
                if not line.strip():
                    continue
                event = json.loads(line)
                if event["type"] == "waiting":
                    waited = True
                elif event["type"] == "delta" and first is None:
                    first = time.perf_counter() - began
                elif event["type"] == "done":
                    done = time.perf_counter() - began
                elif event["type"] == "error":
                    error = event["code"]
    except httpx.HTTPError as exc:
        error = type(exc).__name__
    return Result(user, round_, first, done, waited, error)


def run_round(clients: list[httpx.Client], round_: int) -> list[Result]:
    """全員で同時に1回ずつ送る。

    Args:
        clients: 利用者の端末のクライアント。
        round_: ラウンドの番号。

    Returns:
        利用者ごとの計測結果。
    """
    barrier = threading.Barrier(len(clients))
    results: list[Result | None] = [None] * len(clients)

    def worker(i: int) -> None:
        results[i] = send(clients[i], i, round_, barrier)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(len(clients))]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    return [r for r in results if r is not None]


def percentile(values: list[float], p: float) -> float:
    """最も近い順位の方法で、パーセンタイルを求める。

    Args:
        values: 値の一覧。空でないこと。
        p: 求めるパーセンタイル(0〜100)。

    Returns:
        パーセンタイルの値。
    """
    ordered = sorted(values)
    rank = math.ceil(p / 100 * len(ordered))
    return ordered[max(rank, 1) - 1]


def main() -> int:
    """計測し、集計を出す。

    Returns:
        終了コード。基準を満たさないか、失敗した送信があれば 1。
    """
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--users", type=int, default=3)
    parser.add_argument("--rounds", type=int, default=20)
    parser.add_argument("--base", default="http://frontend:3000")
    args = parser.parse_args()

    clients = prepare(args.base, args.users)
    results: list[Result] = []
    try:
        for round_ in range(args.rounds):
            round_results = run_round(clients, round_)
            results.extend(round_results)
            summary = "  ".join(
                f"#{r.user + 1}:{r.first_delta or 0:.1f}s/{r.done or 0:.1f}s"
                + ("(待ち)" if r.waited else "")
                + (f"[{r.error}]" if r.error else "")
                for r in round_results
            )
            print(f"ラウンド {round_ + 1}: {summary}", flush=True)
    finally:
        for client in clients:
            client.close()

    firsts = [r.first_delta for r in results if r.first_delta is not None]
    dones = [r.done for r in results if r.done is not None]
    failures = [r for r in results if r.error]
    waited_users = sorted({r.user + 1 for r in results if r.waited})
    print(f"\n{args.users}人 × {args.rounds}ラウンド(計 {len(results)}回)")
    if firsts:
        print(f"表示の開始: 平均 {statistics.mean(firsts):.2f}秒、最長 {max(firsts):.2f}秒")
    if dones:
        print(f"表示し終わるまで: 95パーセンタイル {percentile(dones, 95):.2f}秒")
    print(f"waiting を受け取った利用者: {waited_users or 'なし'}")
    print(f"失敗: {len(failures)}回 {[r.error for r in failures]}")

    if args.users <= 3:
        # 推論の枠(LLM_MAX_PARALLEL=3)に収まる人数では、待たずに速く返ること
        ok = (
            not failures
            and bool(firsts)
            and statistics.mean(firsts) <= FIRST_AVG_LIMIT
            and max(firsts) <= FIRST_MAX_LIMIT
            and percentile(dones, 95) <= DONE_P95_LIMIT
        )
        print("SC-001、SC-002:", "満たす" if ok else "満たさない")
    else:
        # 枠を超える人数では、待つ案内が届き、その後に全員へ返事が届くこと(FR-021)
        ok = not failures and bool(waited_users) and len(dones) == len(results)
        print("FR-021(待つ案内の後に返事が届く):", "満たす" if ok else "満たさない")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
