import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

import {
  EOD_WINDOW_CRON,
  MORNING_CRON,
  dispatchAll,
  dispatchWorkflow,
  isEodDispatchTime,
  isMorningDispatchTime,
  plansForCron,
} from "../services/automation/eod_scheduler_worker.mjs";

const env = {
  GITHUB_OWNER: "owner",
  GITHUB_REPO: "repo",
  GITHUB_REF: "main",
  EOD_WORKFLOW: "daily-eod.yml",
  FRESHNESS_WORKFLOW: "eod-freshness-monitor.yml",
  RESEARCH_WORKFLOW: "research-lab.yml",
  GITHUB_ACTIONS_TOKEN: "test-token-must-not-leak",
};

const monday2347 = Date.UTC(2026, 7, 31, 23, 47);
const tuesday0017 = Date.UTC(2026, 8, 1, 0, 17);
const tuesday0437 = Date.UTC(2026, 8, 1, 4, 37);

test("two Cloudflare crons stay within the free-plan trigger limit", () => {
  const config = JSON.parse(readFileSync(new URL("../wrangler.eod-scheduler.jsonc", import.meta.url), "utf8"));
  assert.deepEqual(config.triggers.crons, [EOD_WINDOW_CRON, MORNING_CRON]);
  assert.equal(config.triggers.crons.length, 2);
  assert.equal(config.vars.RESEARCH_WORKFLOW, "research-lab.yml");
});

test("the consolidated EOD window preserves only the seven exact dispatch times", () => {
  const allowed = [
    monday2347,
    tuesday0017,
    Date.UTC(2026, 8, 1, 0, 47),
    Date.UTC(2026, 8, 1, 1, 17),
    Date.UTC(2026, 8, 1, 1, 47),
    Date.UTC(2026, 8, 1, 2, 17),
    Date.UTC(2026, 8, 1, 3, 17),
  ];
  for (const scheduledTime of allowed) assert.equal(isEodDispatchTime(scheduledTime), true);

  const ignored = [
    Date.UTC(2026, 7, 31, 0, 17),
    Date.UTC(2026, 7, 31, 23, 17),
    Date.UTC(2026, 8, 1, 2, 47),
    Date.UTC(2026, 8, 1, 3, 47),
    Date.UTC(2026, 8, 5, 23, 47),
  ];
  for (const scheduledTime of ignored) assert.equal(isEodDispatchTime(scheduledTime), false);
});

test("the EOD cron dispatches the update; the morning cron the freshness audit and the research lab", () => {
  assert.deepEqual(plansForCron(EOD_WINDOW_CRON, env, monday2347), [{
    workflow: "daily-eod.yml",
    inputs: { mode: "update", trigger_source: "cloudflare_cron" },
  }]);
  assert.deepEqual(plansForCron(EOD_WINDOW_CRON, env, Date.UTC(2026, 7, 31, 23, 17)), []);
  assert.deepEqual(plansForCron(MORNING_CRON, env, tuesday0437), [
    { workflow: "eod-freshness-monitor.yml", inputs: {} },
    { workflow: "research-lab.yml", inputs: { wait_for_window: "0" } },
  ]);
  assert.throws(() => plansForCron(MORNING_CRON, { ...env, RESEARCH_WORKFLOW: "" }, tuesday0437), /RESEARCH_WORKFLOW/);
  assert.throws(() => plansForCron("0 0 * * *", env), /Unregistered/);
});

test("the morning cron fires after the research lab's 23:30-04:30 UTC publish block, Tuesday to Saturday", () => {
  const [minute, hour, , , days] = MORNING_CRON.split(" ").map(String);
  assert.ok(Number(hour) * 60 + Number(minute) > 4 * 60 + 30);
  // Weekdays are chosen in the Worker: Cloudflare numbers cron weekdays from 1 = Sunday (SV-88).
  assert.equal(days, "*");
  const week = [6, 7, 8, 9, 10, 11, 12].map(day => Date.UTC(2026, 11, day, 4, 37)); // Sun 2026-12-06 .. Sat 12-12
  assert.deepEqual(week.map(isMorningDispatchTime), [false, false, true, true, true, true, true]);
  assert.deepEqual(plansForCron(MORNING_CRON, env, Date.UTC(2026, 11, 7, 4, 37)), []);
  assert.equal(plansForCron(MORNING_CRON, env, Date.UTC(2026, 11, 12, 4, 37)).length, 2);
  assert.throws(() => plansForCron(MORNING_CRON, env), /scheduledTime/);
});

