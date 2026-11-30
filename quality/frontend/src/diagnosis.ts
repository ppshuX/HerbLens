import type { Diagnosis } from "./types";

export function emptyDiagnosis(): Diagnosis {
  return {
    layer: "retrieval",
    problem_type: "no_retrieval",
    summary: "",
    evidence: [],
    root_cause_hypotheses: [],
    suggestions: [],
    uncertainty: "",
    notes: "",
  };
}

export function cloneDiagnosis(d: Diagnosis): Diagnosis {
  return JSON.parse(JSON.stringify(d)) as Diagnosis;
}

/** Drop blank rows so half-filled list items do not fail backend validation. */
export function cleanDiagnosis(d: Diagnosis): Diagnosis {
  return {
    ...d,
    summary: d.summary.trim(),
    evidence: d.evidence.filter((e) => e.observation.trim()),
    root_cause_hypotheses: d.root_cause_hypotheses.filter((h) => h.hypothesis.trim() && h.verification.trim()),
    suggestions: d.suggestions.filter((s) => s.action.trim()),
  };
}
