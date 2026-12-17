"""体調の記録(005 US1、FR-001〜006、FR-019、FR-031、FR-033)。"""

import unicodedata
import uuid
from collections.abc import Callable
from datetime import datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import CareGroup, HealthCheck, HealthQuestionSet, Resident
from tests.conftest import Factory, FrozenClock

QUESTIONS = "/api/device/health-questions"
CHECKS = "/api/device/health-checks"
HOME = "/api/device/home"

# 版2として足す質問。答えている途中の変更を再現するため
PAIN_QUESTIONS = [
    {
        "text": "痛いところは",
        "choices": [{"text": "ない", "negative": False}, {"text": "ある", "negative": True}],
    }
]


@pytest.fixture
def group(factory: Factory) -> CareGroup:
    return factory.group(factory.admin())


@pytest.fixture
def resident(factory: Factory, group: CareGroup) -> Resident:
    return factory.resident(group, "たろう")


@pytest.fixture
def device(
    factory: Factory, new_client: Callable[[], TestClient], group: CareGroup, resident: Resident
) -> TestClient:
    return factory.use_device(new_client(), factory.device(group, resident))


def body(
    question_set_id: str,
    answers: list[int],
    *,
    submission_id: str | None = None,
    **extra: object,
) -> dict:
    return {
        "submission_id": submission_id or str(uuid.uuid4()),
        "question_set_id": question_set_id,
        "answers": answers,
        **extra,
    }


def current_set_id(device: TestClient) -> str:
    return device.get(QUESTIONS).json()["question_set_id"]


def count(db: Session) -> int:
    return db.scalar(select(func.count()).select_from(HealthCheck))


def stored(db: Session, check_id: str) -> HealthCheck:
    return db.scalars(select(HealthCheck).where(HealthCheck.id == check_id)).one()


def add_version(db: Session, group: CareGroup, version: int, questions: list[dict]) -> str:
    """質問の版を DB に直接足す。質問の変更の API は US5 で作るため。"""
    question_set = HealthQuestionSet(group_id=group.id, version=version, questions=questions)
    db.add(question_set)
    db.commit()
    return question_set.id


class TestQuestions:
    def test_returns_current_questions_without_negative_flags(
        self, device: TestClient, db: Session, group: CareGroup
    ) -> None:
        response = device.get(QUESTIONS)

        assert response.status_code == 200
        data = response.json()
        version1 = db.scalars(
            select(HealthQuestionSet.id).where(HealthQuestionSet.group_id == group.id)
        ).one()
        assert data == {
            "question_set_id": version1,
            "questions": [
                {"text": "体の調子", "choices": ["げんき", "ふつう", "つらい"]},
                {"text": "よく眠れましたか", "choices": ["よく眠れた", "ふつう", "眠れなかった"]},
                {"text": "食欲はありますか", "choices": ["ある", "ふつう", "ない"]},
            ],
        }
        # どの答えがマイナスかを端末に知らせない(research R3)
        assert "negative" not in response.text

    def test_returns_the_latest_version(
        self, device: TestClient, db: Session, group: CareGroup
    ) -> None:
        newer = add_version(
            db,
            group,
            2,
            PAIN_QUESTIONS,
        )
        data = device.get(QUESTIONS).json()
        assert data["question_set_id"] == newer
        assert data["questions"] == [{"text": "痛いところは", "choices": ["ない", "ある"]}]

    def test_each_group_has_its_own_questions(
        self,
        factory: Factory,
        new_client: Callable[[], TestClient],
        device: TestClient,
    ) -> None:
        other = factory.group(factory.admin(), name="よそのグループ")
        other_device = factory.use_device(
            new_client(), factory.device(other, factory.resident(other, "はなこ"))
        )
        assert current_set_id(device) != current_set_id(other_device)


