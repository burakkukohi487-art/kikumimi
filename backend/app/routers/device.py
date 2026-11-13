"""利用者の端末の記憶(FR-019〜021)。"""

from fastapi import APIRouter, Request, Response

from app import clock
from app.deps import DEVICE_COOKIE, CurrentDevice, Db, find_device, set_device_cookie
from app.schemas import DeviceStateOut, EntryTokenOut
from app.services.requests import device_state

router = APIRouter(prefix="/api/device", tags=["device"])


@router.get("", response_model_exclude_none=True)
def get_device(request: Request, db: Db) -> DeviceStateOut:
    """端末の状態を返す。

    画面の振り分けに使うので、端末がなくてもエラーにせず `none` を返す。
    """
    return device_state(db, find_device(request, db))


@router.post("/touch", status_code=204)
def touch(device: CurrentDevice, request: Request, response: Response, db: Db) -> None:
    """Cookie の期限を延長する。利用者画面を開くたびに呼ぶ(R5)。

    Server Component からは Cookie を更新できないので、画面から呼ぶ API にしている。
    端末の有効期間(`expires_at`)は変えず、Cookie もそれを超えて延長しない(FR-019)。
    """
    device.last_seen_at = clock.utcnow()
    db.commit()
    set_device_cookie(response, request.cookies[DEVICE_COOKIE], device)


@router.post("/switch")
def switch(device: CurrentDevice, db: Db) -> EntryTokenOut:
    """端末の登録を解除する(FR-021)。

    利用者の登録は消さない。別の端末から同じ名前で戻れるようにするためである。
    Cookie も残し、同じ入口の入力画面へ戻せるようにする。登録がなくても 200 を返す。
    """
    device.resident_id = None
    db.commit()
    return EntryTokenOut(entry_token=device.last_entry.entry_token)
