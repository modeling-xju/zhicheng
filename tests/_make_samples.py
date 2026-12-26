import sys
from pathlib import Path
sys.path.insert(0, '.')
from app.store import Store
from app import presenter

out = Path('docs/prompt-samples')
store = Store('data/workshop.db')
mapping = {'privacy': 'A01-脱敏预检.md', 'database': 'A05-数据库设计.md', 'change': 'A12-变更清单.md', 'feedback': 'A13-反馈迭代.md'}
detail = presenter.project_detail(store, 'p_demo_main')
proj = detail['project']; data = proj['data']
for key, fn in mapping.items():
    p = presenter.prompt_record(store, 'p_demo_main', key)
    head = f"# {p['agent_id']} {p['agent_name']} 提示词｜{data['name']}（{proj['code']}）· v{p['version']} · {p['tokens']}/{p['budget']} tokens · 质检 {p['quality']['score']}"
    note = f"> 由「智程提示词工坊」按档案 v{proj['metadata_version']} 生成；以下为完整可复制正文（含绑定注释与共享缓存前缀）。"
    (out / fn).write_text(f"{head}\n\n{note}\n\n---\n\n{p['text']}\n", encoding='utf-8', newline='\n')
    c = p.get('cache') or {}
    print(fn, 'v'+str(p['version']), p['tokens'], 'key:', c.get('key'), 'prefix:', c.get('prefix_tokens'), 'chars:', c.get('prefix_chars'), 'aligned:', c.get('aligned'))