class TestCreate:
    def test_saves_with_copied_words_and_unconfirmed(
        self, device: TestClient, db: Session, resident: Resident
    ) -> None:
        set_id = current_set_id(device)
        response = device.post(CHECKS, json=body(set_id, [2, 1, 0]))

        assert response.status_code == 201
        data = response.json()
        assert data == {"id": data["id"], "has_negative": True}
        check = stored(db, data["id"])
        assert check.resident_id == resident.id
        assert check.group_id == resident.group_id
        assert check.question_set_id == set_id
        # 送った時点の言葉とマイナスかどうかを版から写す(FR-031)
        assert check.answers == [
            {"question": "体の調子", "answer": "つらい", "negative": True},
            {"question": "よく眠れましたか", "answer": "ふつう", "negative": False},
            {"question": "食欲はありますか", "answer": "ある", "negative": False},
        ]
        assert check.has_negative is True
        assert check.note is None
        assert check.confirmed_at is None
        assert check.confirmed_by is None

    def test_record_without_negative_answers_is_also_unconfirmed(
        self, device: TestClient, db: Session
    ) -> None:
        # マイナスの答えがなくても、すべての記録を職員に届ける(FR-006)
        response = device.post(CHECKS, json=body(current_set_id(device), [0, 0, 0]))

        assert response.status_code == 201
        assert response.json()["has_negative"] is False
        check = stored(db, response.json()["id"])
        assert check.has_negative is False
        assert check.confirmed_at is None

    @pytest.mark.parametrize(
        "answers",
        [
            [0, 0],  # 足りない
            [0, 0, 0, 0],  # 多い
            [],
            [0, 0, 3],  # 範囲外
            [0, -1, 0],
            [0, 0, "0"],
            [0, 0, 1.5],
            [0, 0, True],
        ],
    )
    def test_answers_must_match_the_questions(
        self, device: TestClient, db: Session, answers: list
    ) -> None:
        response = device.post(CHECKS, json=body(current_set_id(device), answers))
        assert response.status_code == 422
        assert response.json() == {"error": {"code": "validation_error"}}
        assert count(db) == 0

    def test_question_set_of_another_group_is_rejected(
        self,
        factory: Factory,
        new_client: Callable[[], TestClient],
        device: TestClient,
        db: Session,
    ) -> None:
        other = factory.group(factory.admin(), name="よそのグループ")
        other_device = factory.use_device(
            new_client(), factory.device(other, factory.resident(other, "はなこ"))
        )
        missing = "00000000-0000-4000-8000-000000000000"
        for set_id in (current_set_id(other_device), missing, "not-a-uuid"):
            response = device.post(CHECKS, json=body(set_id, [0, 0, 0]))
            assert response.status_code == 422, set_id
            assert response.json() == {"error": {"code": "validation_error"}}
        assert count(db) == 0

    def test_older_version_of_own_group_is_accepted(
        self, device: TestClient, db: Session, group: CareGroup
    ) -> None:
        # 答えている途中で質問が変わっても、見ていた版で保存する(spec の Edge Cases)
        old = current_set_id(device)
        add_version(
            db,
            group,
            2,
            PAIN_QUESTIONS,
        )

        response = device.post(CHECKS, json=body(old, [0, 2, 0]))

        assert response.status_code == 201
        check = stored(db, response.json()["id"])
        assert check.question_set_id == old
        assert [a["question"] for a in check.answers] == [
            "体の調子",
            "よく眠れましたか",
            "食欲はありますか",
        ]
        assert check.has_negative is True

    def test_submission_id_must_be_a_uuid(self, device: TestClient, db: Session) -> None:
        response = device.post(
            CHECKS, json=body(current_set_id(device), [0, 0, 0], submission_id="abc")
        )
        assert response.status_code == 422
        assert count(db) == 0

    def test_unknown_fields_are_rejected(self, device: TestClient, db: Session) -> None:
        # マイナスかどうかを端末から送らせない(research R3)
        response = device.post(
            CHECKS, json=body(current_set_id(device), [0, 0, 0], has_negative=False)
        )
        assert response.status_code == 422
        assert count(db) == 0

    def test_two_records_on_the_same_day_are_both_saved(
        self, device: TestClient, db: Session
    ) -> None:
        # 1日に何度でも記録できる(FR-005)
        set_id = current_set_id(device)
        first = device.post(CHECKS, json=body(set_id, [0, 0, 0]))
        second = device.post(CHECKS, json=body(set_id, [2, 0, 0]))

        assert first.status_code == second.status_code == 201
        assert first.json()["id"] != second.json()["id"]
        assert count(db) == 2


