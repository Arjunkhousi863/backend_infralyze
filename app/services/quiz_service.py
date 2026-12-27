import secrets
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set

from fastapi import HTTPException, status

from app.core.supabase import get_supabase_admin
from app.schemas.quiz import (
    QuizAnswerKeyItem,
    QuizAttemptSummary,
    QuizPublicQuestion,
    QuizQuestionAdminResponse,
    QuizQuestionCreateRequest,
    QuizQuestionDeleteResponse,
    QuizQuestionUpdateRequest,
    QuizResultResponse,
    QuizScoreResponse,
    QuizSettingsResponse,
    QuizSettingsUpdateRequest,
    QuizStartResponse,
    QuizSubmitRequest,
)


def _parse_dt(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    return datetime.fromisoformat(str(value).replace("Z", "+00:00"))


def _to_admin_question(row: Dict[str, Any]) -> QuizQuestionAdminResponse:
    return QuizQuestionAdminResponse(
        id=str(row["id"]),
        question=row["question"],
        options=list(row.get("options") or []),
        correct_option=int(row["correct_option"]),
        explanation=row.get("explanation"),
        reference=row.get("reference"),
        sort_order=int(row.get("sort_order") or 0),
        created_at=_parse_dt(row["created_at"]),
    )


def _to_public_question(row: Dict[str, Any]) -> QuizPublicQuestion:
    return QuizPublicQuestion(
        id=str(row["id"]),
        question=row["question"],
        options=list(row.get("options") or []),
    )


_RNG = secrets.SystemRandom()
_QUESTION_ID_PAGE_SIZE = 1000
_RECENT_ATTEMPT_LOOKBACK = 80


def _as_id_list(values: Optional[Iterable[Any]]) -> List[str]:
    ids: List[str] = []
    seen: Set[str] = set()
    for value in values or []:
        qid = str(value)
        if qid and qid not in seen:
            seen.add(qid)
            ids.append(qid)
    return ids


def _fetch_all_question_ids(admin: Any) -> List[str]:
    ids: List[str] = []
    offset = 0
    while True:
        rows = (
            admin.table("quiz_questions")
            .select("id")
            .range(offset, offset + _QUESTION_ID_PAGE_SIZE - 1)
            .execute()
            .data
            or []
        )
        ids.extend(str(row["id"]) for row in rows if row.get("id"))
        if len(rows) < _QUESTION_ID_PAGE_SIZE:
            break
        offset += _QUESTION_ID_PAGE_SIZE
    return ids


def _pick_fresh_question_ids(
    all_ids: Sequence[str],
    pick_count: int,
    avoid_ids: Sequence[str],
) -> List[str]:
    """Pick a shuffled set, preferring questions the player has not just seen."""
    avoid = set(avoid_ids)
    unseen = [qid for qid in all_ids if qid not in avoid]
    if len(unseen) >= pick_count:
        selected = _RNG.sample(unseen, pick_count)
    else:
        selected = list(unseen)
        leftover = [qid for qid in all_ids if qid not in set(selected)]
        need = pick_count - len(selected)
        if need > 0 and leftover:
            selected.extend(_RNG.sample(leftover, min(need, len(leftover))))
    _RNG.shuffle(selected)
    return selected


def _to_attempt_summary(row: Dict[str, Any]) -> QuizAttemptSummary:
    return QuizAttemptSummary(
        id=str(row["id"]),
        user_id=str(row["user_id"]) if row.get("user_id") else None,
        score=int(row["score"]),
        total=int(row["total"]),
        created_at=_parse_dt(row["created_at"]),
        completed_at=_parse_dt(row["completed_at"]) if row.get("completed_at") else None,
    )


class QuizService:
    # ---------- Settings ----------

    @staticmethod
    def get_settings(include_available_count: bool = True) -> QuizSettingsResponse:
        admin = get_supabase_admin()
        try:
            res = admin.table("quiz_settings").select("*").eq("id", 1).maybe_single().execute()
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
        row = res.data
        if not row:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Quiz settings not found.")

        available = None
        if include_available_count:
            count_res = admin.table("quiz_questions").select("id", count="exact").execute()
            available = count_res.count if count_res.count is not None else len(count_res.data or [])

        return QuizSettingsResponse(
            title=row["title"],
            description=row["description"],
            questions_per_test=int(row["questions_per_test"]),
            total_questions_available=available,
            updated_at=_parse_dt(row["updated_at"]) if row.get("updated_at") else None,
        )

    @staticmethod
    def update_settings(body: QuizSettingsUpdateRequest) -> QuizSettingsResponse:
        admin = get_supabase_admin()
        updates = body.model_dump(exclude_none=True)
        updates["updated_at"] = datetime.now(timezone.utc).isoformat()
        try:
            res = admin.table("quiz_settings").update(updates).eq("id", 1).execute()
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
        if not res.data:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Quiz settings not found.")
        return QuizService.get_settings(include_available_count=True)

    # ---------- Admin question CRUD ----------

    @staticmethod
    def admin_list_questions(
        limit: Optional[int] = None,
        offset: int = 0,
        search: Optional[str] = None,
    ) -> List[QuizQuestionAdminResponse]:
        admin = get_supabase_admin()
        query = admin.table("quiz_questions").select("*").order("sort_order").order("created_at")
        if search:
            query = query.ilike("question", f"%{search}%")
        if limit is not None:
            query = query.range(offset, offset + limit - 1)
        elif offset:
            query = query.range(offset, offset + 999)
        try:
            rows = query.execute().data or []
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
        return [_to_admin_question(row) for row in rows]

    @staticmethod
    def admin_get_question(question_id: str) -> QuizQuestionAdminResponse:
        admin = get_supabase_admin()
        try:
            res = (
                admin.table("quiz_questions")
                .select("*")
                .eq("id", question_id)
                .maybe_single()
                .execute()
            )
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
        if not res.data:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Quiz question not found.")
        return _to_admin_question(res.data)

    @staticmethod
    def admin_create_question(body: QuizQuestionCreateRequest) -> QuizQuestionAdminResponse:
        admin = get_supabase_admin()
        payload = body.model_dump()
        try:
            res = admin.table("quiz_questions").insert(payload).execute()
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
        if not res.data:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Quiz question was not saved.",
            )
        return _to_admin_question(res.data[0])

    @staticmethod
    def admin_update_question(
        question_id: str,
        body: QuizQuestionUpdateRequest,
    ) -> QuizQuestionAdminResponse:
        admin = get_supabase_admin()
        updates = body.model_dump(exclude_none=True)
        try:
            res = admin.table("quiz_questions").update(updates).eq("id", question_id).execute()
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
        if not res.data:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Quiz question not found.")
        return _to_admin_question(res.data[0])

    @staticmethod
    def admin_delete_question(question_id: str) -> QuizQuestionDeleteResponse:
        admin = get_supabase_admin()
        try:
            res = admin.table("quiz_questions").delete().eq("id", question_id).execute()
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
        if not res.data:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Quiz question not found.")
        return QuizQuestionDeleteResponse(message="Quiz question deleted.", id=question_id)

    @staticmethod
    def admin_list_attempts(
        limit: Optional[int] = None,
        offset: int = 0,
    ) -> List[QuizAttemptSummary]:
        admin = get_supabase_admin()
        query = (
            admin.table("quiz_attempts")
            .select("id, user_id, score, total, created_at, completed_at")
            .order("created_at", desc=True)
        )
        if limit is not None:
            query = query.range(offset, offset + limit - 1)
        elif offset:
            query = query.range(offset, offset + 999)
        try:
            rows = query.execute().data or []
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
        return [_to_attempt_summary(row) for row in rows]

    # ---------- User test flow ----------

    @staticmethod
    def _seen_question_ids(
        admin: Any,
        user_id: Optional[str],
        previous_attempt_id: Optional[str],
        guest_token: Optional[str],
        pick_count: int,
        pool_size: int,
    ) -> List[str]:
        seen: List[str] = []
        seen_set: Set[str] = set()

        def add_ids(values: Optional[Iterable[Any]]) -> None:
            for qid in _as_id_list(values):
                if qid not in seen_set:
                    seen_set.add(qid)
                    seen.append(qid)

        if previous_attempt_id:
            try:
                attempt = QuizService._load_attempt(previous_attempt_id)
                QuizService._assert_attempt_access(
                    attempt,
                    user_id=user_id,
                    guest_token=guest_token,
                )
                add_ids(attempt.get("question_ids"))
            except HTTPException:
                # A stale previous attempt must not block a new paper.
                pass

        if user_id:
            try:
                rows = (
                    admin.table("quiz_attempts")
                    .select("question_ids")
                    .eq("user_id", user_id)
                    .order("created_at", desc=True)
                    .limit(_RECENT_ATTEMPT_LOOKBACK)
                    .execute()
                    .data
                    or []
                )
            except Exception as exc:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

            # Keep adding recent papers until too few unseen questions would remain.
            for row in rows:
                if pool_size - len(seen_set) <= pick_count:
                    break
                add_ids(row.get("question_ids"))

        return seen

    @staticmethod
    def start_test(
        user_id: Optional[str] = None,
        previous_attempt_id: Optional[str] = None,
        guest_token: Optional[str] = None,
    ) -> QuizStartResponse:
        admin = get_supabase_admin()
        settings = QuizService.get_settings(include_available_count=False)
        desired = settings.questions_per_test

        try:
            all_ids = _fetch_all_question_ids(admin)
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

        if not all_ids:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="No quiz questions are available.",
            )

        pick_count = min(desired, len(all_ids))
        avoid_ids = QuizService._seen_question_ids(
            admin,
            user_id=user_id,
            previous_attempt_id=previous_attempt_id,
            guest_token=guest_token,
            pick_count=pick_count,
            pool_size=len(all_ids),
        )
        selected_ids = _pick_fresh_question_ids(all_ids, pick_count, avoid_ids)

        try:
            q_rows = (
                admin.table("quiz_questions")
                .select("id, question, options")
                .in_("id", selected_ids)
                .execute()
                .data
                or []
            )
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

        by_id = {str(row["id"]): row for row in q_rows}
        ordered_rows = [by_id[qid] for qid in selected_ids if qid in by_id]
        if len(ordered_rows) != pick_count:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Failed to load selected quiz questions.",
            )

        guest_token = None if user_id else secrets.token_urlsafe(24)
        payload: Dict[str, Any] = {
            "user_id": user_id,
            "guest_token": guest_token,
            "score": 0,
            "total": pick_count,
            "question_ids": selected_ids,
            "answers": None,
            "completed_at": None,
        }
        try:
            res = admin.table("quiz_attempts").insert(payload).execute()
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
        if not res.data:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Failed to start quiz attempt.",
            )

        attempt = res.data[0]
        description = settings.description
        if "{count}" in description:
            description = description.replace("{count}", str(pick_count))
        elif description.lower().startswith("questions on"):
            description = f"{pick_count} questions on civil engineering quality control."

        return QuizStartResponse(
            attempt_id=str(attempt["id"]),
            guest_token=guest_token,
            title=settings.title,
            description=description,
            total=pick_count,
            questions=[_to_public_question(row) for row in ordered_rows],
        )

    @staticmethod
    def retake_test(
        user_id: Optional[str] = None,
        previous_attempt_id: Optional[str] = None,
        guest_token: Optional[str] = None,
    ) -> QuizStartResponse:
        """Retake is a new attempt with a fresh random paper, avoiding the last set."""
        return QuizService.start_test(
            user_id=user_id,
            previous_attempt_id=previous_attempt_id,
            guest_token=guest_token,
        )

    @staticmethod
    def _load_attempt(attempt_id: str) -> Dict[str, Any]:
        admin = get_supabase_admin()
        try:
            res = (
                admin.table("quiz_attempts")
                .select("*")
                .eq("id", attempt_id)
                .maybe_single()
                .execute()
            )
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
        if not res.data:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Quiz attempt not found.")
        return res.data

    @staticmethod
    def _assert_attempt_access(
        attempt: Dict[str, Any],
        user_id: Optional[str],
        guest_token: Optional[str],
    ) -> None:
        attempt_user = str(attempt["user_id"]) if attempt.get("user_id") else None
        attempt_guest = attempt.get("guest_token")
        if user_id and attempt_user and attempt_user == user_id:
            return
        if guest_token and attempt_guest and secrets.compare_digest(str(attempt_guest), guest_token):
            return
        if user_id and attempt_guest and guest_token and secrets.compare_digest(str(attempt_guest), guest_token):
            return
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not allowed to access this quiz attempt.",
        )

    @staticmethod
    def submit_test(
        body: QuizSubmitRequest,
        user_id: Optional[str] = None,
    ) -> QuizScoreResponse:
        admin = get_supabase_admin()
        attempt = QuizService._load_attempt(body.attempt_id)
        QuizService._assert_attempt_access(attempt, user_id=user_id, guest_token=body.guest_token)

        if attempt.get("completed_at") or attempt.get("answers") is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="This quiz attempt was already submitted. Use retake to start a new test.",
            )

        question_ids = [str(qid) for qid in (attempt.get("question_ids") or [])]
        if not question_ids:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Quiz attempt has no questions.",
            )

        answer_map = {item.question_id: item.selected_option for item in body.answers}
        if set(answer_map.keys()) != set(question_ids):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Answers must include exactly the questions from this attempt.",
            )

        try:
            q_rows = (
                admin.table("quiz_questions")
                .select("id, question, options, correct_option, explanation, reference")
                .in_("id", question_ids)
                .execute()
                .data
                or []
            )
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

        by_id = {str(row["id"]): row for row in q_rows}
        if len(by_id) != len(question_ids):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="One or more quiz questions are no longer available.",
            )

        graded: List[Dict[str, Any]] = []
        score = 0
        for qid in question_ids:
            row = by_id[qid]
            selected = int(answer_map[qid])
            correct = int(row["correct_option"])
            is_correct = selected == correct
            if is_correct:
                score += 1
            graded.append(
                {
                    "question_id": qid,
                    "question": row["question"],
                    "options": list(row.get("options") or []),
                    "selected_option": selected,
                    "correct_option": correct,
                    "is_correct": is_correct,
                    "explanation": row.get("explanation"),
                    "reference": row.get("reference"),
                }
            )

        now_iso = datetime.now(timezone.utc).isoformat()
        updates: Dict[str, Any] = {
            "score": score,
            "total": len(question_ids),
            "answers": graded,
            "completed_at": now_iso,
        }
        # Attach logged-in user if they submit a guest attempt while authenticated.
        if user_id and not attempt.get("user_id"):
            updates["user_id"] = user_id

        try:
            res = admin.table("quiz_attempts").update(updates).eq("id", body.attempt_id).execute()
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
        if not res.data:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Quiz attempt not found.")

        logged_in = user_id is not None
        return QuizScoreResponse(
            attempt_id=body.attempt_id,
            score=score,
            total=len(question_ids),
            message=f"You scored {score} out of {len(question_ids)}.",
            answer_key_available=logged_in,
            login_required_for_answers=not logged_in,
        )

    @staticmethod
    def get_result(
        attempt_id: str,
        user_id: Optional[str] = None,
        guest_token: Optional[str] = None,
        include_answer_key: bool = False,
    ) -> QuizResultResponse:
        attempt = QuizService._load_attempt(attempt_id)
        QuizService._assert_attempt_access(attempt, user_id=user_id, guest_token=guest_token)

        if not attempt.get("completed_at") and attempt.get("answers") is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Quiz attempt is not submitted yet.",
            )

        answer_key = None
        login_required = True
        if include_answer_key and user_id:
            login_required = False
            raw_answers = attempt.get("answers") or []
            answer_key = [
                QuizAnswerKeyItem(
                    question_id=str(item["question_id"]),
                    question=item["question"],
                    options=list(item.get("options") or []),
                    selected_option=item.get("selected_option"),
                    correct_option=int(item["correct_option"]),
                    is_correct=bool(item.get("is_correct")),
                    explanation=item.get("explanation"),
                    reference=item.get("reference"),
                )
                for item in raw_answers
            ]
            # Claim guest attempt for this logged-in user when they unlock answers.
            if not attempt.get("user_id") and guest_token:
                admin = get_supabase_admin()
                try:
                    admin.table("quiz_attempts").update({"user_id": user_id}).eq("id", attempt_id).execute()
                except Exception:
                    pass

        return QuizResultResponse(
            attempt_id=str(attempt["id"]),
            score=int(attempt["score"]),
            total=int(attempt["total"]),
            created_at=_parse_dt(attempt["created_at"]),
            completed_at=_parse_dt(attempt["completed_at"]) if attempt.get("completed_at") else None,
            answer_key=answer_key,
            login_required_for_answers=login_required if answer_key is None else False,
        )

    @staticmethod
    def list_my_attempts(user_id: str, limit: int = 20) -> List[QuizAttemptSummary]:
        admin = get_supabase_admin()
        try:
            rows = (
                admin.table("quiz_attempts")
                .select("id, user_id, score, total, created_at, completed_at")
                .eq("user_id", user_id)
                .not_.is_("completed_at", "null")
                .order("created_at", desc=True)
                .limit(limit)
                .execute()
                .data
                or []
            )
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
        return [_to_attempt_summary(row) for row in rows]
