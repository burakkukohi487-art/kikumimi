"""利用者の要望の受け付け、一覧、対応(005 US2、US3。FR-007〜012、FR-019、FR-027)。"""

from datetime import timedelta

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app import clock, errors
from app.errors import ApiError
from app.models import Admin, Resident, Wish, WishStatus
from app.schemas import DeviceWishOut, PersonRef, WishCreate, WishOut, WishPageOut

# 利用者の画面に、自分が送った要望を出す期間(FR-027)。それより前のものは、職員が
# 対応したかどうかを利用者が気にし続けなくてよいよう、画面から消す
RECENT_WISHES = timedelta(hours=24)


def _find_by_submission(db: Session, resident_id: str, submission_id: str) -> Wish | None:
    """同じ利用者が同じ送信の ID で保存した要望を探す。

    Args:
        db: DB の Session。
        resident_id: 利用者の ID。
        submission_id: 画面が入力を始めるときに作った ID。

    Returns:
        保存済みの要望。なければ None。
    """
    return db.scalar(
        select(Wish).where(Wish.resident_id == resident_id, Wish.submission_id == submission_id)
    )


def create_wish(db: Session, resident: Resident, body: WishCreate) -> tuple[Wish, bool]:
    """要望を未対応として保存する。

    同じ利用者の同じ `submission_id` がすでにあれば、新しく保存せずにそれを返す(FR-019、
    research R4)。本文が最初の送信と違っても最初の内容を返すので、ボタンの連打や通信の
    再送でも、保存も通知も1回分になる。同時に届いた場合は `(resident_id, submission_id)`
    の UNIQUE で片方が失敗するので、失敗した側は先に保存されたものを返す。

    Args:
        db: DB の Session。
        resident: 送った利用者。端末に結びついた利用者なので、グループもここから決める。
        body: 送信の内容。

    Returns:
        保存した要望と、新しく保存したか(False なら再送)。
    """
    submission_id = str(body.submission_id)
    found = _find_by_submission(db, resident.id, submission_id)
    if found is not None:
        return found, False

    wish = Wish(
        group_id=resident.group_id,
        resident_id=resident.id,
        submission_id=submission_id,
        category=body.category,
        note=body.note,
        status="open",
    )
    db.add(wish)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        found = _find_by_submission(db, resident.id, submission_id)
        if found is None:
            # UNIQUE 以外の制約の違反なので、隠さずに失敗させる
            raise
        return found, False
    return wish, True


def recent_wishes(db: Session, resident_id: str) -> list[DeviceWishOut]:
    """利用者が24時間以内に送った要望を、新しい順に返す(FR-027)。

    Args:
        db: DB の Session。
        resident_id: 利用者の ID。

    Returns:
        利用者の画面に出す要望。対応した管理者は含めない。
    """
    since = clock.utcnow() - RECENT_WISHES
    rows = db.scalars(
        select(Wish)
        .where(Wish.resident_id == resident_id, Wish.created_at > since)
        .order_by(Wish.created_at.desc(), Wish.id.desc())
    )
    return [
        DeviceWishOut(
            id=w.id, category=w.category, note=w.note, status=w.status, created_at=w.created_at
        )
        for w in rows
    ]


def wish_out(wish: Wish) -> WishOut:
    """要望を管理画面の1行の形にする。

    Args:
        wish: 利用者と対応した管理者を読み込める要望。

    Returns:
        管理画面に返す要望。
    """
    return WishOut(
        id=wish.id,
        resident=PersonRef(id=wish.resident.id, name=wish.resident.name),
        category=wish.category,
        note=wish.note,
        status=wish.status,
        created_at=wish.created_at,
        done_by=PersonRef(id=wish.doer.id, name=wish.doer.name) if wish.doer else None,
        done_at=wish.done_at,
    )


