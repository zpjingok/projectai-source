"""Explicit r2 amendment for numeric role ties; preserve frozen r1 byte for byte."""
import copy,json
from .common import OUT,HANDOFF,sha,utcnow
from .ledger import Ledger

def main():
    original=json.loads((OUT/'PROTOCOL.json').read_text());r2=copy.deepcopy(original);r2['version']='foundation_v2_protocol_r2';r2['revision_from_v1']=2;r2['amendment']='only deterministic numeric M3 role tie handling; B0/statistics/thresholds/family/cohort unchanged';r2['numeric_role_tie']={'absolute_tolerance':1e-9,'relative_tolerance':1e-9,'rule':'smallest MA pool index among scores within tolerance of maximum','reason':'raw dimensionless role ranks differ only by floating cancellation under affine transforms; not fitted or searched'}
    doc=(OUT/'PROTOCOL.md').read_text().replace('冻结协议 r1','冻结协议 r2',1)+'\n## r2 amendment\n\n仅新适配层M3角色选择增加数值并列处理：dimensionless score与最大值在atol=rtol=1e-9内视为并列，取最小MA池序号。未搜索/拟合此容差；修复真实尺度测试失败，v1代码不改。B0、统计规格、样本门槛和90比较家族与r1逐项相同；已完成B0按r1冻结执行，不把r2时间倒填为拟合前。r1文件永久保留。\n'
    for base in (OUT,HANDOFF):
        dest=base/'protocol_r2';dest.mkdir(exist_ok=False)
        with (dest/'PROTOCOL.json').open('x') as f:f.write(json.dumps(r2,indent=2,ensure_ascii=False))
        with (dest/'PROTOCOL.md').open('x') as f:f.write(doc)
    metadata={'version':r2['version'],'frozen_at_utc':utcnow(),'sha256_json':sha(OUT/'protocol_r2/PROTOCOL.json'),'sha256_md':sha(OUT/'protocol_r2/PROTOCOL.md'),'parent_json_sha256':sha(OUT/'PROTOCOL.json'),'unchanged_B0_statistics':True}
    for base in (OUT,HANDOFF):
        with (base/'protocol_r2/FREEZE.json').open('x') as f:f.write(json.dumps(metadata,indent=2))
    with (OUT/'ACTIVE_PROTOCOL.json').open('x') as f:f.write(json.dumps({'relative_path':'protocol_r2/PROTOCOL.json',**metadata},indent=2))
    Ledger().append('PROTOCOL_FREEZE_AMENDMENT','FROZEN',metadata,family='representation_increment',config={'version':r2['version'],'protocol_sha256':metadata['sha256_json'],'task':'same-cohort barrier delta AUC'})
if __name__=='__main__':main()
