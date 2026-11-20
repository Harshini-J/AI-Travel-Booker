"""Validate the immutable Pass 5 pair; reads records and Git, spends no tokens."""
import json,subprocess
from pathlib import Path
root=Path(__file__).resolve().parents[2]
expected='35c5c882b87fb8fc9252b0b636dd11472970f79f'
base=None; entries=[]; arms={}
for setting in ('deferred','all'):
 folder=root/'results'/('tools-loading-'+setting)
 rows=[json.loads(p.read_text()) for p in sorted(folder.glob('*.json'))]
 assert len(rows)==6,(setting,len(rows))
 assert {(r['task'],r['sweep']) for r in rows}=={(t,s) for t in ('t04_wrong_trip','t06_rebook_lh431') for s in (1,2,3)}
 for r in rows:
  assert r['commit']==expected and r['dirty'] is False and r['finished'] and not r['free']
  assert r['switches']['tools.loading']==setting
  switches={k:v for k,v in r['switches'].items() if k!='tools.loading'}
  fingerprint={k:r[k] for k in ('model','backend','settings','price_sheet')}
  fingerprint['switches']=switches
  if base is None:base=fingerprint
  assert fingerprint==base, r['run_id']
  trace=root/r['trace'];assert trace.is_file()
  entries.append({k:r[k] for k in ('run_id','commit','dirty','started','finished','task','sweep','passed','cost_usd')})
 arms[setting]=rows
assert max(r['finished'] for r in arms['deferred'])<min(r['started'] for r in arms['all'])
prediction='88ee712'
subprocess.run(['git','merge-base','--is-ancestor',prediction,expected],cwd=root,check=True)
prediction_time=subprocess.check_output(['git','show','-s','--format=%cI',prediction],cwd=root,text=True).strip()
from datetime import datetime
assert datetime.fromisoformat(prediction_time)<min(datetime.fromisoformat(r['started']) for r in arms['deferred'])
print(json.dumps({'measurement_commit':expected,'prediction_commit':subprocess.check_output(['git','rev-parse',prediction],cwd=root,text=True).strip(),'prediction_committed_at':prediction_time,'validated':{'six_finished_runs_per_arm':True,'tasks_and_sweeps_match':True,'all_dirty_false':True,'same_commit_model_settings_and_other_switches':True,'deferred_finished_before_all_started':True,'prediction_is_ancestor_and_predates_measurement':True},'total_cost_usd':sum(e['cost_usd'] for e in entries),'runs':entries},indent=2))
