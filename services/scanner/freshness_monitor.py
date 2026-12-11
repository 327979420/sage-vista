"""Independent repository-freshness audit for the completed EOD provider date."""
import argparse,json,pathlib
from datetime import datetime,timezone

from .eodhd import latest_reference_day

def expected_day(provider_latest,settled):
 """Oldest date the repository may show: the provider's latest bar once it is settled.

 A provider can serve a provisional bar minutes after the close, while the normal
 publish runs in the 23:30-04:30 UTC window; a late scheduled check before then
 must not call yesterday's data stale.
 """
 return min(provider_latest,settled) if settled else provider_latest

def evaluate(provider_latest,status,settled=None):
 expected=expected_day(provider_latest,settled)
 dates={"source":status.get("source_latest_complete_date"),"tracker":status.get("tracker_as_of"),"radar":status.get("radar_as_of"),"factor_snapshot":status.get("factor_snapshot_as_of"),"industry_radar":status.get("industry_radar_as_of"),"market_context":status.get("market_context_as_of"),"signal_history":status.get("signal_history_as_of")}
 # Older production states may not have the snapshot field; that is itself stale
 # after the snapshot integration is deployed.
 # Dates must agree with each other and lie between the settled day and the
 # provider's latest bar (a publish of the still-provisional bar is allowed).
 values=set(dates.values())
 shown=values.pop() if len(values)==1 else None
 synchronized=isinstance(shown,str) and expected<=shown<=provider_latest
 safe=status.get("future_data_used") is False and status.get("data_dates_match") is True
 return {"result":"fresh" if synchronized and safe else "stale","provider_latest":provider_latest,"expected":expected,"repository_date":shown if synchronized else None,"repository_dates":dates,"data_dates_match":synchronized,"future_data_used":status.get("future_data_used"),"checked_at":datetime.now(timezone.utc).isoformat()}

def evaluate_live(provider_latest, status, candidate, market, industry, settled=None):
 result = evaluate(provider_latest, status, settled)
 day = result['repository_date'] or result['expected']
 from services.contracts.cr056_policy import POLICY_VERSION, POLICY_FINGERPRINT
 checks = {
  'candidate_date': candidate.get('as_of') == day,
  'candidate_policy': candidate.get('policy_version') == POLICY_VERSION and candidate.get('policy_fingerprint') == POLICY_FINGERPRINT,
  'candidate_refresh': candidate.get('refresh_status', {}).get('status') in ('current', 'updated'),
  'market_date': market.get('as_of') == day,
  'industry_date': industry.get('as_of') == day and industry.get('display_context', {}).get('as_of') == day,
 }
 result['live_checks'] = checks
 if not all(checks.values()): result['result'] = 'stale'
 return result


def run(status_path="public/update-status.json", url=None, now=None):
 from research.lab.calendars import settled_session
 provider_latest = latest_reference_day()
 settled = settled_session("XNYS", now or datetime.now(timezone.utc))
 status = json.loads(pathlib.Path(status_path).read_text())
 result = evaluate(provider_latest, status, settled)
 if url:
  from .verify_live_deployment import fetch
  key = datetime.now(timezone.utc).isoformat()
  try:
   live = evaluate_live(provider_latest, *[fetch(url, path, key, attempts=1) for path in
     ('update-status.json', 'cr056-ranking.json', 'market-etf-watch.json', 'industry-radar.json')], settled=settled)
   result['live'] = live
   if live['result'] != 'fresh': result['result'] = 'stale'
  except Exception as error:
   result['result'] = 'stale'
   result['live'] = {'result':'unavailable','reason':type(error).__name__}
 return result

if __name__=="__main__":
 parser=argparse.ArgumentParser();parser.add_argument("--status",default="public/update-status.json")
 parser.add_argument("--url")
 args=parser.parse_args();print(json.dumps(run(args.status,args.url),ensure_ascii=False,indent=2))
