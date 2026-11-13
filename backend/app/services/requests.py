"""端末の状態と、同名の申請・参加申請。"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Device, NameRequest
from app.schemas import DeviceStateOut


def device_state(db: Session, device: Device | None) -> DeviceStateOut:
    """端末の状態を判定する。

    判定の順は data-model.md の「端末の状態」のとおり。確認待ちと却下では、
    既存の利用者の情報を返さない(FR-030)。

    Args:
        db: DB の Session。
        device: Cookie から見つけた有効な端末。Cookie がない、一致しない、または
            有効期間を過ぎた場合は None。

    Returns:
        端末の状態。
    """
    if device is None:
        return DeviceStateOut(state="none")
    if device.resident is not None:
        return DeviceStateOut(state="registered", name=device.resident.name)

    statuses = set(
        db.scalars(
            select(NameRequest.status).where(
                NameRequest.device_id == device.id,
                # 確認済みの却下は、案内を出し終えているので除く
                (NameRequest.status == "pending")
                | ((NameRequest.status == "rejected") & NameRequest.acknowledged_at.is_(None)),
            )
        )
    )
    if "pending" in statuses:
        return DeviceStateOut(state="pending")
    entry_token = device.last_entry.entry_token
    if "rejected" in statuses:
        # 新しく入力すると以前の却下は確認済みになるので(services/entries.py)、
        # ここに残っているのは最新の申請の却下だけである
        return DeviceStateOut(state="rejected", entry_token=entry_token)
    return DeviceStateOut(state="unregistered", entry_token=entry_token)
