"use client";

import { useEffect, useReducer, useRef } from "react";
import { accessToken, backendUrl } from "@/lib/api";
import type { AgentResult, AgentStep, AuditDetail, ListingChecks, Persona, ProductSnapshot } from "@/lib/types";

export interface PickInfo {
  asin: string;
  title: string;
  price?: number | null;
  image?: string | null;
  reason?: string | null;
}

export interface AgentView {
  persona: Persona;
  steps: AgentStep[];
  result: AgentResult | null;
  pick: PickInfo | null;
  error: string | null;
}

export interface AuditState {
  status: "connecting" | "running" | "done" | "failed";
  snapshot: ProductSnapshot | null;
  checks: ListingChecks | null;
  agents: Record<string, AgentView>;
  order: string[];
  auditSteps: string[];
  credits: number;
  error: string | null;
  durationS: number | null;
  connection: "open" | "reconnecting" | "closed";
}

type Action =
  | { type: "event"; name: string; data: Record<string, unknown> }
  | { type: "connection"; value: AuditState["connection"] };

const initial: AuditState = {
  status: "connecting", snapshot: null, checks: null, agents: {}, order: [], auditSteps: [], credits: 0,
  error: null, durationS: null, connection: "closed",
};

function reduce(s: AuditState, a: Action): AuditState {
  if (a.type === "connection") return { ...s, connection: a.value };
  const d = a.data;
  switch (a.name) {
    case "snapshot": {
      const det = d as unknown as AuditDetail;
      const agents: Record<string, AgentView> = {};
      for (const p of det.personas ?? []) agents[p.persona_id] = { persona: p, steps: [], result: null, pick: null, error: null };
      for (const r of det.runs ?? []) {
        if (!agents[r.persona_id]) continue;
        const steps = r.steps ?? [];
        const decide = [...steps].reverse().find((x) => x.step_type === "decide");
        agents[r.persona_id] = { ...agents[r.persona_id], steps, result: r.result ?? null,
                                 pick: ((decide?.data as { pick?: PickInfo } | undefined)?.pick) ?? null,
                                 error: r.status === "failed" ? (r.error ?? "failed") : null };
      }
      return { ...s, status: det.audit.status, snapshot: det.snapshot ?? null, checks: det.checks ?? null, agents,
               order: Object.keys(agents), credits: det.audit.credits_used ?? 0, error: det.audit.error ?? null };
    }
    case "audit_started":
      return { ...s, status: "running" };
    case "product":
      return { ...s, snapshot: d.snapshot as ProductSnapshot, checks: d.checks as ListingChecks };
    case "audit_step":
      return { ...s, auditSteps: [...s.auditSteps, String(d.message)] };
    case "persona_created": {
      const p = d as unknown as Persona;
      if (s.agents[p.persona_id]) return s;
      return { ...s, agents: { ...s.agents, [p.persona_id]: { persona: p, steps: [], result: null, pick: null, error: null } },
               order: [...s.order, p.persona_id] };
    }
    case "agent_step": {
      const st = d as unknown as AgentStep;
      const ag = s.agents[st.persona_id];
      if (!ag) return s;
      const pick = st.step_type === "decide" ? ((st.data as { pick?: PickInfo } | undefined)?.pick ?? ag.pick) : ag.pick;
      return { ...s, agents: { ...s.agents, [st.persona_id]: { ...ag, steps: [...ag.steps, st], pick } } };
    }
    case "agent_done": {
      const r = d as unknown as AgentResult;
      const ag = s.agents[r.persona_id];
      const pick = (d.pick as PickInfo | null | undefined) ?? ag?.pick ?? null;
      return ag ? { ...s, agents: { ...s.agents, [r.persona_id]: { ...ag, result: r, pick } } } : s;
    }
    case "agent_failed": {
      const id = String(d.persona_id);
      const ag = s.agents[id];
      return ag ? { ...s, agents: { ...s.agents, [id]: { ...ag, error: String(d.error) } } } : s;
    }
    case "real_ai_done": {
      const n = Number(d.answers ?? 0), m = Number(d.mentions ?? 0);
      return { ...s, auditSteps: [...s.auditSteps, `Real AI checks done: named in ${m} of ${n} answers`] };
    }
    case "verdict_done":
      return { ...s, auditSteps: [...s.auditSteps, d.error ? `Verdict unavailable: ${String(d.error)}`
        : `Verdict: ${Number(d.reasons)} evidence-backed loss reason(s)${Number(d.dropped) ? ` (${Number(d.dropped)} dropped by the faithfulness filter)` : ""}`] };
    case "score_done":
      return { ...s, auditSteps: [...s.auditSteps, `Cherry Score: ${Math.round(Number(d.cherry_score))} / 100`] };
    case "credits_update":
      return { ...s, credits: Number(d.credits_used) };
    case "audit_done":
      return { ...s, status: "done", credits: Number(d.credits_used ?? s.credits),
               durationS: (d.duration_s as number) ?? null };
    case "audit_failed":
      return { ...s, status: "failed", error: String(d.error ?? "Audit failed"),
               credits: Number(d.credits_used ?? s.credits) };
    default:
      return s;
  }
}

const EVENTS = ["snapshot", "audit_started", "product", "audit_step", "persona_created", "agent_step", "agent_done",
                "agent_failed", "credits_update", "real_ai_done", "verdict_done", "score_done", "audit_done", "audit_failed"];

/** Live audit state from the backend SSE stream. Reconnects with a fresh token and resumes from the last event id. */
export function useAuditStream(auditId: string): AuditState {
  const [state, dispatch] = useReducer(reduce, initial);
  const lastId = useRef(0);

  useEffect(() => {
    let es: EventSource | null = null;
    let closed = false;
    let retry = 0;
    let timer: ReturnType<typeof setTimeout> | undefined;

    async function connect() {
      if (closed) return;
      let token: string;
      try {
        token = await accessToken();
      } catch {
        dispatch({ type: "connection", value: "closed" });
        return;
      }
      const url = new URL(backendUrl(`/audits/${auditId}/stream`));
      url.searchParams.set("access_token", token);
      if (lastId.current) url.searchParams.set("last_event_id", String(lastId.current));
      es = new EventSource(url.toString());
      es.onopen = () => { retry = 0; dispatch({ type: "connection", value: "open" }); };
      for (const name of EVENTS) {
        es.addEventListener(name, (ev) => {
          const me = ev as MessageEvent;
          const id = Number(me.lastEventId);
          if (id && name !== "snapshot") {
            if (id <= lastId.current) return; // already applied
            lastId.current = id;
          }
          dispatch({ type: "event", name, data: JSON.parse(me.data) });
          if (name === "audit_done" || name === "audit_failed") {
            closed = true;
            es?.close();
            dispatch({ type: "connection", value: "closed" });
          }
        });
      }
      es.onerror = () => {
        es?.close();
        if (closed) return;
        dispatch({ type: "connection", value: "reconnecting" });
        retry += 1;
        timer = setTimeout(connect, Math.min(1000 * 2 ** retry, 15000));
      };
    }

    connect();
    return () => {
      closed = true;
      clearTimeout(timer);
      es?.close();
    };
  }, [auditId]);

  return state;
}
