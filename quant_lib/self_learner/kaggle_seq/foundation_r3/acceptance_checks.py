"""Explicit statistical acceptance check; never hide MC condition behind unit-test PASS."""
import json
from .common import OUT,save
from .ledger import append

def main():
    v=json.loads((OUT/'MAXT_VALIDATION.json').read_text());okay=v['null_rw_fwer']<=.05
    result={'status':'PASS' if okay else 'CONDITION_NOT_MET','criterion':'frozen correlated-null empirical maxT FWER<=0.05','observed':v['null_rw_fwer'],'rejections':v['null_rw_any_rejections'],'repetitions':v['repetitions'],'wilson95':v['null_rw_wilson95'],'implementation_unit_tests_are_separate':True,'no_seed_or_threshold_change':True,'Holm_remains_only_promotion_gate':True}
    save('STATISTICAL_ACCEPTANCE.json',result);append('MAXT_EMPIRICAL_ACCEPTANCE',result['status'],result)
if __name__=='__main__':main()
