from sqlalchemy import select, delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    AuthorizationRequest,
    NurseReview,
    Policy,
    PolicyVersion,
    RuleEvaluation,
    AuditEvent,
)

from app.services.audit_service import record_audit
from app.services.rag_service import rag_service
from app.services.rule_engine_adapter import rule_engine_adapter


_INTERNAL_TO_API_DECISION = {
    "accept": "APPROVE",
    "nurse_review": "PEND_FOR_NURSE_REVIEW",
    "more_info_required": "REQUEST_MORE_INFORMATION",
}


class AuthorizationService:

    def missing(self, r):

        fields = {
            "patient.patient_id":
                r.patient.get("patient_id"),

            "plan.plan_id":
                r.plan.get("plan_id"),

            "provider.provider_id":
                r.provider.get("provider_id"),

            "clinical.diagnosis_or_indication": (
                r.clinical.get("diagnosis")
                or r.clinical.get("indication")
            ),
        }

        return [
            key
            for key, value in fields.items()
            if value in (None, "", [])
        ]

    async def create(
        self,
        db,
        payload,
        idempotency_key=None,
    ):

        if idempotency_key:

            existing = await db.scalar(
                select(
                    AuthorizationRequest
                ).where(
                    AuthorizationRequest.idempotency_key
                    == idempotency_key
                )
            )

            if existing:
                return existing, False

        r = AuthorizationRequest(
            external_request_id=(
                payload.external_request_id
            ),

            idempotency_key=idempotency_key,

            status="RECEIVED",

            patient=payload.patient.model_dump(),

            provider=payload.provider.model_dump(),

            plan=payload.plan.model_dump(),

            service=payload.service.model_dump(),

            clinical=payload.clinical.model_dump(),

            documents=payload.documents,

            conflicting_information=(
                payload.conflicting_information
            ),

            extraction_confidence=1.0,
        )

        r.missing_information = self.missing(r)

        db.add(r)

        await db.flush()

        await record_audit(
            db,
            "REQUEST_RECEIVED",
            r.id,
            {
                "missing_information":
                    r.missing_information,

                "conflicting_information":
                    r.conflicting_information,
            },
        )

        await db.commit()

        await db.refresh(r)

        return r, True

    async def get(
        self,
        db,
        rid,
    ):
        return await db.get(
            AuthorizationRequest,
            rid,
        )

    async def list(
        self,
        db,
        status=None,
        decision=None,
    ):

        query = (
            select(
                AuthorizationRequest
            )
            .order_by(
                AuthorizationRequest.created_at.desc()
            )
        )

        if status:
            query = query.where(
                AuthorizationRequest.status
                == status
            )

        if decision:
            query = query.where(
                AuthorizationRequest.decision
                == decision
            )

        result = await db.execute(query)

        return list(
            result.scalars().all()
        )

    async def evaluate(
        self,
        db,
        rid,
        policy_id,
        version=None,
    ):

        # ---------------------------------------------------------
        # 1. Request
        # ---------------------------------------------------------

        r = await db.get(
            AuthorizationRequest,
            rid,
        )

        if not r:
            raise ValueError(
                "Authorization request not found"
            )

        # ---------------------------------------------------------
        # 2. Policy
        # ---------------------------------------------------------

        policy = await db.get(
            Policy,
            policy_id,
        )

        if not policy:
            raise ValueError(
                "Policy not found"
            )

        ver = (
            version
            or policy.active_version
        )

        pv = await db.scalar(
            select(PolicyVersion).where(
                PolicyVersion.policy_id
                == policy_id,

                PolicyVersion.version
                == ver,
            )
        )

        if not pv:
            raise ValueError(
                "Policy version not found"
            )

        if pv.status != "ACTIVE":
            raise ValueError(
                "Only an ACTIVE policy version can evaluate requests"
            )

        # ---------------------------------------------------------
        # 3. RAG policy evidence
        # ---------------------------------------------------------

        backend_data = {
            "patient": r.patient,
            "provider": r.provider,
            "plan": r.plan,
            "service": r.service,
            "clinical": r.clinical,
            "documents": r.documents,
        }

        try:

            policy_evidence = (
                await rag_service.retrieve_policy_evidence(
                    question=(
                        f"Evaluate authorization for "
                        f"{r.service.get('service_name') or ''} "
                        f"under policy {policy.name}"
                    ),

                    patient_data=backend_data,

                    requested_service=(
                        r.service.get(
                            "service_name"
                        )
                    ),

                    limit=5,
                )
            )

        except Exception as exc:

            raise ValueError(
                f"RAG policy retrieval failed: "
                f"{type(exc).__name__}"
            ) from exc

        # HARD policy boundary.

        policy_evidence = [
            item
            for item in policy_evidence
            if item.get("policy_id")
            == policy_id
            and item.get("version")
            == ver
        ]

        if not policy_evidence:

            raise ValueError(
                "No matching RAG evidence was retrieved "
                f"for the selected policy {policy_id} "
                f"version {ver}"
            )

        # ---------------------------------------------------------
        # 4. Deterministic 12-rule engine
        # ---------------------------------------------------------

        engine_output = (
            rule_engine_adapter.evaluate(
                patient=r.patient,
                plan=r.plan,
                service=r.service,
                clinical=r.clinical,
                policy_evidence=policy_evidence,
            )
        )

        engine_result = (
            engine_output.rule_engine_result
        )

        internal_decision = (
            engine_result.decision
        )

        decision = (
            _INTERNAL_TO_API_DECISION[
                internal_decision
            ]
        )

        evaluated = (
            engine_output.evaluated_rules
        )

        triggered = (
            engine_output.triggered_rules
        )

        explanations = (
            engine_output.explanation
        )

        # ---------------------------------------------------------
        # 5. Update authorization
        # ---------------------------------------------------------

        r.decision = decision

        r.status = {
            "APPROVE":
                "DECIDED",

            "PEND_FOR_NURSE_REVIEW":
                "PENDING_NURSE_REVIEW",

            "REQUEST_MORE_INFORMATION":
                "AWAITING_MORE_INFORMATION",
        }[decision]

        if decision == "PEND_FOR_NURSE_REVIEW":
            existing_review = await db.scalar(
                select(NurseReview).where(
                    NurseReview.request_id == r.id,
                    NurseReview.status == "OPEN",
                )
            )
            if not existing_review:
                db.add(
                    NurseReview(
                        request_id=r.id,
                        status="OPEN",
                        assigned_to="Nurse Reviewer",
                        notes="Created automatically by authorization evaluation.",
                    )
                )

        r.missing_information = [
            rule.rule_id
            for rule in triggered
            if rule.rule_id == "R006"
        ]

        # ---------------------------------------------------------
        # 6. Replace persisted evaluations
        # ---------------------------------------------------------

        await db.execute(
            delete(
                RuleEvaluation
            ).where(
                RuleEvaluation.request_id
                == r.id
            )
        )

        await db.flush()

        scores = engine_result.model_dump()

        # Persist ALL 12 rule evaluations.

        for rule in evaluated:

            result = (
                "PASS"
                if rule.result == "passed"
                else "FAIL"
            )

            if result == "PASS":

                reason = (
                    f"Rule {rule.rule_id} "
                    f"was triggered."
                )

            else:

                reason = (
                    f"Rule {rule.rule_id} "
                    f"condition was not satisfied."
                )

            db.add(
                RuleEvaluation(
                    request_id=r.id,
                    rule_id=rule.rule_id,
                    rule_name=rule.rule_name,
                    result=result,
                    expected=None,
                    actual=None,
                    reason=reason,
                    evidence={
                        "impact":
                            rule.impact,

                        "source":
                            "integrated_deterministic_rule_engine",

                        "engine_result":
                            scores,
                    },
                )
            )

        # ---------------------------------------------------------
        # 7. Backend input conflicts
        # ---------------------------------------------------------

        for index, conflict in enumerate(
            r.conflicting_information or [],
            start=1,
        ):

            db.add(
                RuleEvaluation(
                    request_id=r.id,

                    rule_id=f"CONFLICT:{index}",

                    rule_name="Input consistency check",

                    result="CONFLICT",

                    expected=None,

                    actual=str(conflict),

                    reason=(
                        "Conflicting information detected: "
                        f"{conflict}"
                    ),

                    evidence={
                        "type":
                            "input_conflict"
                    },
                )
            )

        # ---------------------------------------------------------
        # 8. Correct counts
        # ---------------------------------------------------------

        passed_count = sum(
            rule.result == "passed"
            for rule in evaluated
        )

        failed_count = sum(
            rule.result == "failed"
            for rule in evaluated
        )

        counts = {
            "evaluated":
                len(evaluated),

            "passed":
                passed_count,

            "failed":
                failed_count,

            "missing":
                len(r.missing_information),

            "conflicts":
                len(
                    r.conflicting_information
                    or []
                ),
        }

        reasons = list(
            explanations
        )

        # ---------------------------------------------------------
        # 9. Audit
        # ---------------------------------------------------------

        audit_payload = {

            "policy_id":
                policy_id,

            "policy_version":
                ver,

            "decision":
                decision,

            "internal_rule_engine_decision":
                internal_decision,

            **counts,

            "reasons":
                reasons,

            "rule_engine_result":
                engine_result.model_dump(),

            "evaluated_rules":
                [
                    rule.model_dump()
                    for rule in evaluated
                ],

            "triggered_rules":
                [
                    rule.model_dump()
                    for rule in triggered
                ],

            "explanation":
                explanations,

            "policy_evidence":
                policy_evidence,
        }

        await record_audit(
            db,
            "AUTHORIZATION_EVALUATED",
            r.id,
            audit_payload,
        )

        await db.commit()

        # ---------------------------------------------------------
        # 10. API response
        # ---------------------------------------------------------

        return {

            "request_id":
                r.id,

            "decision":
                decision,

            "policy_id":
                policy_id,

            "policy_version":
                ver,

            "evaluated_rules":
                counts["evaluated"],

            "passed_rules":
                counts["passed"],

            "failed_rules":
                counts["failed"],

            "missing_rules":
                counts["missing"],

            "conflict_rules":
                counts["conflicts"],

            "reasons":
                reasons,

            "rule_results":
                [
                    {
                        "rule_id":
                            rule.rule_id,

                        "rule_name":
                            rule.rule_name,

                        "result":
                            rule.result,

                        "expected":
                            None,

                        "actual":
                            None,

                        "reason":
                            (
                                f"Rule {rule.rule_id} "
                                f"was triggered."
                                if rule.result == "passed"
                                else
                                f"Rule {rule.rule_id} "
                                f"condition was not satisfied."
                            ),

                        "evidence": {
                            "impact":
                                rule.impact,

                            "source":
                                "integrated_deterministic_rule_engine",
                        },
                    }

                    for rule in evaluated
                ],

            "policy_evidence":
                policy_evidence,

            "criticality":
                engine_result.criticality.model_dump(),

            "priority":
                engine_result.priority.model_dump(),

            "medical_necessity":
                engine_result.medical_necessity.model_dump(),

            "authorization":
                engine_result.authorization.model_dump(),

            "triggered_rules":
                [
                    rule.model_dump()
                    for rule in triggered
                ],

            "explanation":
                explanations,
        }

    async def trace(
        self,
        db,
        rid,
    ):

        r = await db.get(
            AuthorizationRequest,
            rid,
        )

        if not r:
            raise ValueError(
                "Authorization request not found"
            )

        result = await db.execute(
            select(
                RuleEvaluation
            )
            .where(
                RuleEvaluation.request_id
                == rid
            )
            .order_by(
                RuleEvaluation.created_at.asc()
            )
        )

        evaluations = list(
            result.scalars().all()
        )

        audit = await db.scalar(
            select(
                AuditEvent
            )
            .where(
                AuditEvent.request_id == rid,

                AuditEvent.event_type
                == "AUTHORIZATION_EVALUATED",
            )
            .order_by(
                AuditEvent.created_at.desc()
            )
        )

        payload = (
            audit.payload
            if audit
            else {}
        )

        engine_result = payload.get(
            "rule_engine_result",
            {},
        )

        return {

            "request_id":
                rid,

            "decision":
                r.decision,

            "policy_id":
                payload.get(
                    "policy_id",
                    "",
                ),

            "policy_version":
                payload.get(
                    "policy_version",
                    "",
                ),

            "evaluated_rules":
                payload.get(
                    "evaluated",
                    len(
                        [
                            x
                            for x in evaluations
                            if x.rule_id.startswith(
                                "R"
                            )
                        ]
                    ),
                ),

            "passed_rules":
                payload.get(
                    "passed",
                    sum(
                        x.result == "PASS"
                        for x in evaluations
                        if x.rule_id.startswith("R")
                    ),
                ),

            "failed_rules":
                payload.get(
                    "failed",
                    sum(
                        x.result == "FAIL"
                        for x in evaluations
                        if x.rule_id.startswith("R")
                    ),
                ),

            "missing_rules":
                payload.get(
                    "missing",
                    sum(
                        x.result == "MISSING"
                        for x in evaluations
                    ),
                ),

            "conflict_rules":
                payload.get(
                    "conflicts",
                    sum(
                        x.result == "CONFLICT"
                        for x in evaluations
                    ),
                ),

            "reasons":
                payload.get(
                    "reasons",
                    [],
                ),

            "rule_results":
                [
                    {
                        "rule_id":
                            x.rule_id,

                        "rule_name":
                            x.rule_name,

                        "result":
                            x.result,

                        "expected":
                            x.expected,

                        "actual":
                            x.actual,

                        "reason":
                            x.reason,

                        "evidence":
                            x.evidence,
                    }

                    for x in evaluations
                ],

            "policy_evidence":
                payload.get(
                    "policy_evidence",
                    [],
                ),

            "criticality":
                engine_result.get(
                    "criticality",
                    {},
                ),

            "priority":
                engine_result.get(
                    "priority",
                    {},
                ),

            "medical_necessity":
                engine_result.get(
                    "medical_necessity",
                    {},
                ),

            "authorization":
                engine_result.get(
                    "authorization",
                    {},
                ),

            "triggered_rules":
                payload.get(
                    "triggered_rules",
                    [],
                ),

            "explanation":
                payload.get(
                    "explanation",
                    [],
                ),
        }


authorization_service = AuthorizationService()