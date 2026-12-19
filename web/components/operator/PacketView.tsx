// The operator's escalation packet: all eight parts (HANDOFF "Escalation").
import type { Packet } from "@/lib/types";

function show(v: unknown): string {
  if (v === null || v === undefined || v === "") return "None";
  if (typeof v === "string") return v;
  return JSON.stringify(v, null, 1);
}

export function PacketView({ packet, traceUrl }: { packet: Packet; traceUrl: string }) {
  const steps = packet.plan?.steps ?? [];
  return (
    <section aria-label="Escalation packet" className="space-y-2 text-sm">
      <h3 className="font-semibold">Escalation</h3>
      <dl className="grid grid-cols-[max-content_1fr] gap-x-3 gap-y-1">
        <dt className="font-medium">Reason</dt>
        <dd>{show(packet.reason)}</dd>
        <dt className="font-medium">Summary</dt>
        <dd className="whitespace-pre-wrap">{show(packet.summary)}</dd>
        <dt className="font-medium">Verification</dt>
        <dd>
          <code className="text-xs">{show(packet.verification)}</code>
        </dd>
        <dt className="font-medium">Plan</dt>
        <dd>
          {steps.length ? (
            <ol className="list-decimal ps-5">
              {steps.map((s, i) => (
                <li key={i}>
                  {s.intent} ({s.status})
                </li>
              ))}
            </ol>
          ) : (
            "No plan steps"
          )}
        </dd>
        <dt className="font-medium">Evidence</dt>
        <dd>
          {packet.evidence?.length ? (
            <ul className="list-disc ps-5">
              {packet.evidence.map((e, i) => (
                <li key={i}>
                  <code className="text-xs">{show(e)}</code>
                </li>
              ))}
            </ul>
          ) : (
            "None"
          )}
        </dd>
        <dt className="font-medium">Failed attempts</dt>
        <dd>
          {packet.failed_attempts?.length ? (
            <ul className="list-disc ps-5">
              {packet.failed_attempts.map((f, i) => (
                <li key={i}>
                  <code className="text-xs">{f}</code>
                </li>
              ))}
            </ul>
          ) : (
            "None"
          )}
        </dd>
        <dt className="font-medium">Suggested next action</dt>
        <dd>{show(packet.suggested_next_action)}</dd>
        <dt className="font-medium">Trace</dt>
        <dd>
          <a className="text-primary underline" href={traceUrl} target="_blank" rel="noreferrer">
            Open trace <bdi>{packet.trace_id}</bdi>
          </a>
        </dd>
      </dl>
    </section>
  );
}
