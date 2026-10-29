"""Rebuild navigable history from immutable snapshots and audit document links.

Run from any directory with Python 3. Standard library only; no application imports.
--build writes derived history/audit files. Default verifies without modifying files.
"""
from pathlib import Path
from urllib.parse import unquote
import argparse
import hashlib
import json
import os
import re

BASE = Path(__file__).resolve().parent
ROOT = BASE.parents[2]
LINK = re.compile(r'!?\[[^\]\n]*\]\((<[^>]+>|[^)\n]+)\)')
HEAD = re.compile(r'^(#{1,6}) (.+)$', re.M)
SOURCES = [
    ('研究交接原文.md.txt', 'strategy-research-v2/handoff.md', '研究交接完整历史.md', 'h'),
    ('交接索引原文.md.txt', 'handoff/README.md', '交接索引完整历史.md', 'i'),
]

def resolve(target, source):
    target = unquote(target.strip('<>'))
    if target.startswith(('https://', 'http://', 'mailto:')):
        return 'external_not_checked', None, ''
    path, sep, fragment = target.partition('#')
    if path.startswith('E:/BaiduSyncdisk/ProjectAI/123/'):
        dest = ROOT / path.split('/123/', 1)[1]
        kind = 'windows_mapped' if dest.exists() else 'missing_windows'
    elif re.match(r'^[A-Za-z]:[/\\]', path):
        return 'missing_windows', None, fragment
    else:
        dest = (source.parent / path).resolve() if path else source
        kind = 'local' if dest.exists() else 'missing_local'
    return kind, dest, fragment

def derive(snapshot, original, output, prefix):
    raw = (BASE / snapshot).read_bytes()
    text = raw.decode('utf-8')
    rows = []
    def convert(match):
        target = match.group(1).strip('<>')
        kind, dest, frag = resolve(target, ROOT / original)
        row = {'source': original, 'line': text.count('\n', 0, match.start()) + 1,
               'original': target, 'status': kind}
        if dest is not None:
            row['resolved'] = os.path.relpath(dest, ROOT)
        if kind.startswith('missing'):
            # Preserve the exact original target as text, not a deceptively clickable link.
            label = match.group(0).split('](', 1)[0].lstrip('![')
            result = f'{label}（本机未找到；原链接：`{target}`；见本目录链接核对记录）'
        elif kind == 'external_not_checked':
            result = match.group(0)
        else:
            new = os.path.relpath(dest, BASE) + ('#' + frag if frag else '')
            row['rebased'] = new
            result = match.group(0).replace(match.group(1), '<' + new + '>')
        row['replacement'] = result
        rows.append(row)
        return result
    body = LINK.sub(convert, text)
    headings = []
    original_heads = list(HEAD.finditer(text))
    def anchor(match):
        n = len(headings) + 1
        item = {'id': f'{prefix}{n:03d}', 'title': match.group(2),
                'original_line': text.count('\n', 0, original_heads[n-1].start()) + 1}
        headings.append(item)
        return f'<a id="{item["id"]}"></a>\n\n' + match.group(0)
    body = HEAD.sub(anchor, body)
    header = (f'# 完整历史存档：{original}\n\n'
              '归档日期：2026-10-26（America/Los_Angeles）。原记录日期与时区不改。\n\n'
              '**本文件保存历史，不作为当前状态。** 正文、先后顺序、失败记录和数值全部保留；'
              '只添加导航锚点、重定位链接，并将本机缺失目标明确标注。原文中代码形式的路径仍按原项目根或原章节语境解释。'
              '外部链接未联网验证；文件存在不等于已重新执行其验收。\n\n'
              f'[逐字节原文]({snapshot}) · [目录与整理说明](README.md) · '
              '[链接核对记录](链接核对记录.md) · [当前交接](../../../strategy-research-v2/handoff.md)\n\n---\n\n')
    return header + body, rows, headings, hashlib.sha256(raw).hexdigest()

