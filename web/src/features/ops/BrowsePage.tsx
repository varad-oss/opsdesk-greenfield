import { useId } from "react";
import { useSearchParams } from "react-router";
import { PageHeader, Select } from "@/design";
import { type Queue, useIntents, useViewCounts } from "./api";
import { REGION } from "./format";
import { TicketList } from "./QueuePage";

// No ticket is in the region "global" itself: the API's global view is every region, so it says so.
const REGION_LABEL: Record<string, string> = {
  ...REGION,
  global: "Global, all regions",
};

/** Every unfinished ticket, or those of one region or one type of request, whoever has them. The choice is in the
 * address. */
export function BrowsePage() {
  const id = useId();
  const { intents } = useIntents();
  const [params, setParams] = useSearchParams();
  const view = (params.get("view") ?? "all") as Queue;
  const finished = params.get("finished") === "true";
  const { data: counts } = useViewCounts(finished);
  const choose = (next: { view?: string; finished?: boolean }) => {
    const chosen = {
      view: next.view ?? view,
      finished: next.finished ?? finished,
    };
    setParams(
      { view: chosen.view, ...(chosen.finished ? { finished: "true" } : {}) },
      { replace: true },
    );
  };
  const counted = (value: string, label: string) => {
    const count = counts?.get(value);
    return count === undefined ? label : `${label} (${count})`;
  };

  return (
    <div className="space-y-4">
      <PageHeader
        title="Browse"
        description="Look through tickets by region or type of request, unfinished ones or all of them."
      />
      <div className="flex flex-wrap items-end gap-x-6 gap-y-3">
        <div className="w-full max-w-xs space-y-1">
          <label htmlFor={id} className="text-sm font-medium">
            Show tickets for
          </label>
          <Select
            id={id}
            value={view}
            onChange={(event) => choose({ view: event.target.value })}
          >
            <option value="all">{counted("all", "All tickets")}</option>
            <optgroup label="Region">
              {Object.entries(REGION_LABEL).map(([code, label]) => (
                <option key={code} value={`region:${code}`}>
                  {counted(`region:${code}`, label)}
                </option>
              ))}
            </optgroup>
            <optgroup label="Type of request">
              {intents.map((intent) => (
                <option key={intent.code} value={`intent:${intent.code}`}>
                  {counted(`intent:${intent.code}`, intent.label)}
                </option>
              ))}
            </optgroup>
          </Select>
        </div>
        <label className="flex h-9 items-center gap-2 text-sm text-ink">
          <input
            type="checkbox"
            className="size-4 accent-accent"
            checked={finished}
            onChange={(event) => choose({ finished: event.target.checked })}
          />
          Include resolved and closed
        </label>
      </div>
      <TicketList
        view={view}
        finished={finished}
        label="Tickets"
        empty={finished ? "No tickets here" : "No unfinished tickets here"}
        hint={
          finished
            ? "Choose another region or type."
            : "Choose another region or type, or include resolved and closed tickets."
        }
        owner
      />
    </div>
  );
}
