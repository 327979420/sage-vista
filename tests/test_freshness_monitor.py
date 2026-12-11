import unittest
from services.scanner.freshness_monitor import evaluate, evaluate_live

class FreshnessMonitorTests(unittest.TestCase):
 def status(self,date="2026-08-26"):
  return {"source_latest_complete_date":date,"tracker_as_of":date,"radar_as_of":date,"factor_snapshot_as_of":date,"industry_radar_as_of":date,"market_context_as_of":date,"signal_history_as_of":date,"data_dates_match":True,"future_data_used":False}

 def test_fresh_repository_passes(self):
  result=evaluate("2026-08-26",self.status())
  self.assertEqual(result["result"],"fresh")
  self.assertTrue(result["data_dates_match"])

 def test_missed_daily_cron_is_detected(self):
  result=evaluate("2026-08-26",self.status("2026-08-25"))
  self.assertEqual(result["result"],"stale")
  self.assertFalse(result["data_dates_match"])

 def test_missing_snapshot_or_failed_leakage_audit_is_stale(self):
  missing=self.status();missing.pop("factor_snapshot_as_of")
  unsafe=self.status();unsafe["future_data_used"]=True
  self.assertEqual(evaluate("2026-08-26",missing)["result"],"stale")
  self.assertEqual(evaluate("2026-08-26",unsafe)["result"],"stale")

 def test_online_old_date_or_old_policy_is_stale_even_when_repository_is_fresh(self):
  from services.contracts.cr056_policy import POLICY_VERSION, POLICY_FINGERPRINT
  day='2026-09-08'
  candidate={'as_of':day,'policy_version':POLICY_VERSION,'policy_fingerprint':POLICY_FINGERPRINT,'refresh_status':{'status':'current'}}
  market={'as_of':day};industry={'as_of':day,'display_context':{'as_of':day}}
  self.assertEqual(evaluate_live(day,self.status(day),candidate,market,industry)['result'],'fresh')
  self.assertEqual(evaluate_live(day,self.status(day),{**candidate,'refresh_status':{'status':'updated'}},market,industry)['result'],'fresh')
  for change in ({'as_of':'2026-09-04'},{'policy_fingerprint':'old'},{'refresh_status':{'status':'failed'}}):
   self.assertEqual(evaluate_live(day,self.status(day),{**candidate,**change},market,industry)['result'],'stale')

 def test_late_check_after_close_does_not_flag_unsettled_bar(self):
  # 2026-12-11 21:16 UTC: provider already served a provisional 12-11 bar, site showed 12-10 (#195).
  result=evaluate("2026-12-11",self.status("2026-12-10"),settled="2026-12-10")
  self.assertEqual(result["result"],"fresh")
  self.assertEqual(result["expected"],"2026-12-10")

 def test_publish_of_provisional_bar_inside_window_is_fresh(self):
  # ~02:00 UTC: the 00:30 publish already shows 12-11 before the window closes.
  self.assertEqual(evaluate("2026-12-11",self.status("2026-12-11"),settled="2026-12-10")["result"],"fresh")

 def test_settled_day_missing_after_window_is_stale(self):
  result=evaluate("2026-12-11",self.status("2026-12-10"),settled="2026-12-11")
  self.assertEqual(result["result"],"stale")
  self.assertEqual(result["expected"],"2026-12-11")

 def test_provider_behind_calendar_keeps_provider_date(self):
  self.assertEqual(evaluate("2026-12-10",self.status("2026-12-10"),settled="2026-12-11")["result"],"fresh")

 def test_repository_ahead_of_provider_or_mixed_dates_is_stale(self):
  self.assertEqual(evaluate("2026-12-10",self.status("2026-12-11"),settled="2026-12-10")["result"],"stale")
  mixed=self.status("2026-12-10");mixed["radar_as_of"]="2026-12-11"
  self.assertEqual(evaluate("2026-12-11",mixed,settled="2026-12-10")["result"],"stale")

 def test_live_files_follow_the_shown_date(self):
  from services.contracts.cr056_policy import POLICY_VERSION, POLICY_FINGERPRINT
  day='2026-12-10'
  candidate={'as_of':day,'policy_version':POLICY_VERSION,'policy_fingerprint':POLICY_FINGERPRINT,'refresh_status':{'status':'current'}}
  market={'as_of':day};industry={'as_of':day,'display_context':{'as_of':day}}
  self.assertEqual(evaluate_live('2026-12-11',self.status(day),candidate,market,industry,settled=day)['result'],'fresh')
  self.assertEqual(evaluate_live('2026-12-11',self.status(day),{**candidate,'as_of':'2026-12-09'},market,industry,settled=day)['result'],'stale')

 def test_run_uses_settled_session_for_the_clock(self):
  import datetime as dt,json,tempfile
  from unittest import mock
  from services.scanner import freshness_monitor
  with tempfile.NamedTemporaryFile("w",suffix=".json",delete=False) as f:json.dump(self.status("2026-12-10"),f)
  with mock.patch.object(freshness_monitor,"latest_reference_day",return_value="2026-12-11"):
   late=freshness_monitor.run(f.name,now=dt.datetime(2026,12,11,21,16,tzinfo=dt.timezone.utc))
   after=freshness_monitor.run(f.name,now=dt.datetime(2026,12,12,4,37,tzinfo=dt.timezone.utc))
  self.assertEqual((late["result"],late["expected"]),("fresh","2026-12-10"))
  self.assertEqual((after["result"],after["expected"]),("stale","2026-12-11"))

if __name__=="__main__":unittest.main()
