// Both crons wake every day and the Worker picks the weekdays from scheduledTime (UTC, Sunday = 0).
// Cloudflare counts cron weekdays from 1 = Sunday, so the earlier "1-6" / "2-6" meant Sunday-Friday /
// Monday-Friday: Saturday's EOD retries and Saturday's 04:37 research lab never fired (SV-88).
export const EOD_WINDOW_CRON = "17,47 0-3,23 * * *";
// After the 23:30-04:30 UTC EOD window, Tuesday-Saturday: the freshness audit and the research lab
// (3W data and Discord). GitHub's own research-lab schedule ran 10+ hours late, so it stays only as a
// backup. Cloudflare's free plan allows two cron triggers, so both share this one.
export const MORNING_CRON = "37 4 * * *";

const NEXT_DAY_EOD_TIMES = new Set([
  "00:17",
  "00:47",
  "01:17",
  "01:47",
  "02:17",
  "03:17",
]);

function required(env, name) {
  const value = env[name];
  if (!value) throw new Error(`Missing required scheduler binding: ${name}`);
  return value;
}

export function isEodDispatchTime(scheduledTime) {
  if (!Number.isFinite(scheduledTime)) {
    throw new Error("Missing valid scheduledTime for EOD window");
  }
  const date = new Date(scheduledTime);
  const weekday = date.getUTCDay();
  const time = `${String(date.getUTCHours()).padStart(2, "0")}:${String(date.getUTCMinutes()).padStart(2, "0")}`;
  if (weekday >= 1 && weekday <= 5 && time === "23:47") return true;
  return weekday >= 2 && weekday <= 6 && NEXT_DAY_EOD_TIMES.has(time);
}

export function isMorningDispatchTime(scheduledTime) {
  if (!Number.isFinite(scheduledTime)) {
    throw new Error("Missing valid scheduledTime for the morning trigger");
  }
  const weekday = new Date(scheduledTime).getUTCDay();
  return weekday >= 2 && weekday <= 6;
}

export function plansForCron(cron, env, scheduledTime) {
  if (cron === EOD_WINDOW_CRON) {
    if (!isEodDispatchTime(scheduledTime)) return [];
    return [{
      workflow: required(env, "EOD_WORKFLOW"),
      inputs: { mode: "update", trigger_source: "cloudflare_cron" },
    }];
  }
  if (cron === MORNING_CRON) {
    if (!isMorningDispatchTime(scheduledTime)) return [];
    return [
      { workflow: required(env, "FRESHNESS_WORKFLOW"), inputs: {} },
      { workflow: required(env, "RESEARCH_WORKFLOW"), inputs: { wait_for_window: "0" } },
    ];
  }
  throw new Error(`Unregistered scheduler cron: ${cron}`);
}

export async function dispatchWorkflow(plan, env, fetchImpl = fetch) {
  const owner = required(env, "GITHUB_OWNER");
  const repo = required(env, "GITHUB_REPO");
  const ref = required(env, "GITHUB_REF");
  const token = required(env, "GITHUB_ACTIONS_TOKEN");
  const workflow = encodeURIComponent(plan.workflow);
  const response = await fetchImpl(
    `https://api.github.com/repos/${owner}/${repo}/actions/workflows/${workflow}/dispatches`,
    {
      method: "POST",
      headers: {
        Accept: "application/vnd.github+json",
        Authorization: `Bearer ${token}`,
        "Content-Type": "application/json",
        "User-Agent": "SageVistaEodScheduler/1.0",
        "X-GitHub-Api-Version": "2026-03-10",
      },
      body: JSON.stringify({ ref, inputs: plan.inputs }),
    },
  );
  if (!response.ok) {
    const requestId = response.headers.get("x-github-request-id");
    const suffix = requestId ? ` (request ${requestId})` : "";
    throw new Error(`GitHub workflow dispatch failed with HTTP ${response.status}${suffix}`);
  }
  return {
    dispatched: true,
    workflow: plan.workflow,
    status: response.status,
  };
}

// Each plan is dispatched on its own: one failing dispatch never stops the other, and any failure
// still fails the scheduled event so it shows in the Worker's logs.
export async function dispatchAll(plans, env, context = {}, fetchImpl = fetch) {
  const settled = await Promise.allSettled(plans.map(plan => dispatchWorkflow(plan, env, fetchImpl)));
  const failures = [];
  settled.forEach((outcome, i) => {
    if (outcome.status === "fulfilled") console.log(JSON.stringify({ event: "scheduled_dispatch", ...context, ...outcome.value }));
    else failures.push(`${plans[i].workflow}: ${outcome.reason?.message ?? outcome.reason}`);
  });
  if (failures.length) throw new Error(`Scheduled dispatch failed for ${failures.join("; ")}`);
  return settled.map(outcome => outcome.value);
}

export default {
  async scheduled(controller, env, ctx) {
    const plans = plansForCron(controller.cron, env, controller.scheduledTime);
    if (!plans.length) return;
    ctx.waitUntil(dispatchAll(plans, env, { scheduledTime: controller.scheduledTime, cron: controller.cron }));
  },
};
