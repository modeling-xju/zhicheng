import json, re
from pathlib import Path
base = Path('docs/acceptance/jinfengming/after')
idx = json.loads((base/'prompts-index.json').read_text(encoding='utf-8'))
files = {'A01':'A01-privacy.md','A02':'A02-requirements.md','A03':'A03-evm.md','A04':'A04-diagrams.md','A05':'A05-database.md','A06':'A06-frontend.md','A07':'A07-backend.md','A08':'A08-version.md','A09':'A09-logging.md','A10':'A10-security.md','A11':'A11-docs.md','A12':'A12-change.md','A13':'A13-feedback.md'}
name = '基于 Spring Boot + Vue 的高校乒乓球赛事管理系统的设计与实现'
mods = ['高校信息管理','参赛人员与赛事管理','比赛成绩管理','积分与排名管理','赛事公告与数据统计']
ents = ['高校','用户','赛事','报名','比赛成绩','积分排名','公告']
pii = ['金凤鸣','20232501063','卢鑫培','18463902203','lin@example.edu.cn']  # 138****8000 是允许的脱敏示例，不计 PII
demo = ['拾光集市','实验室设备预约','商品发布','购物车','秒杀','收货地址','二手交易','校园二手']
for x in idx:
    txt = (base/'prompts'/files[x['id']]).read_text(encoding='utf-8')
    issues=[]
    if x['tokens'] > x['budget']: issues.append('over-budget')
    if (x.get('quality') or {}).get('status') != 'pass': issues.append('qc-'+str((x.get('quality') or {}).get('status')))
    if '\\n' in txt: issues.append('literal-backslash-n')
    if re.search(r'\{[a-z_]+\}', txt): issues.append('placeholder')
    for p in pii:
        if p in txt: issues.append('pii:'+p)
    for d in demo:
        if d in txt: issues.append('demo:'+d)
    if x['id'] in ('A06','A07'):
        for r in ['系统管理员','赛事工作人员','普通用户']:
            if r not in txt: issues.append('role-missing:'+r)
    print(f"{x['id']} {x['tokens']}/{x['budget']} qc={(x.get('quality') or {}).get('score')} issues={issues or 'none'}")
for key,fn,need in [('A04','A04-diagrams.md',ents),('A05','A05-database.md',['match_results','events','users','registrations']),('A06','A06-frontend.md',mods[:3]),('A07','A07-backend.md',['Spring Boot','player','opponent']),('A08','A08-version.md',['mvn spring-boot:run','0.1.0','MySQL']),('A11','A11-docs.md',['0.1.0']),('A13','A13-feedback.md',[])]:
    txt=(base/'prompts'/fn).read_text(encoding='utf-8')
    miss=[n for n in need if n not in txt]
    print(key,'missing:',miss or 'none')
print('name count total:', sum((base/'prompts'/files[x['id']]).read_text(encoding='utf-8').count(name) for x in idx))
