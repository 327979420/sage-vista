import pathlib,re,unittest

WORKFLOW=pathlib.Path(__file__).parents[1]/".github/workflows/daily-eod.yml"
ROOT=WORKFLOW.parents[2]

class DailyEodWorkflowTests(unittest.TestCase):
 def test_custom_domain_release_keeps_strict_worker_identity_check(self):
  import os,subprocess,sys,tempfile,textwrap
  step=WORKFLOW.read_text().split('name: Deploy production to Cloudflare Workers',1)[1].split('name: Verify live Cloudflare dates and audits',1)[0]
  script=textwrap.dedent(step.split("python3 - <<'PY'\n",1)[1].split('\n          PY',1)[0])
  with tempfile.TemporaryDirectory() as folder:
   root=pathlib.Path(folder);output=root/'outputs'
   origin='https://sage-vista-parallel.gizmo-allied-0s.workers.dev'
   site='https://sage.freddyliang.com'
   env={**os.environ,'WORKER_ORIGIN_URL':origin,'PRODUCTION_SITE_URL':site,'GITHUB_OUTPUT':str(output)}
   for reported in (origin,'https://wrong-worker.example.workers.dev'):
    (root/'cloudflare-deploy.log').write_text(f'Deployed\n  {reported}\n  sage.freddyliang.com (custom domain)\n')
    output.write_text('')
    result=subprocess.run([sys.executable,'-c',script],cwd=root,env=env,capture_output=True,text=True)
    if reported==origin:
     self.assertEqual(result.returncode,0,result.stderr)
     self.assertEqual(output.read_text(),f'site_url={site}\n')
    else:
     self.assertNotEqual(result.returncode,0)
     self.assertEqual(output.read_text(),'')

 def test_scoring_changes_validate_without_triggering_market_or_publication(self):
  text=WORKFLOW.read_text()
  self.assertIn('pull_request:',text)
  self.assertIn('"services/**"',text)
  self.assertIn("if: github.event_name == 'push' || github.event_name == 'pull_request'",text)
  checks=text.split('  check_changes:',1)[1].split('  update:',1)[0]
  self.assertIn('unittest discover',checks)
  self.assertNotIn('secrets.',checks)
  self.assertNotIn('deploy production',checks.lower())

 def test_public_size_check_gates_commit_and_deploy(self):
  for workflow in (WORKFLOW,WORKFLOW.parent/"deploy-site.yml"):
   text=workflow.read_text()
   self.assertIn("node services/automation/check_public_sizes.mjs",text)
   self.assertLess(text.index("Check public file sizes before deploy"),text.index("Require deployment secrets"))
  text=WORKFLOW.read_text()
  self.assertLess(text.index("Check public file sizes before deploy"),text.index("Commit audited website data"))
  self.assertIn("node --test tests/public-size-check.test.mjs",text.split('  check_changes:',1)[1].split('  update:',1)[0])

 def test_release_contract_gates_live_data_before_commit_and_deploy(self):
  text=WORKFLOW.read_text()
  step=text.index("name: Validate release contract on generated data")
  self.assertIn('python3 -m services.scanner.release_contract --as-of "${{ steps.update_result.outputs.as_of }}"',text[step:text.index("name: Run all Python tests")])
  for later in ("Run all Python tests","Commit audited website data","Deploy production to Cloudflare Workers"):
   self.assertLess(step,text.index(f"name: {later}"))
  self.assertGreater(step,text.index("name: Refresh pre-deployment machine status"))

 def test_etf_shape_watch_runs_without_blocking_the_release(self):
  text=WORKFLOW.read_text()
  self.assertIn('python3 -m services.scanner.etf_shape_watch --as-of "${{ steps.update_result.outputs.as_of }}" --out public/etf-shape-watch.json > etf-shape-result.json || echo \'{"result":"failed"}\' > etf-shape-result.json',text)
  self.assertIn('if [ -f public/etf-shape-watch.json ]; then git add public/etf-shape-watch.json; fi',text)
  # The release gate never reads the ETF result, so a failed watch cannot hold back the update.
  self.assertNotIn('etf-shape',text.split("python3 - <<'PYCODE'",1)[1].split('PYCODE\n',1)[0])
 def test_untranslated_text_is_reported_but_never_blocks_release(self):
  text=WORKFLOW.read_text()
  step=text.split("name: Report untranslated English text (warning only)",1)[1].split("      - name:",1)[0]
  self.assertIn("continue-on-error: true",step)
  self.assertIn("node services/automation/report_untranslated.mjs",step)
  self.assertLess(text.index("Report untranslated English text"),text.index("Deploy production to Cloudflare Workers"))

 def test_retry_window_uses_independent_crons(self):
  text=WORKFLOW.read_text();crons=re.findall(r'- cron: "([^"]+)"',text)
  self.assertEqual(crons,["47 23 * * 1-5","17 0 * * 2-6","47 0 * * 2-6","17 1 * * 2-6","47 1 * * 2-6","17 2 * * 2-6","17 3 * * 2-6"])
 def test_retries_are_idempotent_and_visible(self):
  text=WORKFLOW.read_text()
  self.assertIn("already_current",text)
  self.assertIn("GITHUB_STEP_SUMMARY",text)
  self.assertIn("eod-freshness-${{ github.run_id }}",text)
  self.assertIn("needs_release",text)
  self.assertIn("automation/production-state.json",text)
  self.assertIn("services.scanner.verify_live_deployment",text)
  self.assertIn('--deployment-commit "${{ steps.audited_data_commit.outputs.deployment_commit }}"',text)
  self.assertNotIn('--deployment-commit "$GITHUB_SHA"',text)
  self.assertIn("verify_live_deployment persist --receipt-path live-verification.json",text)
  self.assertLess(text.index("Persist verified website deployment receipt"),text.index("Send deduplicated Discord daily digest"))
  self.assertIn("public/signal-history.json",text)
  self.assertIn("public/favorite-pattern.json",text)
  self.assertIn("public/signal-history-summary.json",text)
  self.assertIn("public/unified-v2-latest.json",text)
  self.assertIn("public/opportunity-ledger-latest.json",text)
  self.assertIn("public/market-etf-watch.json",text)
  self.assertIn("unified_v2_scan --published-latest",text)
  self.assertNotIn("services.scanner.experiment_catalog",text)
  self.assertIn("Refresh pre-deployment machine status",text)
  self.assertIn("docs/CURRENT_STATUS_ZH.md",text)
  self.assertIn("UPDATE_TRIGGER_SOURCE",text)
  self.assertIn("cloudflare_cron",text)
  self.assertIn("freshness_recovery",text)
  self.assertNotIn("--start 2026-07-01",text)
 def test_cloudflare_is_independent_primary_scheduler_and_monitor_recovers(self):
  config=(ROOT/"wrangler.eod-scheduler.jsonc").read_text()
  worker=(ROOT/"services/automation/eod_scheduler_worker.mjs").read_text()
  monitor=(WORKFLOW.parent/"eod-freshness-monitor.yml").read_text()
  deploy=(WORKFLOW.parent/"deploy-eod-scheduler.yml").read_text()
  self.assertIn('"name": "sage-vista-eod-scheduler"',config)
  self.assertIn('"37 4 * * *"',config)
  self.assertIn("isMorningDispatchTime",worker)
  self.assertIn('"RESEARCH_WORKFLOW": "research-lab.yml"',config)
  self.assertIn("GITHUB_ACTIONS_TOKEN",worker)
  self.assertNotIn("test-token-must-not-leak",worker)
  self.assertIn("actions: write",monitor)
  self.assertIn("trigger_source=freshness_recovery",monitor)
  self.assertIn("SAGE_VISTA_SCHEDULER_GITHUB_TOKEN",deploy)
 def test_code_changes_deploy_without_republishing_research(self):
  text=(WORKFLOW.parent/"deploy-site.yml").read_text()
  self.assertIn("push:",text);self.assertIn('"app/**"',text);self.assertNotIn('"research/**"',text)
  self.assertNotIn("services.scanner.experiment_catalog",text);self.assertNotIn("docs/EXPERIMENT_SUMMARY_ZH.md",text)
  self.assertIn("services.scanner.project_status",text);self.assertIn("docs/CURRENT_STATUS_ZH.md",text)
  self.assertIn('verify_live_deployment verify --url "$PRODUCTION_SITE_URL"',text)
  self.assertIn('--deployment-commit "${{ steps.production_head.outputs.deployment_commit }}"',text)
  self.assertNotIn('--deployment-commit "$GITHUB_SHA"',text)
  self.assertIn("website-deployment-receipt-${{ github.run_id }}",text)
  self.assertIn("verify_live_deployment persist --receipt-path live-verification.json",text)
  self.assertIn("[skip ci]",text)
  self.assertNotIn("live experiment catalog mismatch",text)
  self.assertNotIn("live backtest progress mismatch",text)

 def test_production_deployments_share_one_lock_and_one_receipt_writer(self):
  daily=WORKFLOW.read_text();site=(WORKFLOW.parent/"deploy-site.yml").read_text()
  groups=[re.search(r"concurrency:\s+group: ([^\n]+)",text).group(1) for text in (daily,site)]
  self.assertEqual(groups[1],"sage-vista-production-deploy")
  self.assertIn("|| 'sage-vista-production-deploy'",groups[0])
  self.assertIn("format('sage-vista-code-check-{0}', github.run_id)",groups[0])
  self.assertIn("github.event_name == 'push' || github.event_name == 'pull_request'",groups[0])
  for text in (daily,site):
   self.assertIn("cancel-in-progress: false",text)
   self.assertEqual(text.count("verify_live_deployment persist --receipt-path live-verification.json"),1)
   self.assertNotRegex(text,r"(?m)^\s*GITHUB_SHA:")
   self.assertNotIn('state.update({"as_of":receipt',text)

 def test_daily_deploys_the_commit_created_by_the_data_step(self):
  text=WORKFLOW.read_text()
  commit=text.index("name: Commit audited website data")
  output=text.index('echo "deployment_commit=$(git rev-parse HEAD)"')
  rebuild=text.index("name: Rebuild production website for deployment commit")
  deploy=text.index("name: Deploy production to Cloudflare Workers")
  verify=text.index("name: Verify live Cloudflare dates and audits")
  self.assertLess(commit,output);self.assertLess(output,rebuild);self.assertLess(rebuild,deploy);self.assertLess(deploy,verify)
  self.assertIn("id: audited_data_commit",text[commit:output])
  self.assertNotIn("exit 0",text[commit:output])
  self.assertIn("if ! git diff --cached --quiet; then",text[commit:output])
  self.assertIn('SAGE_DEPLOYMENT_COMMIT: ${{ steps.audited_data_commit.outputs.deployment_commit }}',text[rebuild:deploy])
  self.assertIn("run: npm run build",text[rebuild:deploy])

 def test_both_workflows_sync_latest_main_before_production_work(self):
  daily=WORKFLOW.read_text();site=(WORKFLOW.parent/"deploy-site.yml").read_text()
  for text,first_operation in ((daily,"name: Run fail-closed daily update"),(site,"name: Verify repository status snapshot is current")):
   checkout=text.index("uses: actions/checkout@v7")
   sync=text.index("name: Sync latest production main")
   operation=text.index(first_operation)
   self.assertLess(checkout,sync);self.assertLess(sync,operation)
   block=text[sync:operation]
   self.assertIn("git fetch origin main",block)
   self.assertIn("git switch --detach origin/main",block)

 def test_site_build_and_verification_use_synced_head(self):
  text=(WORKFLOW.parent/"deploy-site.yml").read_text()
  sync=text.index("name: Sync latest production main")
  build=text.index("name: Build and test website")
  deploy=text.index("name: Deploy existing audited data and website")
  verify=text.index("name: Verify live website and write deployment receipt")
  self.assertLess(sync,build);self.assertLess(build,deploy);self.assertLess(deploy,verify)
  self.assertIn('echo "deployment_commit=$(git rev-parse HEAD)"',text[sync:build])
  self.assertIn('SAGE_DEPLOYMENT_COMMIT: ${{ steps.production_head.outputs.deployment_commit }}',text[build:deploy])
  self.assertIn('--deployment-commit "${{ steps.production_head.outputs.deployment_commit }}"',text[verify:])
  self.assertNotIn('--deployment-commit "$GITHUB_SHA"',text)

 def test_both_deployments_upload_receipt_before_persisting_it(self):
  for text in (WORKFLOW.read_text(),(WORKFLOW.parent/"deploy-site.yml").read_text()):
   upload=text.index("name: Upload deployment receipt")
   persist=text.index("verify_live_deployment persist --receipt-path live-verification.json")
   self.assertLess(upload,persist)
   block=text[upload:persist]
   self.assertIn("website-deployment-receipt-${{ github.run_id }}",block)
   self.assertIn("path: live-verification.json",block)
   self.assertIn("retention-days: 30",block)
 def test_historical_backfill_is_isolated_from_daily_delivery(self):
  backfill=(WORKFLOW.parent/"unified-v2-backfill.yml").read_text()
  self.assertIn("workflow_dispatch",backfill)
  self.assertNotIn("schedule:",backfill)
  self.assertIn("--replace",backfill)
  self.assertLess(backfill.index("git pull --rebase origin main"),backfill.index("merge_unified_v2_reports"))
  nightly=(WORKFLOW.parent/"nightly-backtest.yml").read_text()
  self.assertIn('cron: "30 11 * * *"',nightly)
  self.assertIn("services.scanner.backtest_progress plan",nightly)
  self.assertIn("services.scanner.project_status",nightly)
  self.assertNotIn("gh workflow run deploy-site.yml",nightly)
  self.assertIn("one older natural week",nightly)
  self.assertIn("weekly checkpoint",nightly)
  self.assertIn("failure does not advance progress",nightly)
  self.assertNotIn("timeout-minutes",nightly)
 def test_nightly_commits_every_opportunity_ledger_output(self):
  # 30 Aug-24 Sep: the latest view was written but not staged, so every nightly
  # commit failed at git pull --rebase and backtest progress stopped.
  from services.scanner import opportunity_ledger
  nightly=(WORKFLOW.parent/"nightly-backtest.yml").read_text()
  commit=nightly.split("name: Commit the successful week and its next cursor",1)[1].split("      - name:",1)[0]
  for path in (opportunity_ledger.DEFAULT_OUT,opportunity_ledger.DEFAULT_LATEST_OUT):
   self.assertIn(str(path),commit.split("git commit",1)[0])
  self.assertLess(commit.index("git status --porcelain"),commit.index("git pull --rebase"))

 def test_saved_week_recovery_does_not_recalculate_history(self):
  recovery=(WORKFLOW.parent/"recover-unified-v2-backfill.yml").read_text()
  self.assertIn("gh run download",recovery)
  self.assertIn("merge_unified_v2_reports",recovery)
  self.assertNotIn("unified_v2_scan --start",recovery)

 def test_candidate_release_requires_successful_same_day_bundle(self):
  import json,os,subprocess,sys,tempfile,textwrap
  text=WORKFLOW.read_text()
  block=text.split('name: Refresh candidate ranking and persistent watch state',1)[1].split('      - name:',1)[0]
  script=textwrap.dedent(block.split("python3 - <<'PYCODE'",1)[1].split('          PYCODE',1)[0])
  with tempfile.TemporaryDirectory() as directory:
   root=pathlib.Path(directory);out=root/'outputs'
   (root/'public').mkdir()
   target='2026-09-08'
   for name in ('market-etf-watch','industry-radar','cr056-ranking','daily-shape-picker','market-internals'):
    (root/'public'/f'{name}.json').write_text(json.dumps({'as_of':target,'display_context':{'as_of':target}}))
   env={**os.environ,'GITHUB_OUTPUT':str(out),'LEGACY_RELEASE':'false','BACKGROUND_CHANGED':'false','TARGET_AS_OF':target}
   (root/'picker-update-result.json').write_text(json.dumps({'result':'updated','as_of':target,'changed':False}))
   (root/'market-update-result.json').write_text(json.dumps({'result':'updated','as_of':target,'changed':False}))
   from services.scanner.market_external import run as build_external
   build_external(target,out=root/'public/market-external.json',state=root/'archive',fetcher=lambda _:b'DATE,CLOSE\n09/08/2026,15\n')
   (root/'market-external-update-result.json').write_text(json.dumps({'result':'updated','as_of':target,'changed':False}))
   from services.scanner.market_cockpit import run as build_cockpit
   def missing_source(*args):raise OSError('fixture: provider unavailable')
   build_cockpit(target,out=root/'public/market-cockpit.json',state=root/'cockpit-archive',collector=missing_source)
   (root/'market-cockpit-update-result.json').write_text(json.dumps({'result':'updated','as_of':target,'changed':False}))
   env['PYTHONPATH']=str(WORKFLOW.parents[2])

   def run(result):
    (root/'cr056-update-result.json').write_text(json.dumps(result))
    if out.exists():out.unlink()
    return subprocess.run([sys.executable,'-c',script],cwd=root,env=env,capture_output=True,text=True)
   good={'result':'updated','as_of':target,'changed':True,'cache_ready':True}
   self.assertEqual(run(good).returncode,0)
   self.assertIn('needs_release=true',out.read_text())
   market_path=root/'market-update-result.json';saved_market=market_path.read_text()
   market_path.write_text(json.dumps({'result':'updated','as_of':'2026-09-04','changed':True}))
   self.assertNotEqual(run(good).returncode,0);self.assertFalse(out.exists())
   market_path.write_text(saved_market)
   picker_path=root/'picker-update-result.json';saved_picker=picker_path.read_text()
   picker_path.write_text(json.dumps({'result':'updated','as_of':'2026-09-04','changed':True}))
   self.assertNotEqual(run(good).returncode,0);self.assertFalse(out.exists())
   picker_path.write_text(saved_picker)
   for result in ({**good,'result':'retained_previous'},{**good,'as_of':'2026-09-04'}):
    self.assertNotEqual(run(result).returncode,0)
    self.assertFalse(out.exists())
   for name in ('market-etf-watch','industry-radar','cr056-ranking','daily-shape-picker','market-internals','market-external'):
    path=root/'public'/f'{name}.json';before=path.read_text()
    path.write_text(json.dumps({'as_of':'2026-09-04','display_context':{'as_of':target}}))
    self.assertNotEqual(run(good).returncode,0);self.assertFalse(out.exists())
    path.write_text(before)
   (root/'public/industry-radar.json').write_text(json.dumps({'as_of':target,'display_context':{'as_of':'2026-09-04'}}))
   self.assertNotEqual(run(good).returncode,0);self.assertFalse(out.exists())
  blocks={b.splitlines()[0]:b for b in text.split('      - name: ')[1:]}
  for name in ('Commit audited website data','Run all Python tests','Run production build and rendered tests','Deploy production to Cloudflare Workers'):
   self.assertIn("steps.candidate_update.outputs.needs_release == 'true'",blocks[name])
  self.assertIn('public/cr056-ranking.json automation/cr056-watch-state.json.gz',blocks['Commit audited website data'])
  artifact=blocks['Upload candidate derived audit only']
  self.assertNotIn('/cache',artifact);self.assertNotIn('eodhd-cache',artifact);self.assertNotIn('/bulk',artifact)
  self.assertIn('daily-report.json.gz',artifact)
  self.assertIn("steps.update_result.outputs.needs_release == 'true'",blocks['Send deduplicated Discord daily digest'])


class CandidatePreviewBoundaryTests(unittest.TestCase):
 def test_candidate_preview_cannot_publish_or_notify(self):
  text=WORKFLOW.read_text().split('  candidate_preview:',1)[1]
  self.assertIn('contents: read',text)
  self.assertIn('actions/cache/restore@v4',text)
  self.assertNotIn('actions/cache/save',text)
  for mutation in ('git push','deploy:cloudflare','discord_daily_digest'):
   self.assertNotIn(mutation,text)
  self.assertIn('services.scanner.cr056_daily',text)
  self.assertIn('before-watch.json.gz',text)
