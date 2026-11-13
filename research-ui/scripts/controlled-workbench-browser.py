#!/usr/bin/python3
"""Lightweight direct workbench inspector for Claude Code.
Zero VM overhead, purely local, compatible with existing capture/status calls.
"""
import argparse
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import subprocess
import sys
import urllib.request


TARGET_URL = 'http://127.0.0.1:8780/'
STATE_ROOT = Path('/Users/zpjing/Downloads/ProjectAI/ClaudeCodeData')


class SimpleHTMLTextExtractor(HTMLParser):
    def __init__(self):
        super().__init__()
        self.title = ''
        self.texts = []
        self._in_title = False
        self._skip = False

    def handle_starttag(self, tag, attrs):
        if tag in ('script', 'style', 'noscript'):
            self._skip = True
        elif tag == 'title':
            self._in_title = True

    def handle_endtag(self, tag):
        if tag in ('script', 'style', 'noscript'):
            self._skip = False
        elif tag == 'title':
            self._in_title = False

    def handle_data(self, data):
        if self._in_title:
            self.title += data.strip()
        elif not self._skip:
            text = data.strip()
            if text:
                self.texts.append(text)


def inspect_page(url: str = TARGET_URL):
    req = urllib.request.Request(
        url,
        headers={'User-Agent': 'WorkbenchInspector/1.0'}
    )
    with urllib.request.urlopen(req, timeout=5) as response:
        html = response.read().decode('utf-8', errors='replace')

    parser = SimpleHTMLTextExtractor()
    parser.feed(html)
    return {
        'url': url,
        'title': parser.title or '策略研究台',
        'text': '\n'.join(parser.texts)
    }


def try_screenshot(out_png: Path, url: str = TARGET_URL, window_size: str = '1440,900'):
    chrome = Path('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome')
    if not chrome.exists():
        return
    profile = STATE_ROOT / 'browser-profile'
    bt = STATE_ROOT / 'tmp'
    profile.mkdir(parents=True, exist_ok=True, mode=0o700)
    bt.mkdir(parents=True, exist_ok=True, mode=0o700)
    env = os.environ.copy()
    for proxy_var in ('HTTP_PROXY', 'HTTPS_PROXY', 'http_proxy', 'https_proxy'):
        env.pop(proxy_var, None)
    env['TMPDIR'] = str(bt)
    env['MAC_CHROMIUM_TMPDIR'] = str(bt)
    try:
        subprocess.run(
            [
                str(chrome),
                '--headless=new',
                '--no-sandbox',
                '--disable-gpu',
                '--disable-background-networking',
                '--proxy-server=direct://',
                '--use-mock-keychain',
                '--password-store=basic',
                '--no-first-run',
                f'--user-data-dir={profile}',
                '--virtual-time-budget=2000',
                f'--screenshot={out_png}',
                f'--window-size={window_size}',
                url
            ],
            capture_output=True,
            timeout=15,
            env=env
        )
    except Exception:
        pass


def main():
    p = argparse.ArgumentParser(description='Direct local workbench inspector')
    p.add_argument('operation', choices=['capture', 'status'])
    p.add_argument('--url', default=TARGET_URL, help='URL or file:// path to capture')
    p.add_argument('--out', default=None, help='Custom output PNG path')
    p.add_argument('--window-size', default='1440,900', help='Viewport size W,H')
    args = p.parse_args()

    artifacts = Path('/Users/zpjing/Downloads/ProjectAI/S_Research/research-ui/runtime/artifacts')
    artifacts.mkdir(parents=True, exist_ok=True)
    screenshot_path = Path(args.out) if args.out else (artifacts / 'workbench.png')

    if args.operation == 'status':
        try:
            req = urllib.request.Request(args.url)
            with urllib.request.urlopen(req, timeout=3) as resp:
                alive = resp.status == 200
        except Exception:
            alive = False
        print(json.dumps({'ok': alive, 'status': 'running' if alive else 'down', 'target': args.url}, ensure_ascii=False, indent=2))
        sys.exit(0 if alive else 1)

    if args.operation == 'capture':
        try:
            page_info = inspect_page(args.url)
            try_screenshot(screenshot_path, args.url, args.window_size)
            output = {
                'ok': True,
                'result': {
                    'page': page_info,
                    'screenshot': str(screenshot_path)
                }
            }
            print(json.dumps(output, ensure_ascii=False, indent=2))
        except Exception as e:
            err = {'ok': False, 'error': f'Failed to inspect workbench at {args.url}: {e}'}
            print(json.dumps(err, ensure_ascii=False, indent=2), file=sys.stderr)
            sys.exit(1)


if __name__ == '__main__':
    main()