class TestNote:
    @pytest.mark.parametrize(
        ("note", "expected"),
        [
            ("きのうは孫が来ました", "きのうは孫が来ました"),
            # 前後の空白(全角を含む)を除く
            ("　 腰が痛いです \n", "腰が痛いです"),
            # 濁点が分かれた形は合成済みの形にそろえる
            (unicodedata.normalize("NFD", "ごはんがおいしい"), "ごはんがおいしい"),
            # 空白だけ、空、null は「書かなかった」
            ("　 \n", None),
            ("", None),
            (None, None),
        ],
    )
    def test_note_is_normalized(
        self, device: TestClient, db: Session, note: str | None, expected: str | None
    ) -> None:
        response = device.post(CHECKS, json=body(current_set_id(device), [0, 0, 0], note=note))
        assert response.status_code == 201
        assert stored(db, response.json()["id"]).note == expected

    def test_note_can_be_omitted(self, device: TestClient, db: Session) -> None:
        response = device.post(CHECKS, json=body(current_set_id(device), [0, 0, 0]))
        assert response.status_code == 201
        assert stored(db, response.json()["id"]).note is None

    @pytest.mark.parametrize(
        ("note", "status"),
        [
            ("あ" * 200, 201),
            ("あ" * 201, 422),
            # 文字(コードポイント)で数える。UTF-16 では400単位になる絵文字も200文字
            ("😀" * 200, 201),
            # 前後の空白は数えない
            ("  " + "あ" * 200 + "  ", 201),
            (unicodedata.normalize("NFD", "が" * 200), 201),
        ],
    )
    def test_note_is_up_to_200_characters(
        self, device: TestClient, db: Session, note: str, status: int
    ) -> None:
        # FR-033
        response = device.post(CHECKS, json=body(current_set_id(device), [0, 0, 0], note=note))
        assert response.status_code == status
        assert count(db) == (1 if status == 201 else 0)


class TestResend:
    def test_same_submission_returns_the_first_record(
        self, device: TestClient, db: Session
    ) -> None:
        # 通信の再送やボタンの連打でも1回分だけ保存する(FR-019、research R4)
        set_id = current_set_id(device)
        submission_id = str(uuid.uuid4())
        first = device.post(
            CHECKS, json=body(set_id, [2, 0, 0], submission_id=submission_id, note="はじめ")
        )
        # 本文が違っても、最初の内容のまま返す
        second = device.post(
            CHECKS, json=body(set_id, [0, 0, 0], submission_id=submission_id, note="あと")
        )

        assert first.status_code == 201
        assert second.status_code == 200
        assert second.json() == first.json() == {"id": first.json()["id"], "has_negative": True}
        assert count(db) == 1
        assert stored(db, first.json()["id"]).note == "はじめ"

    def test_same_submission_id_of_another_resident_is_a_new_record(
        self,
        factory: Factory,
        new_client: Callable[[], TestClient],
        device: TestClient,
        group: CareGroup,
        db: Session,
    ) -> None:
        # UNIQUE は利用者ごとなので、別の利用者の送信とは混ざらない
        other = factory.use_device(
            new_client(), factory.device(group, factory.resident(group, "はなこ"))
        )
        set_id = current_set_id(device)
        submission_id = str(uuid.uuid4())
        first = device.post(CHECKS, json=body(set_id, [0, 0, 0], submission_id=submission_id))
        second = other.post(CHECKS, json=body(set_id, [0, 0, 0], submission_id=submission_id))

        assert first.status_code == second.status_code == 201
        assert first.json()["id"] != second.json()["id"]
        assert count(db) == 2


class TestCheckedToday:
    def test_nothing_recorded_yet(self, device: TestClient) -> None:
        response = device.get(HOME)
        assert response.status_code == 200
        assert response.json() == {"checked_today": False, "wishes": []}

    def test_recorded_today(self, device: TestClient) -> None:
        device.post(CHECKS, json=body(current_set_id(device), [0, 0, 0]))
        assert device.get(HOME).json()["checked_today"] is True

    def test_day_changes_at_japan_midnight(
        self, device: TestClient, frozen_clock: FrozenClock
    ) -> None:
        # 日本時間の 12/9 23:59:59(UTC 14:59:59)に記録する
        frozen_clock.set(datetime(2026, 12, 9, 14, 59, 59))
        set_id = current_set_id(device)
        device.post(CHECKS, json=body(set_id, [0, 0, 0]))
        assert device.get(HOME).json()["checked_today"] is True

        # 日本時間の 12/10 0:00 になると、前日の記録は今日の分ではない(research R6)
        frozen_clock.set(datetime(2026, 12, 9, 15, 0, 0))
        assert device.get(HOME).json()["checked_today"] is False

        # 0:00 ちょうどの記録は今日の分
        device.post(CHECKS, json=body(set_id, [0, 0, 0]))
        assert device.get(HOME).json()["checked_today"] is True

        # UTC の日付が変わっても、日本時間では同じ日のまま
        frozen_clock.set(datetime(2026, 12, 10, 1, 0, 0))
        assert device.get(HOME).json()["checked_today"] is True

    def test_records_of_others_do_not_count(
        self,
        factory: Factory,
        device: TestClient,
        group: CareGroup,
    ) -> None:
        factory.health_check(factory.resident(group, "はなこ"))
        assert device.get(HOME).json()["checked_today"] is False
