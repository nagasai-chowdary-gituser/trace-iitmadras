"""Structured notes the model must file: triage, hypotheses and the final diagnosis."""

DOMAINS = ["data_pipeline_failure", "schema_or_data_contract_change", "sql_or_transformation_error",
           "cloud_service_degradation_or_misconfiguration", "authentication_permissions_connectivity",
           "infrastructure_or_configuration_change", "api_failure_rate_limit_dependency",
           "data_quality_or_unexpected_source_data", "framework_or_application_code_defect", "other"]
SEVERITIES = ["critical", "high", "medium", "low", "none"]
VERDICTS = ["real_incident", "false_alarm", "inconclusive"]


def obj(**props):
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


def arr(items):
    return {"type": "array", "items": items}


def enum(values):
    return {"type": "string", "enum": values}


S = {"type": "string"}
MAYBE = {"type": ["string", "null"]}
CITE = obj(id={"type": "string", "description": "Evidence ID, such as E3"},
           quote={"type": "string", "description": "Short text copied exactly from that evidence, on one line, no ellipsis"})


MOMENT = {"type": ["object", "null"], "properties": {"time": S, "evidence_id": S}, "required": ["time", "evidence_id"],
          "additionalProperties": False,
          "description": "last_good: the last healthy observation before the current incident. first_bad: the first unhealthy one of the current incident. For a false alarm, first_bad is the first unusual one."}


def note(name, description, **props):
    return {"type": "function", "name": name, "description": description, "strict": True, "parameters": obj(**props)}


TRIAGE = note("record_triage", "File the first assessment. Can be filed again if evidence changes it.",
              assessment=enum(["real_incident", "likely_false_alarm", "unclear"]), domain=enum(DOMAINS),
              severity=enum(SEVERITIES), reason=S)

HYPOTHESES = note("record_hypotheses", "File the current list of competing explanations and what would prove or disprove each.",
                  hypotheses=arr(obj(statement=S, test=S, status=enum(["open", "supported", "rejected"]))))

DIAGNOSIS = note(
    "submit_diagnosis", "File the final diagnosis. Every claim needs citations, which are checked by code.",
    verdict=enum(VERDICTS), domain=enum(DOMAINS), severity=enum(SEVERITIES), title=S,
    summary={"type": "string", "description": "Two or three plain sentences"},
    symptom_component={"type": "string", "description": "The one job or dataset where the symptom was seen, named as in the lineage"},
    root_cause=obj(statement={"type": "string", "description": "One plain sentence, at most 30 words: what changed or broke, and how it led to the symptom"}, component={"type": "string", "description": "The one job, dataset or service where the fault was introduced, named as in the lineage if it is there. If the cause sits in a file or setting, name the job that uses it"},
                   change_ref={"type": ["string", "null"], "description": "Commit ID of the triggering change, or the exact database statement if it was not a commit, copied from the evidence; null if no change caused it"},
                   evidence=arr(CITE)),
    last_good=MOMENT, first_bad=MOMENT,
    causal_chain={"type": "array", "description": "From cause to symptom, in order",
                  "items": obj(step=S, component=S, evidence=arr(CITE))},
    timeline=arr(obj(time={"type": "string", "description": "ISO 8601 UTC time exactly as it appears in the evidence"},
                     event=S, role={"type": "string", "enum": ["cause", "effect", "context"], "description": "cause: only the triggering change of the current incident. effect: what followed it. context: everything else, including earlier incidents and rollbacks"}, evidence_id=S)),
    hypotheses=arr(obj(statement=S, status=enum(["confirmed", "rejected", "open"]), reason=S, evidence_ids=arr(S))),
    downstream_impact=arr(obj(component=S, impact=S, basis=enum(["observed", "inferred"]), evidence=arr(CITE))),
    missing_evidence=arr(S), recommended_fix=MAYBE)

REVIEW = note("submit_review", "File the result of trying to disprove the diagnosis.",
              outcome=enum(["disproved", "survived"]),
              tested=arr(obj(point=S, result=S)), strongest_objection=S, reason=S, evidence=arr(CITE))

REMEDIATION = note(
    "submit_remediation", "File the recommended repair for a person to approve. Code checks that every part is there.",
    summary={"type": "string", "description": "The repair in one or two plain sentences"},
    why_this_way={"type": "string", "description": "Why this repair, and which other option was considered and not chosen"},
    changes={"type": "array", "description": "In the order in which a person should carry them out", "items": obj(
        kind=enum(["edit_file", "run_sql", "manual_step"]), purpose=S,
        component={"type": "string", "description": "The job, dataset or service it changes, named as in the lineage if it is there"},
        path=MAYBE, old_text=MAYBE, new_text=MAYBE, statement=MAYBE, rollback=MAYBE, no_rollback_reason=MAYBE, instructions=MAYBE)},
    risks=arr(obj(risk=S, likelihood=enum(["low", "medium", "high"]), effect=enum(["low", "medium", "high"]), reduced_by=S)),
    impact=obj(components=arr(obj(component=S, effect=S, basis=enum(["observed", "inferred"]), evidence=arr(CITE))),
               while_applying={"type": "string", "description": "What users and jobs notice while it is carried out"},
               stored_data={"type": "string", "description": "What happens to data that is already stored"}),
    validation=arr(obj(check=S, expected=S, query={"type": ["string", "null"], "description": "Read-only query that returns a single true when healthy"})),
    rollback=obj(when={"type": "string", "description": "The sign that means: go back"}, steps=arr(S), limits={"type": "string", "description": "What a rollback does not bring back"}),
    unknowns=arr(S), evidence=arr(CITE))

SPECS = [TRIAGE, HYPOTHESES, DIAGNOSIS]