test("the EOD window wakes every day so Saturday's retries of Friday's update fire (SV-88)", () => {
  assert.equal(EOD_WINDOW_CRON.split(" ")[4], "*");
  assert.equal(isEodDispatchTime(Date.UTC(2026, 11, 11, 23, 47)), true); // Friday close
  for (const [h, m] of [[0, 17], [0, 47], [1, 17], [1, 47], [2, 17], [3, 17]]) {
    assert.equal(isEodDispatchTime(Date.UTC(2026, 11, 12, h, m)), true); // Saturday morning
    assert.equal(isEodDispatchTime(Date.UTC(2026, 11, 13, h, m)), false); // Sunday morning
    assert.equal(isEodDispatchTime(Date.UTC(2026, 11, 14, h, m)), false); // Monday morning
  }
  assert.equal(isEodDispatchTime(Date.UTC(2026, 11, 12, 23, 47)), false); // Saturday evening
  assert.equal(isEodDispatchTime(Date.UTC(2026, 11, 13, 23, 47)), false); // Sunday evening
});

test("one failed dispatch does not stop the other, and the failure is still raised", async () => {
  const seen = [];
  const fakeFetch = async (url) => {
    seen.push(url);
    return url.includes("eod-freshness-monitor") ? new Response("down", { status: 500 }) : new Response(null, { status: 204 });
  };
  await assert.rejects(dispatchAll(plansForCron(MORNING_CRON, env, tuesday0437), env, {}, fakeFetch), (error) => {
    assert.match(error.message, /eod-freshness-monitor\.yml: GitHub workflow dispatch failed with HTTP 500/);
    assert.equal(error.message.includes("research-lab.yml"), false);
    assert.equal(error.message.includes(env.GITHUB_ACTIONS_TOKEN), false);
    return true;
  });
  assert.equal(seen.length, 2);
  assert.ok(seen.some(url => url.endsWith("/actions/workflows/research-lab.yml/dispatches")));
  const ok = await dispatchAll(plansForCron(MORNING_CRON, env, tuesday0437), env, {}, async () => new Response(null, { status: 204 }));
  assert.deepEqual(ok.map(result => result.workflow), ["eod-freshness-monitor.yml", "research-lab.yml"]);
});

test("dispatch uses the GitHub workflow endpoint without putting the token in the URL", async () => {
  let captured;
  const fakeFetch = async (url, options) => {
    captured = { url, options };
    return new Response(JSON.stringify({ workflow_run_id: 123 }), {
      status: 200,
      headers: { "content-type": "application/json" },
    });
  };
  const result = await dispatchWorkflow(plansForCron(EOD_WINDOW_CRON, env, tuesday0017)[0], env, fakeFetch);
  assert.equal(result.dispatched, true);
  assert.equal(captured.url, "https://api.github.com/repos/owner/repo/actions/workflows/daily-eod.yml/dispatches");
  assert.equal(captured.url.includes(env.GITHUB_ACTIONS_TOKEN), false);
  assert.equal(captured.options.headers.Authorization, `Bearer ${env.GITHUB_ACTIONS_TOKEN}`);
  assert.deepEqual(JSON.parse(captured.options.body), {
    ref: "main",
    inputs: { mode: "update", trigger_source: "cloudflare_cron" },
  });
});

test("dispatch failures expose status and request id but never the token", async () => {
  const fakeFetch = async () => new Response("forbidden", {
    status: 403,
    headers: { "x-github-request-id": "safe-request-id" },
  });
  await assert.rejects(
    dispatchWorkflow(plansForCron(MORNING_CRON, env, tuesday0437)[0], env, fakeFetch),
    (error) => {
      assert.match(error.message, /HTTP 403/);
      assert.match(error.message, /safe-request-id/);
      assert.equal(error.message.includes(env.GITHUB_ACTIONS_TOKEN), false);
      return true;
    },
  );
});