def check_links(path, text=None):
    if text is None:
        text = path.read_text(encoding='utf-8')
    results = []
    for match in LINK.finditer(text):
        target = match.group(1).strip('<>')
        kind, dest, frag = resolve(target, path)
        record = {'file': os.path.relpath(path, ROOT), 'line': text.count('\n', 0, match.start()) + 1,
                  'target': target, 'status': kind}
        if kind == 'local' and frag:
            content = dest.read_text(encoding='utf-8')
            explicit = re.findall(r'<a\s+(?:id|name)="([^"]+)"', content)
            automatic = [re.sub(r'[^\w\-\s]', '', m.group(2).lower()).replace(' ', '-') for m in HEAD.finditer(content)]
            if frag not in explicit + automatic:
                record['status'] = 'missing_anchor'
        results.append(record)
    return results

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--build', action='store_true')
    args = parser.parse_args()
    mapping, sections, hashes = [], {}, {}
    for snapshot, original, output, prefix in SOURCES:
        text, rows, heads, digest = derive(snapshot, original, output, prefix)
        if args.build:
            (BASE / output).write_text(text, encoding='utf-8')
        assert (BASE / output).read_text(encoding='utf-8') == text, output + ': history differs'
        mapping.extend(rows)
        sections[output] = heads
        hashes[snapshot] = digest
    missing = [r for r in mapping if r['status'].startswith('missing')]
    requirements_before = (BASE / '需求原文.md.txt').read_bytes()
    requirements_now = (ROOT / '行情标注研究界面_需求.md').read_bytes()
    assert requirements_now.endswith(requirements_before), 'existing requirements changed'
    requirements_added = requirements_now[:-len(requirements_before)].decode('utf-8')
    assert (ROOT / 'WORKFLOW.md').read_bytes() == (BASE / '流程原文.md.txt').read_bytes(), 'workflow changed'
    assert len(re.findall(r'^\| U\d\d \|', (ROOT / 'strategy-research-v2/handoff.md').read_text(), re.M)) == 18
    if args.build:
        (BASE / 'link-map.json').write_text(json.dumps(mapping, ensure_ascii=False, indent=2) + '\n')
        (BASE / 'section-map.json').write_text(json.dumps(sections, ensure_ascii=False, indent=2) + '\n')
        report = ['# 链接核对记录', '', '核对日期：2026-10-26（America/Los_Angeles）。', '',
                  '范围：整理前研究交接及交接索引的全部 Markdown 链接；当前交接、索引和本次归档的新增导航另由脚本校验。普通代码文本中的路径不是 Markdown 链接，保留原文和上下文，不伪称全部可运行。', '',
                  f'原文链接共 {len(mapping)} 处；本机缺失目标 {len(missing)} 处。完整逐项映射见 [link-map.json](link-map.json)。', '',
                  '存在的本地目标保持原目标身份并重算相对路径；可明确对应本项目的 Windows 路径改为本地路径。以下缺失均在整理前已存在，不是本次迁移造成；可读历史保留标签与原路径，改为明确的缺失提示。没有重新生成、替换或删除证据。', '',
                  '| 原文件 / 行 | 原链接 | 处理与限制 |', '|---|---|---|']
        for row in missing:
            report.append(f'| `{row["source"]}:{row["line"]}` | `{row["original"]}` | 本机未找到，保留原始引用；需要旧设备或备份补齐后才能核验。 |')
        report += ['', '缺失 SVG 的同名 PNG 与 JSON 在本机仍存在，可从完整历史该段查看；这不证明 SVG 与现存图片等价。Windows 旧研究目录缺失不代表历史研究不存在，也不能由当前候选代替原版本。', '',
                   '外部 GitHub Release 链接仅保留，未联网检查权限、附件或远端版本。所有部署、测试、采集结果均引用原记录，本次没有重跑业务验收。', '',
                   '复核命令（只读）：`python3 handoff/archive/20261026-交接文档整理/verify_archive.py`。', '']
        (BASE / '链接核对记录.md').write_text('\n'.join(report), encoding='utf-8')
    docs = [ROOT / 'strategy-research-v2/handoff.md', ROOT / 'handoff/README.md']
    docs += list(BASE.glob('*.md'))
    checks = [r for doc in docs for r in check_links(doc)]
    checks += check_links(ROOT / '行情标注研究界面_需求.md', requirements_added)
    broken = [r for r in checks if r['status'].startswith('missing')]
    result = {'history_reconstruction_equal': True, 'existing_requirements_byte_preserved': True,
              'workflow_byte_unchanged': True, 'unresolved_groups': 18, 'snapshot_sha256': hashes,
              'history_sections': {k: len(v) for k,v in sections.items()},
              'original_link_count': len(mapping), 'preexisting_missing_link_count': len(missing),
              'checked_document_links': len(checks), 'broken_links': broken,
              'external_links_not_network_checked': sum(r['status']=='external_not_checked' for r in checks)}
    if args.build:
        (BASE / 'verification.json').write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps({k:v for k,v in result.items() if k != 'snapshot_sha256'}, ensure_ascii=False, indent=2))
    assert not broken, 'broken document links'

if __name__ == '__main__':
    main()