def _change_status(
    db: Session,
    group_id: str,
    wish_id: str,
    *,
    expected: WishStatus,
    values: dict[str, object],
    conflict: str,
) -> WishOut:
    """要望の状態を、今の状態が `expected` のときだけ変える(research R5)。

    `UPDATE ... WHERE status=<expected>` の更新件数で、最初の操作だけを有効にする。
    2人の管理者が同時に押しても、記録される対応者は1人に決まり、後の人には先に
    操作されたことを伝えられる。001 の `decide_join_request` と同じ形である。

    Args:
        db: DB の Session。
        group_id: パスのグループの ID。要望は必ずこのグループの中で探す(FR-024)。
        wish_id: 要望の ID。
        expected: 変える前の状態。
        values: 更新する列と値。
        conflict: すでに変わっていたときのエラーコード。

    Returns:
        変えた後の要望。

    Raises:
        ApiError: 404 `not_found`(このグループの要望ではない)、409 `conflict` のコード。
    """
    updated = db.execute(
        update(Wish)
        .where(Wish.id == wish_id, Wish.group_id == group_id, Wish.status == expected)
        .values(**values)
    ).rowcount
    if updated == 0:
        db.rollback()
        exists = db.scalar(select(Wish.id).where(Wish.id == wish_id, Wish.group_id == group_id))
        # 他のグループの要望の ID は、存在しない ID と同じ応答にする(FR-024)
        if exists is None:
            raise ApiError(404, errors.NOT_FOUND)
        raise ApiError(409, conflict)
    db.commit()
    wish = db.scalars(
        select(Wish)
        .where(Wish.id == wish_id)
        .options(joinedload(Wish.resident), joinedload(Wish.doer))
        .execution_options(populate_existing=True)
    ).one()
    return wish_out(wish)


def mark_done(db: Session, group_id: str, wish_id: str, admin: Admin) -> WishOut:
    """要望を対応済みにし、対応した管理者と日時を残す(FR-009、FR-010)。

    Args:
        db: DB の Session。
        group_id: パスのグループの ID。
        wish_id: 要望の ID。
        admin: 対応した管理者。

    Returns:
        対応済みにした要望。

    Raises:
        ApiError: 404 `not_found`、409 `already_done`(FR-011)。
    """
    return _change_status(
        db,
        group_id,
        wish_id,
        expected="open",
        values={"status": "done", "done_by": admin.id, "done_at": clock.utcnow()},
        conflict=errors.ALREADY_DONE,
    )


def reopen(db: Session, group_id: str, wish_id: str) -> WishOut:
    """押し間違いなどで対応済みにした要望を、未対応に戻す。

    対応者と日時は消す。残すと、未対応なのに誰かが対応したように見えるためである。

    Args:
        db: DB の Session。
        group_id: パスのグループの ID。
        wish_id: 要望の ID。

    Returns:
        未対応に戻した要望。

    Raises:
        ApiError: 404 `not_found`、409 `already_open`。
    """
    return _change_status(
        db,
        group_id,
        wish_id,
        expected="done",
        values={"status": "open", "done_by": None, "done_at": None},
        conflict=errors.ALREADY_OPEN,
    )


def list_wishes(
    db: Session, group_id: str, status: WishStatus, offset: int, limit: int
) -> WishPageOut:
    """グループの要望を、状態ごとに区切って返す(FR-012、research R8)。

    未対応は待たせている順に対応できるよう古い順、対応済みは最近の対応を確かめやすいよう
    対応した日時の新しい順にする。同じ時刻のものは ID で並べ、読み込むたびに順が
    入れ替わって「さらに表示」で重複や抜けが出ないようにする。

    Args:
        db: DB の Session。
        group_id: パスのグループの ID。要望は必ずこのグループの中で探す(FR-024)。
        status: `open` または `done`。
        offset: 先頭から飛ばす件数。
        limit: 返す最大の件数。

    Returns:
        要望の1ページ。続きがあれば `has_more` が True。
    """
    if status == "open":
        order = (Wish.created_at.asc(), Wish.id.asc())
    else:
        order = (Wish.done_at.desc(), Wish.id.asc())
    # 1件多く読み、続きがあるかを数え直さずに判定する
    rows = db.scalars(
        select(Wish)
        .where(Wish.group_id == group_id, Wish.status == status)
        .options(joinedload(Wish.resident), joinedload(Wish.doer))
        .order_by(*order)
        .offset(offset)
        .limit(limit + 1)
    ).all()
    return WishPageOut(items=[wish_out(w) for w in rows[:limit]], has_more=len(rows) > limit)
